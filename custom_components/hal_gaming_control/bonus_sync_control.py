"""HA-only one-shot remaining-time top-up; no Windows commands or peer mutation."""
from collections import Counter

from homeassistant.config_entries import ConfigEntryState
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util
from homeassistant.helpers import device_registry as dr

from .bonus_sync import MAX_SYNC_SECONDS, sync_difference
from .const import DOMAIN
from .gaming_penalty import active_penalties
from .smart_parent_control import prepare_live_sync_grant
from .smart_policy import effective_snapshot


def _remaining(coordinator, now, *, target=False):
    """Read fresh accounting and the authoritative effective policy at one instant."""
    options = coordinator.entry.options
    if options.get("gaming_suspended"):
        if target:
            raise ValueError("Gaming is suspended; lift the suspension before granting time")
        return None
    if any(row["cancel_today"] for row in active_penalties(options, coordinator.device_id, now)):
        if target:
            raise ValueError("Undo today's gaming cancellation before granting extra time")
        return None
    data = (coordinator._foreground_data(now)
            if coordinator.foreground is not None else {})
    ready = data.get("ready") is True and coordinator.last_update_success is not False
    if not ready:
        if target:
            raise ValueError("Verified gaming usage is required before syncing remaining time")
        return None
    totals = data.get("totals", {})
    selection = effective_snapshot(options, totals, now, coordinator.device_id,
                                   ready=True).selection
    if selection.status != "limited":
        if target:
            raise ValueError("Sync requires enabled rules and a known finite effective budget")
        return None
    return selection.remaining_seconds, totals


def _remaining_budgets(hass, coordinator, now):
    entries = hass.config_entries.async_entries(DOMAIN)
    target = coordinator.entry
    if (target not in entries or target.state != ConfigEntryState.LOADED
            or target.runtime_data is not coordinator):
        raise ValueError("Gaming PC config entry is no longer loaded")
    target_seconds, totals = _remaining(coordinator, now, target=True)
    result = {coordinator.device_id: target_seconds}
    seen = set()
    for entry in entries:
        device = entry.data.get("device_id")
        if not isinstance(device, str) or not device or device in seen:
            raise ValueError("Invalid or duplicate gaming PC identity")
        seen.add(device)
        if entry is target or entry.state != ConfigEntryState.LOADED:
            continue
        if entry.runtime_data is None:
            continue
        peer = _remaining(entry.runtime_data, now)
        if peer is not None:
            result[device] = peer[0]
    return result, totals


def sync_source_name(hass, entry):
    device = dr.async_get(hass).async_get_device(
        identifiers={("mqtt", f"smarthouse_gaming_{entry.data['device_id']}")})
    name = (device.name_by_user or device.name) if device else None
    return name or entry.data.get("name") or entry.data["device_id"]


def sync_candidates(hass, coordinator, now):
    """Return only positive, bounded offers keyed by immutable peer identity."""
    remaining, _ = _remaining_budgets(hass, coordinator, now)
    own = remaining[coordinator.device_id]
    offers = {}
    entries = hass.config_entries.async_entries(DOMAIN)
    names = {entry.data["device_id"]: sync_source_name(hass, entry) for entry in entries}
    counts = Counter(names.values())
    for entry in entries:
        peer = entry.data["device_id"]
        if peer == coordinator.device_id or peer not in remaining:
            continue
        delta = int(max(0, remaining[peer] - own))
        if 0 < delta <= MAX_SYNC_SECONDS:
            name = names[peer]
            label = f"{name} ({peer})" if counts[name] > 1 else name
            offers[peer] = (label, delta, int(remaining[peer]))
    return offers


async def async_sync_bonus(hass, coordinator, source_device_id):
    """Refresh target, compare live effective budgets, then commit without yielding.

    Only fresh finite peers participate. Concurrent clicks are serialized by the
    synchronous read/commit section. The existing grant transaction owns Undo.
    """
    await coordinator.async_refresh()
    now = dt_util.now()
    try:
        remaining, totals = _remaining_budgets(hass, coordinator, now)
        if source_device_id == coordinator.device_id or source_device_id not in remaining:
            raise ValueError("Selected Sync source is no longer eligible")
        difference = sync_difference(coordinator.device_id, {
            coordinator.device_id: remaining[coordinator.device_id],
            source_device_id: remaining[source_device_id],
        })
        if not difference:
            return
        entry = coordinator.entry
        source = next(e for e in hass.config_entries.async_entries(DOMAIN)
                      if e.data["device_id"] == source_device_id)
        candidate = prepare_live_sync_grant(
            entry.options, coordinator.device_id, now, difference, totals, ready=True,
            sync_source=(source_device_id, sync_source_name(hass, source)))
        if dt_util.now().date() != now.date():
            raise ValueError("Local date changed during bonus sync; try again")
    except (ValueError, TypeError) as error:
        raise HomeAssistantError(str(error)) from error
    if hass.config_entries.async_update_entry(entry, options=candidate) is False:
        raise HomeAssistantError("Sync bonus was not saved")
