"""Per-device dispatch state for verified restriction violations."""

from time import monotonic

RETRY_INTERVAL = 5.0
OFFER_GRACE_SECONDS = 15.0


class RestrictionDispatch:
    """Rearm on observed recovery; rate-limit retries with new offers only."""

    def __init__(self):
        self._sent = {}

    def should_fire(self, device_id, game, token, now):
        if game is None:
            self._sent.pop(device_id, None)
            return False
        if token is None:
            return False
        previous = self._sent.get(device_id)
        if previous is not None:
            old_game, old_token, sent_at = previous
            if token == old_token:
                return False
            if game == old_game and now - sent_at < RETRY_INTERVAL:
                return False
        self._sent[device_id] = (game, token, now)
        return True

    def prune(self, devices):
        for device_id in self._sent.keys() - devices:
            del self._sent[device_id]


class RestrictionOfferHealth:
    """Report persistent absence of a usable offer without authorizing actions."""

    CODE = "HA_RESTRICTION_OFFER_MISSING"

    def __init__(self, errors, *, clock=monotonic):
        self._errors = errors
        self._clock = clock
        self._missing_since = None

    def observe(self, *, ready, game, reasons, offer_available):
        if not ready:
            # Loss of observation is not proof of recovery.
            self._missing_since = None
            return
        if not game or not reasons or offer_available:
            self._missing_since = None
            self._errors.resolve(self.CODE)
            return
        now = self._clock()
        if self._missing_since is None:
            self._missing_since = now
        if now - self._missing_since >= OFFER_GRACE_SECONDS:
            self._errors.report(self.CODE)
