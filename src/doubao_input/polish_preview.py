"""Coordinate preview, promotion and final delivery on the GTK thread."""


class PolishCoordinator:
    def __init__(self, schedule, remove):
        self._schedule, self._remove = schedule, remove
        self._timer = None
        self.reset()

    @property
    def finalizing(self):
        return self.final is not None

    @property
    def previewing(self):
        return bool(self.inflight) and not self.finalizing

    def prepare_final(self, text, target, send_enter, busy):
        """Promote a matching pending preview without starting a second request."""
        promote = self.previewing and self.snapshot == self.inflight == text and busy
        self.final = (text, target, send_enter)
        self.cancel_timer()
        return promote

    def take_final(self):
        delivery = self.final
        self.reset()
        return delivery

    def arm(self, callback):
        self.cancel_timer()
        def fire():
            self._timer = None
            callback()
            return False
        self._timer = self._schedule(1200, fire)

    def cancel_timer(self):
        if self._timer is not None:
            self._remove(self._timer)
            self._timer = None

    def invalidate(self, text):
        if text != self.snapshot:
            self.result = None
            self.snapshot = ""
            self.outcome = None
        return bool(self.inflight and self.inflight != text)

    def begin(self, text):
        self.snapshot = self.inflight = text
        self.result = None
        self.outcome = None

    def abandon(self):
        self.inflight = self.snapshot = ""
        self.outcome = "cancelled"
        self.result = None

    def finish(self, text, result, error=""):
        detail = (error or "").lower()
        if result:
            self.outcome = "success"
        elif "exceeded" in detail or "timeout" in detail:
            self.outcome = "timeout"
        else:
            self.outcome = "failed"
        self.inflight = ""
        self.snapshot, self.result = text, result or text

    def cached(self, text):
        return self.result if text == self.snapshot else None

    def reset(self):
        self.cancel_timer()
        self.final = None
        self.snapshot = self.inflight = ""
        self.result = None
        self.outcome = None
