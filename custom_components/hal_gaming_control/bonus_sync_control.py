"""HA-only one-shot remaining-time top-up; no Windows commands or peer mutation."""
from homeassistant.config_entries import ConfigEntryState
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util

from .bonus_sync import sync_difference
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
        peer = _remaining(entry.runtime_data, now)
        if peer is not None:
            result[device] = peer[0]
    return result, totals


async def async_sync_bonus(hass, coordinator):
    """Refresh target, compare live effective budgets, then commit without yielding.

    Only fresh finite peers participate. Concurrent clicks are serialized by the
    synchronous read/commit section. The existing grant transaction owns Undo.
    """
    await coordinator.async_refresh()
    now = dt_util.now()
    try:
        remaining, totals = _remaining_budgets(hass, coordinator, now)
        difference = sync_difference(coordinator.device_id, remaining)
        if not difference:
            return
        entry = coordinator.entry
        candidate = prepare_live_sync_grant(
            entry.options, coordinator.device_id, now, difference, totals, ready=True)
        if dt_util.now().date() != now.date():
            raise ValueError("Local date changed during bonus sync; try again")
    except (ValueError, TypeError) as error:
        raise HomeAssistantError(str(error)) from error
    if hass.config_entries.async_update_entry(entry, options=candidate) is False:
        raise HomeAssistantError("Sync bonus was not saved")
