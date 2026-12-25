"""Per-recording energy estimates. Never gate or discard PCM."""
from collections import deque


class SpeechLevels:
    def __init__(self):
        self._levels = deque(maxlen=32)
        self._quiet = 0
        self.tail = 200

    def observe(self, rms):
        self._levels.append(rms)
        count = len(self._levels)
        # Low percentile over ~2s; avoid calibrating from a single loud onset.
        threshold = 0.012
        if count >= 8:
            floor = sorted(self._levels)[count // 8]
            threshold = max(0.005, min(0.04, 2.5 * floor))
        speaking = rms >= threshold
        self._quiet = 0 if speaking else self._quiet + 1
        if count < 8:
            self.tail = 280  # short word or cold microphone
        elif speaking or self._quiet == 1:
            self.tail = 280
        elif self._quiet >= 4 and rms < 0.012:
            self.tail = 140
        else:
            self.tail = 200
        return speaking
