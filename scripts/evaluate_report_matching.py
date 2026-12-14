"""Evaluate an existing cutoff or calibrate on a separate set of authorized report groups."""

import argparse
import json
from pathlib import Path
from typing import Annotated

from pydantic import BaseModel, ConfigDict, StrictBool, StringConstraints, ValidationError

from backend.src.services.reporting.embeddings import MODEL_VERSION, ReportEmbedder


Description = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


class ReviewedPair(BaseModel):
    model_config = ConfigDict(extra="forbid")
    pair_id: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    left: Description
    right: Description
    duplicate: StrictBool
    groups: tuple[Description, Description] | None = None


def read_pairs(path: Path) -> list[ReviewedPair]:
    pairs = []
    seen = set()
    with path.open(encoding="utf-8-sig") as stream:
        for number, line in enumerate(stream, 1):
            if not line.strip():
                continue
            try:
                pair = ReviewedPair.model_validate_json(line)
            except ValidationError:
                raise ValueError(f"Invalid reviewed pair on line {number}") from None
            if pair.pair_id in seen:
                raise ValueError(f"Repeated pair identifier on line {number}")
            seen.add(pair.pair_id)
            pairs.append(pair)
    if {pair.duplicate for pair in pairs} != {True, False}:
        raise ValueError("Evaluation requires both duplicate and distinct report pairs")
    return pairs


def score_pairs(pairs: list[ReviewedPair], embedder: ReportEmbedder) -> list[tuple[float, bool]]:
    return [(embedder.compare(pair.left, [pair.right])[0], pair.duplicate) for pair in pairs]


def evaluate_scores(scores: list[tuple[float, bool]], threshold: float) -> dict:
    counts = {"true_positives": 0, "false_positives": 0, "true_negatives": 0, "false_negatives": 0}
    for score, duplicate in scores:
        predicted = score >= threshold
        outcome = "true" if predicted == duplicate else "false"
        counts[f"{outcome}_{'positives' if predicted else 'negatives'}"] += 1
    tp, fp, _, fn = counts.values()
    return {
        "model_version": MODEL_VERSION,
        "threshold": threshold,
        "pairs": len(scores),
        **counts,
        "precision": tp / (tp + fp) if tp + fp else None,
        "recall": tp / (tp + fn),
        "f1": 2 * tp / (2 * tp + fp + fn),
    }


def ensure_disjoint(calibration: list[ReviewedPair], holdout: list[ReviewedPair]) -> None:
    if any(pair.groups is None for pair in (*calibration, *holdout)):
        raise ValueError("Calibration and holdout rows require both incident or capture group identifiers")
    for items in (
        lambda pairs: {pair.pair_id for pair in pairs},
        lambda pairs: {group for pair in pairs for group in pair.groups},
        lambda pairs: {" ".join(value.casefold().split()) for pair in pairs for value in (pair.left, pair.right)},
    ):
        if items(calibration) & items(holdout):
            raise ValueError("Calibration and holdout must use disjoint pairs, groups, and descriptions")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pairs", type=Path, required=True)
    parser.add_argument("--model", type=Path, required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--threshold", type=float)
    mode.add_argument("--calibration", type=Path, help="Separate reviewed JSONL with two group identifiers per pair.")
    args = parser.parse_args()
    if args.threshold is not None and not -1 <= args.threshold <= 1:
        parser.error("--threshold must be between -1 and 1")
    try:
        pairs = read_pairs(args.pairs)
        calibration = read_pairs(args.calibration) if args.calibration else None
        if calibration:
            ensure_disjoint(calibration, pairs)
    except (OSError, UnicodeError, ValueError) as error:
        parser.exit(2, f"Cannot read held-out evaluation pairs: {error}\n")
    embedder = ReportEmbedder(args.model)
    holdout_scores = score_pairs(pairs, embedder)
    if calibration:
        scores = score_pairs(calibration, embedder)
        candidates = (evaluate_scores(scores, rounded / 100) for rounded in range(-100, 101))
        selected = max(candidates, key=lambda item: (item["f1"], item["precision"] or 0, item["threshold"]))
        print(json.dumps({"calibration": selected,
                          "holdout": evaluate_scores(holdout_scores, selected["threshold"])}, indent=2))
    else:
        print(json.dumps(evaluate_scores(holdout_scores, args.threshold), indent=2))


if __name__ == "__main__":
    main()
