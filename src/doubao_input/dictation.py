"""Short-lived references for one dictation. No window data goes to disk."""
from concurrent.futures import ThreadPoolExecutor
from threading import Event

from doubao_input.app_policy import AppPolicy, policy_for
from doubao_input.inject.target import active_application
from doubao_input.screen_context import capture_window, select_context


class DictationSession:
    def __init__(self, target, settings, executor):
        self.target = target
        self.discarded = Event()
        self.identity = None
        self.snapshot = executor.submit(self._capture) if settings.screen_context_enabled else None

    def _capture(self):
        identity = active_application(self.target)
        if not identity or self.discarded.is_set():
            return {}
        self.identity = identity
        lines = capture_window(identity[1])
        if self.discarded.is_set() or active_application(self.target) != identity:
            self.discarded.set()
            return {}
        return lines

    def references(self, text, settings):
        """Run only on the polishing worker. Never wait for an unfinished capture."""
        if self.discarded.is_set():
            return AppPolicy(), ""
        identity = active_application(self.target)
        if not identity or (self.identity is not None and self.identity != identity):
            self.close()
            return AppPolicy(), ""
        policy = policy_for(settings, identity[0])
        context = ""
        snapshot = self.snapshot
        if settings.screen_context_enabled and snapshot and snapshot.done() and not snapshot.cancelled():
            try:
                context = select_context(text[:4096], snapshot.result())
            except Exception:
                # Window access is optional. Never log text or fail dictation.
                self.close()
                return AppPolicy(), ""
        if (self.discarded.is_set() or active_application(self.target) != identity
                or (self.identity is not None and self.identity != identity)):
            self.close()
            return AppPolicy(), ""
        return policy, context

    def close(self):
        self.discarded.set()
        snapshot, self.snapshot = self.snapshot, None
        if snapshot:
            snapshot.cancel()


class ContextProvider:
    def __init__(self):
        self.worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="window-snapshot")
        self.session = None

    def begin(self, target, settings):
        self.clear()
        if target and settings.polish_enabled and (settings.screen_context_enabled or settings.app_rules_enabled):
            self.session = DictationSession(target, settings, self.worker)

    def clear(self):
        if self.session:
            self.session.close()
            self.session = None

    def close(self):
        self.clear()
        self.worker.shutdown(wait=False, cancel_futures=True)
