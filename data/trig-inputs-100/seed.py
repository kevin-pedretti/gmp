import json
import math
import os

_HERE = os.path.dirname(os.path.abspath(__file__))
_DATASET_REL = os.path.join("data", "trig-inputs-100")  # relative to project root

N = 100
END = round(2 * math.pi, 6)  # 6.283185


def generate_values() -> list[float]:
    return [round(i * END / (N - 1), 6) for i in range(N)]


def generate_card() -> dict:
    return {
        "name": "trig-inputs-100",
        "type": "dataset",
        "description": "100 evenly spaced values from 0 to 2π for trig computation",
        "schema": "list[float]",
        "n": N,
        "start": 0.0,
        "end": END,
        "values_file": os.path.join(_DATASET_REL, "values.json").replace("\\", "/"),
    }


if __name__ == "__main__":
    values = generate_values()

    values_path = os.path.join(_HERE, "values.json")
    with open(values_path, "w") as f:
        json.dump(values, f, indent=2)
    print(f"Generated {len(values)} values → {values_path}")

    card = generate_card()
    card_path = os.path.join(_HERE, "card.json")
    with open(card_path, "w") as f:
        json.dump(card, f, indent=2)
    print(f"Written card → {card_path}")
