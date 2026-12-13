"""Local two-second PCM buffer. Its owner serializes capture and commit."""
from collections import deque


class PreRoll:
    def __init__(self, limit=2 * 16000 * 2):
        self.limit = limit
        self.chunks = deque()
        self.size = 0

    def append(self, data):
        chunk = bytes(data[-self.limit:])
        self.chunks.append(chunk)
        self.size += len(chunk)
        while self.size > self.limit:
            self.size -= len(self.chunks.popleft())

    def commit(self, send):
        try:
            for chunk in self.chunks:
                send(chunk)
        finally:
            self.clear()

    def clear(self):
        self.chunks.clear()
        self.size = 0
