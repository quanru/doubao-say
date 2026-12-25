"""One in-memory recovery slot. Never persists speech or credentials."""
from dataclasses import dataclass


@dataclass
class RecentResult:
    text: str = ""
    status: str = "empty"

    review_enabled: bool = False
    learn_edits: bool = False
    audio: bytes = b""
    audio_counts: tuple = ()
    original: str = ""
    delivered: str = ""
    history_id: str | None = None
    alternative: str = ""

    def reset_review(self):
        self.audio = b""
        self.audio_counts = ()
        self.original = self.delivered = self.alternative = ""
        self.history_id = None

    def keep(self, text, status="ready"):
        self.text, self.status = text.strip(), status if text.strip() else "empty"

    def clear(self):
        self.reset_review()
        self.text, self.status = "", "empty"
