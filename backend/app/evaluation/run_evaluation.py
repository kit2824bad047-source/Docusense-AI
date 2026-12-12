"""Run offline RAG metrics against labelled cases and saved predictions."""

import argparse
import json
from pathlib import Path

from app.evaluation.metrics import evaluate_run


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dataset",
        type=Path,
        default=Path(__file__).with_name("dataset.json"),
        help="Labelled evaluation dataset JSON.",
    )
    parser.add_argument(
        "--predictions",
        type=Path,
        required=True,
        help="JSON file containing one prediction per labelled case.",
    )
    parser.add_argument("--k", type=int, default=5, help="Cutoff used for retrieval metrics.")
    arguments = parser.parse_args()

    dataset = json.loads(arguments.dataset.read_text(encoding="utf-8"))
    predictions = json.loads(arguments.predictions.read_text(encoding="utf-8"))
    print(json.dumps(evaluate_run(dataset, predictions, arguments.k), indent=2))


if __name__ == "__main__":
    main()
