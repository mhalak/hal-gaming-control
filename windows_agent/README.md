# HAL Gaming Control — Windows MQTT agent

For an end-user installation, manual upgrade, rollback and troubleshooting, follow the [Windows deployment guide](../docs/windows_deployment.md). This document describes the underlying service and protocol. The foreground-enabled build is an unvalidated development candidate; do not deploy it as a stable release.

The Windows service reports telemetry and supports explicit Lock PC. Legacy Terminate game remains available only with a non-empty local `games` allowlist. On rule-free PCs, Windows 0.2.10 instead issues a short-lived, single-use target capability for the HA 0.7.2 **Terminate active game** manual button. All gaming policy, quotas, schedules and historical statistics belong in SmartHouse / Home Assistant. The current agent has no local quota enforcement, UI or warning popup. Application enrollment belongs in Home Assistant. An interactive warning popup remains planned; HA-authoritative safe termination is a new development-preview implementation requiring physical Windows acceptance.

## MQTT OTA staging (agent 0.2.10; developer-only)\n\nAn optional, explicitly configured `update.mqtt_staging_enabled` gate can subscribe to device-scoped OTA MQTT 5 topics and save a bounded, SHA-256-matched package to an admin-only staging directory. It requires the separate updater enable flag and pre-created protected `%ProgramData%\\SmartHouseGamingControl\\ota-staging` folder. **No OTA payload is authenticated as a release or passed to the updater; this stage-only gate must not be enabled on family PCs.** Normal deployments are unaffected. See [MQTT OTA design](../docs/mqtt_ota.md).\n\n## MQTT contract

Root: SmartHouse/Gaming/<device_id>/. States and availability are retained; commands must be non-retained. MQTT 5 required (e.g. Mosquitto 2.x), clean start, no persistent command session. Use a separate broker account per PC. **BREAKING from Windows 0.4.0 (Preview 21):** the MQTT identity and discovery name are both the actual Windows computer name. Neither `device.id`, `device.name` nor ProgramData `device_id` is accepted as a source. An old `device:` YAML block now causes startup failure; remove it deliberately before upgrading. Renaming the computer changes the MQTT namespace and requires HA re-enrollment plus broker ACL changes. See [the migration instructions](../docs/windows_deployment.md#agent-040-preview-21--breaking-hostname-only-device-identity).

| Relative topic | Payload | Purpose |
|---|---|---|
| state/uptime | integer seconds | Windows system uptime, every 60 s |
| state/in_game | ON / OFF | At least one configured game process running |
| state/current_game | idle or game names joined by " \| " | Sorted unique display names; split on delimiter for per-game membership |
| state/active_game | one matched game / idle / unknown | Foreground identity (0.2.x preview) |
| state/gaming_active | ON / OFF / UNKNOWN | Foreground activity (0.2.x preview) |
| state/focus_availability | online / offline | Foreground telemetry availability |
| command/lock_pc | PRESS | Request Windows lock in active interactive session |
| state/terminate_offer | expiring v1 JSON, no PID/path | One-use verified foreground capability; only on rule-free PCs |
| command/terminate_target | strict v1 JSON with token and request ID | HA-requested kill of one current verified tracked app; only on rule-free PCs |
| state/terminate_result | expiring v1 JSON | Non-retained outcome for the corresponding request ID; agents advertising `terminate_exit_confirmation_protocol: 1` confirm process exit before reporting `terminated` |
| availability | online / offline | MQTT last will and live availability |

The agent publishes retained HAL device metadata and availability, and non-retained Unified v3 telemetry. It does not advertise standard MQTT discovery entities. Exact obsolete HAL-owned discovery configuration topics receive acknowledged empty retained payloads during synchronization. HAL owns Uptime and supported actions. Commands are QoS 0, non-retained, and stale or retained actions are rejected. On reconnect an incomplete synchronization triggers offline and retry. Availability does not confirm action completion.

### Foreground activity (agent 0.2.0; preview)

The original process-presence sensors retain their meaning. New retained state topics gaming_active (ON/OFF/UNKNOWN), active_game (one matched game/idle/unknown) and focus_availability distinguish foreground activity from process presence. Metadata advertises focus_protocol=1. A private interactive-session helper samples foreground identity every 250 ms, service polls at most once per second, revalidates session/PID/creation time, refuses stale readings and reports unknown on failures. The Roblox menu counts when focused. No CPU/title/fullscreen heuristics. LocalSystem launches the helper using the selected user's token; named pipe restricts remote connections, checks client PID, and contains no credentials or commands. A local administrator or user tampering with their own helper is outside the threat model. Real service/session tests are mandatory. HA must migrate accounting before production deployment; old HA still charges background process presence.

### Foreground 0.2.1 IPC fix

Standard-user helper requires the original FILE_GENERIC_WRITE pipe ACE plus FILE_READ_ATTRIBUTES (0x00120196). Keep SYSTEM full access, user SID scope and client/server PID verification. Helper failures report a fixed stage and Windows error code in service.log, throttled to once per 30 seconds. Missing or failed samples remain unknown. For physical SYSTEM-to-user testing see [foreground accounting migration](../docs/foreground_accounting_migration.md).

### HA owns policy (current baseline and planned migration)

The existing HA integration uses Recorder current_game transitions and uptime coverage for daily/weekly accounting. The planned 0.5.0 update adds time sensors, an additive Weekend bonus and an automation-facing restriction signal; a separate follow-up will migrate accounting to foreground-only activity. These sensors count running processes, not foreground activity; a minimized game still counts. Unavailable intervals are unknown, not reconstructed, and neither termination nor lock is enforced during network loss. SmartHouse must re-evaluate rules periodically and on reconnect and in_game changes. Agent does not continuously block launch after terminate: HA can issue a fresh command when a game is reopened. HA must avoid treating retained stale sensor state as fresh while unavailable. No local policy automation is installed by the Windows agent.

### Startup diagnostics (agent 0.1.1)

The agent does not persist game state. The rotating service log records initial scan, system uptime, detected process PID, creation time, session ID and executable path on transitions, and confirmed initial MQTT state. It does not log command lines or credentials. A process in the background still counts; the actual reported Roblox startup cause requires real-PC validation. Keep logs local or redact personal paths before sharing.

### Safety and limitations

Home Assistant owns tracked applications and game rules. Windows 0.5.6 always advertises targeted termination and Lock PC; the old `games` key is ignored and the fixed `command/terminate_game` is rejected. Targeted termination requires a fresh post-command user helper observation, matching PID/creation time/session/Java signature, OS-process protection and a one-time nonretained MQTT token. Missing, changed or replayed evidence rejects the request; the agent never accepts arbitrary executable names or commands. Forced termination can lose unsaved progress; test disposable worlds. A local administrator can stop the agent. Restrict broker ACLs to each device's state, availability, discovery and command subscriptions. TLS is recommended.

Lock uses the active console if available, otherwise a single active remote session; if ambiguous or no active interactive session, no lock. LocalSystem service obtains the session user's token and starts a fixed helper in that user's interactive desktop; LockWorkStation initiates an asynchronous lock request, not a verified lock. No passwords or usernames required. The user can unlock Windows normally.

## Build/install (Windows 10/11 x64)

1. Install Python 3.12 on the build PC and run ./build.ps1 -Version 0.2.10 (PowerShell). The standalone onedir build is under dist/SmartHouseGamingControl/. Target PC does not need Python.
2. Copy config.example.yaml to config.yaml and set broker/credentials; never commit secrets. `device.id` and `device.name` are forbidden. Remove any retired `games` key from existing YAML; the agent ignores it even if it remains. Configure tracked apps only in HA.
3. Close valuable game sessions. Run ./install.ps1 as Administrator. Service runs as LocalSystem (required for WTSQueryUserToken); program in Program Files and config/logs/identity file in protected ProgramData. Keep `device_id` during upgrades and reinstallations. In Windows 0.4.0+, an old `device:` section must be removed and the previous `device_id` file is ignored. A host rename changes the identity, and all related HA configuration and MQTT permissions must be reviewed. Installer expects a fresh install.
4. Check Uptime and Lock PC, with no native MQTT duplicates. The old legacy Terminate game is no longer advertised; HA's Terminate active game and native terminate action target only a fresh verified tracked foreground app. Test on a disposable session after review; verify foreground, lock, reboot and reconnect. Configure an explicit HA restriction automation if desired; Windows does not enforce its own policy.
5. Stop-Service SmartHouseGamingControl stops the agent; ./uninstall.ps1 removes service registration and preserves config/logs.

## Validation

Unit tests mock external process/Windows/MQTT operations; CI covers Windows and Linux. Actual Windows service, MQTT 5 broker, PyInstaller build and interactive lock/termination require real-PC acceptance testing. Not deployed.

## Planned user experience

Application enrollment will allow parents to capture a live foreground application in HA Configure → Application list and assign a friendly name, without maintaining a mandatory catalog. The Windows warning popup will display HA-authoritative remaining time with a draining progress bar, 60/10/1/0 minute alerts and the footer Powered by HAL Systems. Both are backlog items, not current agent capabilities. See [product direction](../docs/product_direction.md).
