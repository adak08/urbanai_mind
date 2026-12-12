"""Validation-only full-frame and overlapping-tile inference."""

from itertools import product


def image_windows(width, height):
    tile_width, tile_height = round(width * .65), round(height * .65)
    return [(0, 0, width, height)] + [
        (x, y, x + tile_width, y + tile_height)
        for x, y in product((0, width - tile_width), (0, height - tile_height))
    ]


def tiled_predictions(model, dataset, size, num_classes, score_floor, nms_threshold):
    import numpy as np
    import torch
    from torchvision.ops import batched_nms
    from yolox.data.data_augment import preproc
    from yolox.utils import postprocess

    device = next(model.parameters()).device
    dtype = next(model.parameters()).dtype
    predictions = []
    with torch.inference_mode():
        for index, image_id in enumerate(dataset.ids):
            image = dataset.load_image(index)
            height, width = image.shape[:2]
            windows = image_windows(width, height)
            prepared = [preproc(image[y1:y2, x1:x2], size) for x1, y1, x2, y2 in windows]
            batch = torch.as_tensor(np.stack([pixels for pixels, _ in prepared]), device=device, dtype=dtype)
            detections = postprocess(model(batch), num_classes, score_floor, nms_threshold)
            parts = []
            for detection, (x1, y1, x2, y2), (_, scale) in zip(detections, windows, prepared, strict=True):
                if detection is None:
                    continue
                detection = detection.float()
                scores = detection[:, 4] * detection[:, 5]
                highest = scores.argsort(descending=True)[:100]
                boxes = detection[highest, :4] / scale
                boxes[:, 0::2] = boxes[:, 0::2].clamp(0, x2 - x1) + x1
                boxes[:, 1::2] = boxes[:, 1::2].clamp(0, y2 - y1) + y1
                valid = (boxes[:, 2] > boxes[:, 0]) & (boxes[:, 3] > boxes[:, 1])
                parts.append(torch.cat((boxes, scores[highest, None], detection[highest, 6:]), dim=1)[valid])
            if not parts:
                continue
            combined = torch.cat(parts)
            keep = batched_nms(combined[:, :4], combined[:, 4], combined[:, 5], .5)[:100]
            for x1, y1, x2, y2, score, cls in combined[keep].tolist():
                predictions.append({'image_id': int(image_id), 'category_id': dataset.class_ids[int(cls)],
                                    'bbox': [x1, y1, x2 - x1, y2 - y1], 'score': score})
    return predictions
