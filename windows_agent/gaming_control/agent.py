"""Poll sensors, execute explicit commands; never enforce a local quota."""
import json
import logging
import os
import re
import subprocess
import time
from pathlib import Path
import yaml
from .identity import resolve_identity
from .focus_session import FocusProbe, selected_session
from .popup_session import PopupSession
from .display_context import read_display_policy
from .targeted_terminate import terminate_verified
from .mqtt_bridge import Bridge
from .windows import system_uptime, lock_active_session, process_session_id
from .update_control import (submit_request, report_health, installed_version, read_status,
                             current_request_id)

LOG = logging.getLogger(__name__)



def execute_targeted(offer, focus):
    """Re-read the user's foreground helper after authorization, then kill one PID.

    No process identity from the MQTT request is consulted. If the helper
    cannot provide a newer sample, deny rather than guessing.
    """
    try:
        focus.read([])  # forced fresh sample of raw foreground identity
        return terminate_verified(
            offer['candidate'], getattr(focus, 'candidate', None),
            # A sample must be generated AFTER the command was received,
            # not merely after the old token was first offered.
            offered_sample=max(offer['sample_time'],
                               offer.get('received_at', offer['offered_at'])),
            current_sample=getattr(focus, 'last_sample_time', None),
            offered_at=offer['offered_at'], now=time.monotonic(),
            session=selected_session(), session_lookup=process_session_id)
    except (ValueError, TypeError, OSError):
        return False


def execute(command):
    if command == 'lock_pc':
        lock_active_session()
    else:
        raise ValueError('Unknown command')

def confirm_health(bridge, data):
    """Write the health marker only after the broker acknowledged a QoS 1 publish.

    The marker carries the request that owns the current update transaction and this
    process identity, so the updater can tell the new process from a stale marker."""
    if not bridge.client.is_connected():
        return False
    try:
        evidence = bridge.client.publish(bridge.root + '/availability', 'online', qos=1, retain=True)
        evidence.wait_for_publish(timeout=2)
        if not evidence.is_published():
            return False
    except (RuntimeError, ValueError):
        LOG.warning('Update health PUBACK unavailable')
        return False
    report_health(data, installed_version(), request_id=current_request_id(data))
    return True


def dispatch_command(command, config_path, bridge, focus):
    """Keep command handling separate from the telemetry polling state machine."""
    if isinstance(command, tuple) and command[0] == 'update':
        submit_request(Path(config_path).parent, command[1], installed_version())
    elif isinstance(command, tuple) and command[0] == 'terminate_target':
        success = execute_targeted(command[1], focus)
        bridge.publish_target_result(command[2], success)
    else:
        execute(command)


def pinned_ota_key(config_path, config):
    """Only the protected, independently provisioned updater.json may pin trust."""
    cfg = config.get('update', {})
    if cfg.get('mqtt_install_enabled') is not True:
        return None
    if cfg.get('enabled') is not True or cfg.get('mqtt_staging_enabled') is not True:
        raise ValueError('Signed OTA install requires explicitly enabled updater and staging')
    staging = Path(config_path).parent / 'ota-staging'
    if not staging.is_dir() or staging.is_symlink():
        raise ValueError('Protected signed OTA staging directory missing')
    path = Path(config_path).parent / 'updater.json'
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 8192:
        raise ValueError('Trusted Windows updater is not provisioned')
    data = json.loads(path.read_text(encoding='utf-8'))
    if data.get('mqtt_install_enabled') is not True:
        raise ValueError('SYSTEM updater is not enabled for signed MQTT handoff')
    key = data.get('public_key_pem')
    if not isinstance(key, str) or 'BEGIN PUBLIC KEY' not in key or len(key) > 8000:
        raise ValueError('Pinned Ed25519 key must be provisioned out of band')
    cert = data.get('authenticode_thumbprint')
    if not isinstance(cert, str) or re.fullmatch(r'[0-9a-fA-F]{40}', cert) is None:
        raise ValueError('Pinned Windows Authenticode publisher must be provisioned')
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    loaded = serialization.load_pem_public_key(key.encode('ascii'))
    if not isinstance(loaded, Ed25519PublicKey):
        raise ValueError('Signed OTA requires pinned Ed25519 key')
    # The updater is a separately provisioned, elevated binary. MQTT cannot
    # install this task, replace its executable or choose a signer.
    if os.name == 'nt':
        updater = (Path(os.environ['ProgramFiles']) /
                   'SmartHouseGamingUpdater' / 'SmartHouseGamingUpdater.exe')
        if not updater.is_file() or updater.is_symlink():
            raise ValueError('Trusted SYSTEM updater executable is missing')
        task = (Path(os.environ['SystemRoot']) / 'System32' / 'schtasks.exe')
        subprocess.run(
            [str(task), '/Query', '/TN', r'\SmartHouseGamingControlUpdate'],
            capture_output=True, timeout=15, check=True)
        # Refuse to advertise v2 if the independently provisioned updater is
        # not already validly Authenticode signed by the pinned publisher.
        ps = (Path(os.environ['SystemRoot']) / 'System32' /
              'WindowsPowerShell' / 'v1.0' / 'powershell.exe')
        command = ("$ErrorActionPreference='Stop';"
                   "$s=Get-AuthenticodeSignature -LiteralPath $env:HAL_OTA_EXE;"
                   "if($s.Status -ne 'Valid' -or $null -eq $s.SignerCertificate"
                   " -or $s.SignerCertificate.Thumbprint -ne $env:HAL_OTA_CERT)"
                   "{exit 2}")
        env = os.environ.copy()
        env['HAL_OTA_EXE'] = str(updater)
        env['HAL_OTA_CERT'] = cert.upper()
        subprocess.run([str(ps), '-NoProfile', '-NonInteractive',
                        '-Command', command], env=env, capture_output=True,
                       timeout=30, check=True)
    return key


def _build_mqtt_bridge(config_path, config):
    """Fail closed on incomplete OTA provisioning but preserve normal telemetry."""
    if config.get('update', {}).get('mqtt_staging_enabled') is not True:
        return Bridge(config)
    try:
        pinned = pinned_ota_key(config_path, config)
    except (ValueError, OSError, KeyError, subprocess.SubprocessError) as err:
        LOG.error('Signed OTA disabled (bootstrap incomplete): %s',
                  type(err).__name__)
        safe = dict(config)
        safe['update'] = dict(config.get('update', {})) | {
            'mqtt_install_enabled': False, 'mqtt_staging_enabled': False}
        return Bridge(safe)
    return Bridge(config, ota_root=Path(config_path).parent / 'ota-staging',
                  ota_public_key=pinned)


def _publish_live_monitoring(bridge, focus, policy, uptime, context):
    """One v3 observation; keep security offers off the monitoring stream."""
    sent = bridge.publish_unified_telemetry(focus, policy, uptime)
    candidate = getattr(focus, "candidate", None)
    if (sent
            and getattr(focus, "foreground_state", None) == "foreground"):
        sample_time = getattr(focus, "last_sample_time", None)
        if bridge.prime_target_receipt(
                candidate, context, sample_time=sample_time):
            bridge.publish_target_offer(
                candidate, context, sample_time=sample_time)
    # Enrollment is a short-lived advisory control capability, not time data.
    bridge.publish_candidate(candidate)


def run(config_path, stop_event):
    config = yaml.safe_load(Path(config_path).read_text(encoding='utf-8'))
    interval = float(config.get('gaming', {}).get('check_interval_seconds', 1))
    if not 0.25 <= interval <= 5:
        raise ValueError('Interval must be between 0.25 and 5 seconds')
    # Retired configuration cannot select a different control protocol.
    # Do not rewrite protected configuration files during service startup.
    config.pop('games', None)
    config = resolve_identity(config, config_path)
    bridge = _build_mqtt_bridge(config_path, config)
    last_health = float('-inf')
    last_power_poll = float('-inf')
    display_policy = {"ac_timeout_seconds": None, "dc_timeout_seconds": None,
                      "power_source": "unknown"}
    focus = FocusProbe()
    popup = PopupSession()
    LOG.info('Agent starting: version=%s system_uptime=%s', installed_version(), system_uptime())
    try:
        bridge.start()
        while not stop_event.is_set():
            for command in bridge.drain_commands():
                if stop_event.is_set():
                    break
                try:
                    if isinstance(command, tuple) and command[0] == 'popup':
                        popup.handle(command[1], bridge.id)
                    else:
                        dispatch_command(command, config_path, bridge, focus)
                except Exception:
                    LOG.exception('Command failed: %s', command)
            if stop_event.is_set():
                break
            # The popup helper is strictly presentation-only and independent
            # from the Windows foreground probe.
            popup.pump(bridge)
            foreground_context = bridge.capture_foreground_context()
            values = focus.read([])
            uptime = system_uptime()
            synchronized = bridge.publish(values, uptime)
            if synchronized:
                # Power plan values are read-only and polled at 30s intervals;
                # input age is sampled only inside the interactive user helper.
                if time.perf_counter() - last_power_poll >= 30:
                    display_policy = read_display_policy()
                    last_power_poll = time.perf_counter()
                _publish_live_monitoring(
                    bridge, focus, display_policy, uptime, foreground_context)
            if bridge.updates_enabled and synchronized and bridge.client.is_connected():
                if time.monotonic() - last_health >= 10:
                    if confirm_health(bridge, Path(config_path).parent):
                        last_health = time.monotonic()
                status = read_status(Path(config_path).parent)
                if status and bridge.last.get('_update_status') != status:
                    info = bridge.client.publish(bridge.root + '/update/status', status, qos=1, retain=True)
                    if info.rc == 0:
                        bridge.last['_update_status'] = status
            stop_event.wait(min(interval, 1.0))
    finally:
        popup.close()
        focus.close()
        bridge.stop()
        LOG.info('Agent stopped')
