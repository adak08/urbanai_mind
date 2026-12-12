"""Bounded offline comparisons on public development data."""

import argparse
import json
import random
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path

import numpy as np
from PIL import Image

from ml.defect_dataset import FOLD_DIR, file_sha256, new_dataset_directory, write_json
from ml.defect_metrics import select_validation_confidence, validation_errors
from ml.defect_training_data import read_coco


def cohort(coco, count, *, balanced=False):
    rng = random.Random(42)
    rows = sorted(coco['images'], key=lambda row: row['id'])
    if balanced:
        positive_ids = {row['image_id'] for row in coco['annotations']}
        positives = [row for row in rows if row['id'] in positive_ids]
        negatives = [row for row in rows if row['id'] not in positive_ids]
        rows = rng.sample(positives, count // 2) + rng.sample(negatives, count // 2)
        rng.shuffle(rows)
    else:
        rows = rng.sample(rows, min(count, len(rows)))
    ids = {row['id'] for row in rows}
    return coco | {'images': rows, 'annotations': [r for r in coco['annotations'] if r['image_id'] in ids]}


def evaluate(coco, predictions, size, default=.25):
    from pycocotools.coco import COCO
    from pycocotools.cocoeval import COCOeval

    cutoff, stats, f1 = select_validation_confidence(coco, predictions, default, .001)
    ap, ap50 = 0.0, 0.0
    if predictions:
        with redirect_stdout(StringIO()):
            source = COCO()
            source.dataset = {'info': {}} | coco
            source.createIndex()
            runner = COCOeval(source, source.loadRes(predictions), 'bbox')
            runner.evaluate()
            runner.accumulate()
            runner.summarize()
            ap, ap50 = map(float, runner.stats[:2])
    return {'images': len(coco['images']), 'boxes': len(coco['annotations']), 'coco_map': ap, 'coco_ap50': ap50,
            'confidence': cutoff, 'classes': stats, 'f1': f1,
            'validation_errors': validation_errors(coco, predictions, cutoff, (size, size))}


def prediction(row, box, score):
    left, top, right, bottom = box
    return {'image_id': row['id'], 'category_id': 1,
            'bbox': [left, top, right - left, bottom - top], 'score': score}


def load_rgb(folder, row, size):
    with Image.open(folder / row['file_name']) as photo:
        return np.array(photo.convert('RGB').resize((size, size), Image.Resampling.BILINEAR))


def frozen_yolox(folder, rows, weight):
    import cv2
    import torch
    from yolox.data.data_augment import preproc
    from yolox.exp import Exp
    from yolox.utils import postprocess

    exp = Exp()
    exp.num_classes, exp.depth, exp.width = 1, .33, .375
    model = exp.get_model()
    model.load_state_dict(torch.load(weight, map_location='cpu', weights_only=True)['model'])
    model.cuda().eval()
    results = []
    with torch.inference_mode():
        for offset in range(0, len(rows), 16):
            group = rows[offset:offset + 16]
            batch = [preproc(cv2.imread(str(folder / row['file_name'])), (512, 512)) for row in group]
            inputs = torch.as_tensor(np.stack([item[0] for item in batch]), device='cuda')
            for row, (_, scale), detections in zip(group, batch, postprocess(model(inputs), 1, .001, .65), strict=True):
                if detections is None:
                    continue
                for x1, y1, x2, y2, conf, cls, _ in detections.tolist():
                    results.append(prediction(row, [x1 / scale, y1 / scale, x2 / scale, y2 / scale], conf * cls))
    return results


class RoadImages:
    def __init__(self, folder, coco):
        self.folder, self.rows = folder, coco['images']
        self.annotations = {row['id']: [] for row in self.rows}
        for box in coco['annotations']:
            self.annotations[box['image_id']].append(box['bbox'])

    def __len__(self):
        return len(self.rows)

    def __getitem__(self, index):
        import torch

        row = self.rows[index]
        image = torch.from_numpy(load_rgb(self.folder, row, 320)).permute(2, 0, 1).float() / 255
        sx, sy = 320 / row['width'], 320 / row['height']
        boxes = [(x*sx, y*sy, (x+w)*sx, (y+h)*sy) for x, y, w, h in self.annotations[row['id']]]
        return image, {'boxes': torch.tensor(boxes, dtype=torch.float32).reshape(-1, 4),
                       'labels': torch.ones(len(boxes), dtype=torch.int64)}, row


def unpack_batch(batch):
    return tuple(zip(*batch, strict=True))


def ssd_trial(dataset, weights, baseline, output):
    import torch
    from torch.utils.data import DataLoader
    from torchvision.models.detection import ssdlite320_mobilenet_v3_large

    torch.manual_seed(42)
    train = cohort(read_coco(dataset, 'train'), 768, balanced=True)
    val = cohort(read_coco(dataset, 'val'), 1024)
    model = ssdlite320_mobilenet_v3_large(weights=None, weights_backbone=None, num_classes=2, score_thresh=.001)
    state = torch.load(weights, map_location='cpu', weights_only=True)
    transfer = {k: v for k, v in state.items() if not k.startswith('head.classification_head.')}
    missing, unexpected = model.load_state_dict(transfer, strict=False)
    if not missing or unexpected or any(not k.startswith('head.classification_head.') for k in missing):
        raise ValueError('Unexpected SSDLite pretrained tensor layout.')
    model.cuda()
    model.backbone.requires_grad_(False)
    optimizer = torch.optim.AdamW(model.head.parameters(), lr=.001)
    training = DataLoader(RoadImages(dataset / FOLD_DIR['train'], train), batch_size=12, shuffle=True,
                          collate_fn=unpack_batch, num_workers=2, drop_last=True)
    validation = DataLoader(RoadImages(dataset / FOLD_DIR['val'], val), batch_size=16,
                            collate_fn=unpack_batch, num_workers=2)
    scores = []
    best = -1
    for epoch in range(2):
        model.train()
        model.backbone.eval()
        loss_total = 0
        for images, targets, _ in training:
            loss = sum(model([x.cuda() for x in images], [{k: v.cuda() for k, v in t.items()} for t in targets]).values())
            optimizer.zero_grad()
            loss.backward()
            optimizer.step()
            loss_total += loss.detach().item()
        model.eval()
        predictions = []
        with torch.inference_mode():
            for images, _, rows in validation:
                for row, detected in zip(rows, model([x.cuda() for x in images]), strict=True):
                    sx, sy = row['width'] / 320, row['height'] / 320
                    for (x1, y1, x2, y2), score in zip(detected['boxes'].tolist(), detected['scores'].tolist(), strict=True):
                        predictions.append(prediction(row, [x1*sx, y1*sy, x2*sx, y2*sy], score))
        report = evaluate(val, predictions, 320) | {'epoch': epoch + 1, 'mean_training_loss': loss_total / len(training)}
        scores.append(report)
        print(report, flush=True)
        if report['coco_ap50'] > best:
            best = report['coco_ap50']
            torch.save(model.state_dict(), output / 'ssdlite-best.pth')
    del model, optimizer
    torch.cuda.empty_cache()
    previous = frozen_yolox(dataset / FOLD_DIR['val'], val['images'], baseline)
    write_json(output / 'results.json', {'ssdlite': scores, 'yolox_baseline': evaluate(val, previous, 512, .15),
                'validation_image_ids': [row['id'] for row in val['images']]})


def rf_predictions(dataset, weight, output):
    import onnxruntime as ort

    coco = cohort(read_coco(dataset, 'train'), 512)
    digest = file_sha256(weight)
    if digest != '41059ced7b6b58d7308d2d216e18f9ae56d9138f1623f711634d0266c0edbd02':
        raise ValueError('Unexpected RF-DETR Nano v4 ONNX file.')
    options = ort.SessionOptions()
    options.intra_op_num_threads = 4
    session = ort.InferenceSession(str(weight), options, providers=['CPUExecutionProvider'])
    predictions = []
    for row in coco['images']:
        # This export applies ImageNet normalization in the graph.
        rgb = load_rgb(dataset / FOLD_DIR['train'], row, 384).astype(np.float32)
        tensor = np.ascontiguousarray(rgb.transpose(2, 0, 1)[None])
        dets, = session.run(['dets6'], {'image': tensor})
        for x1, y1, x2, y2, score, cls in dets[0].tolist():
            if cls == 0 and score >= .001:
                box = np.clip([x1, y1, x2, y2], 0, 1) * [row['width'], row['height'], row['width'], row['height']]
                if box[2] > box[0] and box[3] > box[1]:
                    predictions.append(prediction(row, box.tolist(), score))
    write_json(output / 'predictions.json', {'coco': coco, 'predictions': predictions, 'weight_sha256': digest})


def compare_rf(dataset, predictions, baseline, output):
    data = json.loads(predictions.read_bytes())
    coco = cohort(read_coco(dataset, 'train'), 512)
    if data['coco'] != coco:
        raise ValueError('RF-DETR and YOLOX comparison requires the identical development cohort.')
    previous = frozen_yolox(dataset / FOLD_DIR['train'], coco['images'], baseline)
    write_json(output / 'results.json', {'rfdetr': evaluate(coco, data['predictions'], 384, .45),
                'yolox_baseline': evaluate(coco, previous, 512, .15),
                'validation_image_ids': [row['id'] for row in coco['images']], 'weight_sha256': data['weight_sha256']})


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('trial', choices=('ssd', 'rf-predict', 'rf-compare', 'segment', 'segment-measure'))
    for arg in ('dataset', 'weights', 'output'):
        parser.add_argument(arg, type=Path)
    parser.add_argument('--baseline', type=Path)
    args = parser.parse_args()
    if args.trial in ('ssd', 'rf-compare') and args.baseline is None:
        parser.error('--baseline is required for detector comparisons.')
    with new_dataset_directory(args.output) as result:
        if args.trial == 'ssd':
            ssd_trial(args.dataset, args.weights, args.baseline, result)
        elif args.trial == 'rf-predict':
            rf_predictions(args.dataset, args.weights, result)
        elif args.trial == 'rf-compare':
            compare_rf(args.dataset, args.weights, args.baseline, result)
        else:
            from ml.footpath_seg_trial import measure_checkpoint, run

            runner = run if args.trial == 'segment' else measure_checkpoint
            runner(args.dataset, args.weights, result)
