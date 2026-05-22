import json
import os

_DATASET_REL = "data/papers-sample"


def generate_card() -> dict:
    return {
        "name": "papers-sample",
        "type": "dataset",
        "description": "Sample PDF papers directory for related work generation",
        "directory": os.path.join(_DATASET_REL, "pdfs").replace("\\", "/"),
    }


if __name__ == "__main__":
    _HERE = os.path.dirname(os.path.abspath(__file__))
    card = generate_card()
    with open(os.path.join(_HERE, "card.json"), "w") as f:
        json.dump(card, f, indent=2)
    print(f"Generated card.json for {card['name']}")
