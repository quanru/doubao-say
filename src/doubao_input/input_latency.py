"""Per-session monotonic timings, without transcripts or recording duration."""
import json
import math
import time

from doubao_input.i18n import tr


class InputLatency:
    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.reset()

    def reset(self):
        self.started = None
        self.stopped = None
        self.values = {}
        self.last = None

    def begin(self):
        self.reset()
        self.started = self.clock()

    def since_start(self, stage):
        if self.started is not None and stage not in self.values:
            self.values[stage] = round(max(0, self.clock() - self.started) * 1000)

    def stop(self):
        if self.stopped is None:
            self.stopped = self.last = self.clock()

    def mark(self, stage):
        if self.stopped is None or stage in self.values:
            return
        now = self.clock()
        self.values[stage] = round(max(0, now - self.last) * 1000)
        self.last = now
        self.values['total'] = round(max(0, now - self.stopped) * 1000)


def latency_summary(rows):
    """Nearest-rank P95 for delivered entries in the current history page."""
    samples = {name: [] for name in ("first_audio", "first_result", "raw", "preview", "polish")}
    for row in rows:
        if row["status"] not in ("attempted", "sent"):
            continue
        timing = json.loads(row["timing_data"])
        for stage in ("first_audio", "first_result"):
            if stage in timing:
                samples[stage].append(timing[stage])
        if "total" in timing:
            route = "preview" if timing.get("preview") else "polish" if row["polished"] else "raw"
            samples[route].append(timing["total"])
    labels = tr(["First audio", "First text", "Original", "Cached", "Polished"],
                ["首帧音频", "首段文字", "原文", "缓存", "润色"])
    parts = [f"{label} {sorted(values)[math.ceil(0.95*len(values))-1]} ({len(values)})"
             for label, values in zip(labels, samples.values()) if values]
    return "P95 ms (n) · " + " · ".join(parts) if parts else ""
