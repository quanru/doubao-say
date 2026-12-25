"""Compare local, corrected dictations. No audio, network, or text logging."""
from collections import Counter
import json
import math
import sys

from doubao_input.protected_text import protected, same_facts
from doubao_input.voice_review import edit_distance


def evaluate(rows):
    counts = Counter(samples=0, improved=0, worsened=0, introduced_fact_errors=0)
    delays = []
    for row in rows:
        reference, raw, output = (row[key] for key in ("reference", "asr", "output"))
        if not all(isinstance(s, str) and len(s) <= 512 for s in (reference, raw, output)):
            raise ValueError("Expected strings of at most 512 characters")
        before, after = (edit_distance(reference, s) for s in (raw, output))
        if before is None or after is None:
            raise ValueError("Missing reference")
        counts["samples"] += 1
        counts["improved"] += after < before
        counts["worsened"] += after > before
        counts["introduced_fact_errors"] += same_facts(reference, raw) and not same_facts(reference, output)
        for name, text, distance in (("asr", raw, before), ("output", output, after)):
            counts[name + "_edits"] += distance
            counts[name + "_literal_errors"] += protected(reference)[0] != protected(text)[0]
            counts[name + "_fact_errors"] += not same_facts(reference, text)
        if "latency_ms" in row:
            delay = row["latency_ms"]
            if not isinstance(delay, int) or delay < 0:
                raise ValueError("Expected non-negative milliseconds")
            delays.append(delay)
    if not counts["samples"]:
        raise ValueError("No samples")
    if delays:
        delays.sort()
        counts["timed"] = len(delays)
        for percentile in (50, 95):
            counts[f"p{percentile}_ms"] = delays[math.ceil(len(delays) * percentile / 100) - 1]
    return dict(counts)


if __name__ == "__main__":
    try:
        print(json.dumps(evaluate(json.loads(line) for line in sys.stdin if line.strip()), indent=2))
    except (KeyError, ValueError, TypeError):
        sys.exit("Invalid sample file. Check the JSONL fields and lengths.")
