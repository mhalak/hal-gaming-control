"""One-shot, per-device targeted termination shared by UI and custom actions.

The listener owns the expiring capability. Buttons and native HA actions both
consume it through this object; neither may replay the same offer.
"""
import json
import logging
import secrets
from time import monotonic, time

from homeassistant.components import mqtt
from homeassistant.exceptions import HomeAssistantError
from homeassistant.core import callback

from .const import ROOT
from .targeted_protocol import parse_offer, offer_matches_raw, parse_result

_LOGGER = logging.getLogger(__name__)
RESULT_TTL = 15


class TargetedTermination:
    def __init__(self, coordinator):
        self.coordinator = coordinator
        self.root = f"{ROOT}/{coordinator.device_id}"
        self.offer = None
        self.offered_at = None
        self._unsubscribe = None
        self._listeners = set()
        self._result_unsubscribe = None
        self._pending_popups = {}

    @callback
    def async_add_listener(self, listener):
        self._listeners.add(listener)
        return lambda: self._listeners.discard(listener)

    @callback
    def _notify(self):
        for listener in tuple(self._listeners):
            listener()

    async def async_start(self):
        self._unsubscribe = await mqtt.async_subscribe(
            self.coordinator.hass, self.root + "/state/terminate_offer",
            self._on_offer, qos=0)
        self._result_unsubscribe = await mqtt.async_subscribe(
            self.coordinator.hass, self.root + "/state/terminate_result",
            self._on_result, qos=0)

    @callback
    def _on_result(self, message):
        c = self.coordinator
        try:
            result = parse_result(message.topic, message.payload, c.device_id,
                                  retained=getattr(message, "retain", None))
        except (ValueError, TypeError):
            return
        pending = self._pending_popups.pop(result["request_id"], None)
        if (pending is not None and 0 <= monotonic() - pending[0] < RESULT_TTL
                and result["outcome"] == "terminated"):
            c.hass.async_create_task(self._show_result_popup(pending[1]))

    async def _show_result_popup(self, view):
        try:
            if self._result_unsubscribe is not None and self.coordinator.popup.supports_restriction_popup:
                await self.coordinator.popup.async_send("upsert", **view)
        except (HomeAssistantError, OSError, RuntimeError, ValueError):
            _LOGGER.warning("Restriction popup could not be delivered after termination")

    @callback
    def _on_offer(self, message):
        try:
            self.offer = parse_offer(
                message.topic, message.payload, self.coordinator.device_id,
                retained=getattr(message, "retain", None), now=time())
            self.offered_at = monotonic()
        except (ValueError, TypeError):
            self.offer = None
            self.offered_at = None
        self._notify()

    @property
    def available(self):
        c = self.coordinator
        if (self.offer is None or self.offered_at is None
                or c.foreground is None or not mqtt.is_connected(c.hass)
                or not c.storage_healthy):
            return False
        source = c.foreground
        if source.current() in (None, "idle"):
            return False
        return offer_matches_raw(
            self.offer, source.last_raw, now=monotonic(),
            offered_at=self.offered_at, tracked=source.ledger.apps)

    async def async_terminate(self, *, popup_view=None):
        if not self.available:
            raise HomeAssistantError("No fresh verified tracked game to terminate")
        offer = self.offer
        # Consume before first await; button and native action are one-use.
        self.offer = None
        self.offered_at = None
        self._notify()
        request_id = secrets.token_hex(16)
        now = monotonic()
        self._pending_popups = {key: value for key, value in self._pending_popups.items()
                                if 0 <= now - value[0] < RESULT_TTL}
        if popup_view is not None:
            self._pending_popups[request_id] = (now, popup_view)
            if len(self._pending_popups) > 16:
                self._pending_popups.pop(next(iter(self._pending_popups)))
        try:
            await mqtt.async_publish(
                self.coordinator.hass, self.root + "/command/terminate_target",
                json.dumps({
                    "version": 1, "device_id": self.coordinator.device_id,
                    "epoch": offer["epoch"], "token": offer["token"],
                    "request_id": request_id,
                }),
                qos=0, retain=False)
        except BaseException:
            self._pending_popups.pop(request_id, None)
            raise

    def close(self):
        self._pending_popups.clear()
        if self._result_unsubscribe is not None:
            self._result_unsubscribe()
            self._result_unsubscribe = None
        if self._unsubscribe is not None:
            self._unsubscribe()
            self._unsubscribe = None
        self.offer = None
        self.offered_at = None
