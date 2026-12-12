"""Measure defect detection at a confidence threshold and choose it on validation data."""

from collections import Counter, defaultdict


def intersection_over_union(first, second):
    x, y, width, height = first
    other_x, other_y, other_width, other_height = second
    overlap_width = max(0, min(x + width, other_x + other_width) - max(x, other_x))
    overlap_height = max(0, min(y + height, other_y + other_height) - max(y, other_y))
    intersection = overlap_width * overlap_height
    union = width * height + other_width * other_height - intersection
    return intersection / union if union > 0 else 0.0


def operating_metrics(ground_truth, predictions, confidence):
    """Match each scored detection to at most one ground-truth box at IoU 0.5."""
    if not 0 <= confidence <= 1:
        raise ValueError("Confidence must be between zero and one.")
    categories = ground_truth["categories"]
    images = {item["id"] for item in ground_truth["images"]}
    known_categories = {item["id"] for item in categories}
    unmatched = defaultdict(list)
    totals = {category_id: 0 for category_id in known_categories}
    for annotation in ground_truth["annotations"]:
        key = (annotation["category_id"], annotation["image_id"])
        unmatched[key].append(annotation["bbox"])
        totals[key[0]] += 1

    detected = {category_id: 0 for category_id in known_categories}
    matched = detected.copy()
    for prediction in sorted(predictions, key=lambda item: item["score"], reverse=True):
        category_id, image_id = prediction["category_id"], prediction["image_id"]
        if category_id not in known_categories or image_id not in images:
            raise ValueError("Prediction does not belong to the evaluated split and categories.")
        if prediction["score"] < confidence:
            continue
        detected[category_id] += 1
        candidates = unmatched[(category_id, image_id)]
        if candidates:
            overlaps = [intersection_over_union(prediction["bbox"], box) for box in candidates]
            best_index = max(range(len(overlaps)), key=overlaps.__getitem__)
            if overlaps[best_index] >= 0.5:
                candidates.pop(best_index)
                matched[category_id] += 1

    return {
        category["name"]: {
            "ground_truth": totals[category_id],
            "true_positives": matched[category_id],
            "false_positives": detected[category_id] - matched[category_id],
            "false_negatives": totals[category_id] - matched[category_id],
            "precision": matched[category_id] / detected[category_id] if detected[category_id] else None,
            "recall": matched[category_id] / totals[category_id] if totals[category_id] else None,
        }
        for category in categories
        for category_id in (category["id"],)
    }


def select_validation_confidence(ground_truth, predictions, default, score_floor):
    """Choose the cutoff with the highest macro F1, breaking ties toward the higher cutoff."""
    candidates = {value for value in (0.10, 0.15, 0.20, 0.25, 0.35, 0.50, 0.65) if value >= score_floor}
    candidates.add(default)
    minimum = min(candidates)
    eligible = [prediction for prediction in predictions if prediction["score"] >= minimum]
    metrics_by_confidence = {}
    f1_by_confidence = {}
    for confidence in candidates:
        metrics = operating_metrics(ground_truth, eligible, confidence)
        metrics_by_confidence[confidence] = metrics
        f1_scores = [
            2 * values["true_positives"] / (
                2 * values["true_positives"] + values["false_positives"] + values["false_negatives"]
            )
            for values in metrics.values() if values["ground_truth"]
        ]
        f1_by_confidence[confidence] = sum(f1_scores) / len(f1_scores) if f1_scores else 0.0
    selected = max(candidates, key=lambda value: (f1_by_confidence[value], value))
    if f1_by_confidence[selected] == 0:
        selected = default
    return selected, metrics_by_confidence[selected], f1_by_confidence[selected]


def validation_errors(ground_truth, predictions, confidence, input_size):
    """Attribute operating-point errors and stratify recall by resized box thickness."""
    images = {image['id']: image for image in ground_truth['images']}
    boxes = defaultdict(list)
    for annotation in ground_truth['annotations']:
        boxes[annotation['image_id'], annotation['category_id']].append(annotation)

    matched = set()
    false_positives = Counter()
    for prediction in sorted(predictions, key=lambda item: -item['score']):
        if prediction['score'] < confidence:
            break
        candidates = boxes[prediction['image_id'], prediction['category_id']]
        overlaps = [(intersection_over_union(prediction['bbox'], box['bbox']), box['id']) for box in candidates]
        available = [(overlap, key) for overlap, key in overlaps if key not in matched and overlap >= 0.5]
        if available:
            matched.add(max(available, key=lambda pair: pair[0])[1])
        else:
            best = max((overlap for overlap, _ in overlaps), default=0)
            reason = 'duplicate' if best >= 0.5 else 'localization' if best >= 0.1 else 'background'
            false_positives[reason] += 1

    thickness = {name: {'ground_truth': 0, 'missed': 0} for name in ('under_4px', '4_to_12px', 'at_least_12px')}
    for annotation in ground_truth['annotations']:
        image = images[annotation['image_id']]
        scale = min(input_size[0] / image['height'], input_size[1] / image['width'])
        short_edge = min(annotation['bbox'][2:]) * scale
        bucket = 'under_4px' if short_edge < 4 else '4_to_12px' if short_edge < 12 else 'at_least_12px'
        thickness[bucket]['ground_truth'] += 1
        thickness[bucket]['missed'] += annotation['id'] not in matched
    return {'false_positives': dict(false_positives), 'box_thickness': thickness}
