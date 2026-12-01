"""Per-PC Budget overview with administrator-only, one-tap Parent bonus Undo.

HA SelectEntity displays every allowance row but has no per-option disabled
state. Only rows marked with ⛔ are actions; all other rows are read-only.
The native select service supplies the acting user's context through
Entity.async_set_context. Anonymous and non-admin calls fail closed.
"""
from datetime import timedelta
from collections import Counter
from homeassistant.components.select import SelectEntity
from homeassistant.core import callback
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util

from .entity import GamingEntity
from .bonus_sync_control import async_sync_bonus, sync_candidates
from .bonus_sync import MAX_SYNC_SECONDS
from .penalty_control import async_require_admin
from .budget_select import TOTAL_ROW_INDEX, budget_select_rows
from .parent_bonus import parent_bonus_legacy_today, parent_grants_today, revoke_parent_grant
from .smart_bonus_transaction import cancel_grant
from .gaming_penalty import undo_penalty


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([ParentBonusGrantSelect(entry.runtime_data), SyncBonusSelect(entry.runtime_data)])


class ParentBonusGrantSelect(GamingEntity, SelectEntity):
    """The TOTAL subtotal is always selected; bonus Undo stays instant."""

    _attr_icon = "mdi:calculator-variant-outline"

    def __init__(self, coordinator):
        # Keep the original unique ID: existing HA dashboards stay attached.
        super().__init__(coordinator, "parent_bonus_undo_target",
                         "Budget overview (Undo)")
        self._undo_status = "Choose a ⛔ bonus or penalty to undo it immediately"

    @property
    def available(self):
        return True

    def _rows(self, now):
        foreground = getattr(self.coordinator, "foreground", None)
        segments = foreground.export_segments() if foreground is not None else None
        if not isinstance(segments, (tuple, list)):
            segments = None
        return budget_select_rows(
            self.coordinator.entry.options, self.coordinator.device_id,
            self.coordinator.data, now, segments=segments)

    def _choices(self, now):
        return {label: grant_id for label, grant_id in self._rows(now)
                if grant_id is not None}

    @property
    def options(self):
        return [label for label, _ in self._rows(dt_util.now())]

    @property
    def current_option(self):
        # Never remember a selected bonus: no repeat-click or stale selection.
        # It also updates automatically when the day's allowance changes.
        return self.options[TOTAL_ROW_INDEX]

    @property
    def extra_state_attributes(self):
        return {
            "undo_status": self._undo_status,
            "legacy_parent_bonus_minutes": parent_bonus_legacy_today(
                self.coordinator.entry.options, dt_util.now()),
        }

    async def _require_admin(self):
        # Core's select service sets context before calling this method.
        # Direct integration calls, scripts, and anonymous actions have no
        # authenticated administrator; never silently remove a bonus.
        context = getattr(self, "_context", None)
        user_id = context.user_id if context is not None else None
        if not user_id:
            raise HomeAssistantError(
                "Cancelling a Parent bonus requires an HA administrator")
        user = await self.hass.auth.async_get_user(user_id)
        if user is None or not user.is_admin:
            raise HomeAssistantError(
                "Cancelling a Parent bonus requires an HA administrator")

    async def async_select_option(self, option):
        now = dt_util.now()
        rows = self._rows(now)
        if option not in (label for label, _ in rows):
            raise HomeAssistantError("Budget entry is no longer active")
        # Clicking selected TOTAL is a no-op. Native select cannot disable
        # read-only items (played time and remaining budget).
        if option == rows[TOTAL_ROW_INDEX][0]:
            self.async_write_ha_state()
            return
        grant_id = dict(rows).get(option)
        if grant_id is None:
            # An informational row is not a command. Re-publish ∑ TOTAL
            # instead of leaving a misleading selection in the HA UI.
            self._undo_status = "Read-only allowance item; nothing cancelled"
            self.async_write_ha_state()
            return
        await self._require_admin()

        # Refresh confirmed foreground usage before cancellation. The child's
        # measured seconds may have advanced since the dropdown was opened.
        await self.coordinator.async_refresh()
        refreshed = self._choices(dt_util.now())
        if refreshed.get(option) != grant_id:
            raise HomeAssistantError(
                "Parent bonus was used or budget changed; open the list again")
        entry = self.coordinator.entry
        try:
            stamp = dt_util.now()
            if grant_id.startswith("penalty:"):
                updated = undo_penalty(entry.options, self.coordinator.device_id,
                                       stamp, grant_id.removeprefix("penalty:"))
            else:
                grant = next((row for row in parent_grants_today(entry.options, stamp)
                              if row["id"] == grant_id), {})
                revoke = cancel_grant if "smart_intent" in grant else revoke_parent_grant
                updated = revoke(entry.options, self.coordinator.device_id, grant_id, stamp)
        except ValueError as err:
            raise HomeAssistantError(str(err)) from err
        result = self.hass.config_entries.async_update_entry(entry, options=updated)
        if result is False:
            raise HomeAssistantError("Parent bonus cancellation was not saved")
        self._undo_status = f"Cancelled: {option}. Allowance recalculated."
        # State always points back to ∑ TOTAL; the grant vanishes
        # immediately as soon as the config-entry update takes effect.
        self.async_write_ha_state()


SYNC_PLACEHOLDER = "Select device"


def _sync_duration(seconds):
    minutes, remainder = divmod(seconds, 60)
    if remainder:
        return f"{minutes}m {remainder}s" if minutes else f"{remainder}s"
    return f"{minutes} min"


def _sync_delta_label(delta):
    sign = "+" if delta > 0 else "-" if delta < 0 else ""
    return sign + _sync_duration(abs(delta))


def sync_options(offers):
    """Plain native select labels, with immutable peer IDs kept in the mapping."""
    names = Counter(name for name, _, _ in offers.values())
    result = {}
    for peer, (name, delta, remaining) in sorted(offers.items(), key=lambda item: (item[1][0].casefold(), item[0])):
        display = f"{name} ({peer})" if names[name] > 1 else name
        label = f"{_sync_delta_label(delta)} – {display} ({_sync_duration(remaining)} remaining)"
        if delta > MAX_SYNC_SECONDS:
            label += " – limit exceeded"
        # Never let a display-name collision redirect a choice.
        while label in result:
            label += f" [{peer}]"
        result[label] = peer if 0 < delta <= MAX_SYNC_SECONDS else None
    return result


class SyncBonusSelect(GamingEntity, SelectEntity):
    """Explicit source selection with a periodically refreshed preview."""

    _attr_icon = "mdi:sync"
    _attr_current_option = SYNC_PLACEHOLDER

    def __init__(self, coordinator):
        super().__init__(coordinator, "sync_bonus", "Sync with other devices")
        self._choices = {}
        self._sync_status = "Waiting for verified budgets"

    @property
    def available(self):
        return True

    @property
    def options(self):
        return [SYNC_PLACEHOLDER, *self._choices]

    @property
    def extra_state_attributes(self):
        return {"sync_status": self._sync_status}

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        self.async_on_remove(async_track_time_interval(
            self.hass, self._refresh_choices, timedelta(seconds=5)))
        self._refresh_choices()

    @callback
    def _refresh_choices(self, _now=None):
        try:
            choices = sync_options(sync_candidates(self.hass, self.coordinator, dt_util.now()))
            status = "Ready" if choices else "No eligible devices"
        except (ValueError, TypeError) as error:
            choices = {}
            status = f"Sync unavailable: {error}"
        if choices != self._choices or status != self._sync_status:
            self._choices = choices
            self._sync_status = status
            self.async_write_ha_state()

    async def async_select_option(self, option):
        if option == SYNC_PLACEHOLDER:
            return
        if option not in self._choices:
            raise HomeAssistantError("Sync preview changed; open the list again")
        peer = self._choices[option]
        if peer is None:
            self.async_write_ha_state()
            return  # Informational row: never grant or deduct, even if the live budget changed.
        await async_require_admin(self.hass, getattr(self, "_context", None))
        try:
            await async_sync_bonus(self.hass, self.coordinator, peer)
        finally:
            self._refresh_choices()
            self.async_write_ha_state()
