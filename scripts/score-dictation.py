"""Score an offline JSON object mapping synthetic fixture IDs to model outputs."""
import json
from pathlib import Path
import sys


def score(examples, results):
    fixes = preserved = correct = unwanted = 0
    for example in examples:
        output = results[example["id"]]
        if not isinstance(output, str):
            raise ValueError("Every case needs a text output")
        if example["heard"] == example["expected"]:
            preserved += 1
            unwanted += output != example["expected"]
        else:
            fixes += 1
            correct += output == example["expected"]
    return {"correction_rate": correct / fixes, "unwanted_edit_rate": unwanted / preserved}


if __name__ == "__main__":
    fixture = Path(__file__).resolve().parents[1] / "tests/fixtures/dictation.json"
    print(json.dumps(score(json.loads(fixture.read_text()), json.loads(Path(sys.argv[1]).read_text()))))
