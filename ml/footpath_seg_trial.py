"""Train a binary LR-ASPP footpath head on a bounded public development subset."""

from pathlib import Path

import cv2
import numpy as np
import torch
from PIL import Image
from torch.nn import functional as F
from torch.utils.data import DataLoader
from torchvision.models.segmentation import lraspp_mobilenet_v3_large

from ml.cv_trials import evaluate, load_rgb, prediction
from ml.defect_dataset import FOLD_DIR, write_json
from ml.defect_training_data import read_coco


class MaskImages:
    def __init__(self, dataset, split, coco):
        self.folder = dataset / FOLD_DIR[split]
        self.masks = dataset / f'{FOLD_DIR[split]}-masks'
        self.images = coco['images']

    def mask(self, row):
        with Image.open(self.masks / Path(row['file_name']).with_suffix('.png')) as mask:
            return np.array(mask) == 255

    def __len__(self):
        return len(self.images)

    def __getitem__(self, index):
        row = self.images[index]
        rgb = torch.from_numpy(load_rgb(self.folder, row, 384)).permute(2, 0, 1).float() / 255
        rgb = (rgb - torch.tensor([.485, .456, .406])[:, None, None]) / torch.tensor([.229, .224, .225])[:, None, None]
        mask = torch.from_numpy(self.mask(row)).float()[None, None]
        mask = F.interpolate(mask, size=(384, 384), mode='nearest')[0, 0]
        return rgb, mask, index


def segmentation_metrics(probability, dataset, coco):
    pixels, options = {}, {}
    for threshold in (.25, .4, .55):
        tp = fp = fn = 0
        boxes = []
        for scores, row in zip(probability, dataset.images, strict=True):
            actual = dataset.mask(row)
            scores = cv2.resize(scores, (row['width'], row['height']), interpolation=cv2.INTER_LINEAR)
            foreground = scores >= threshold
            tp += int(np.count_nonzero(foreground & actual))
            fp += int(np.count_nonzero(foreground & ~actual))
            fn += int(np.count_nonzero(~foreground & actual))
            count, labels, stats, _ = cv2.connectedComponentsWithStats(foreground.astype(np.uint8), connectivity=8)
            confidences = np.zeros(count, dtype=np.float32)
            np.maximum.at(confidences, labels[foreground], scores[foreground])
            ranked = sorted(range(1, count), key=lambda i: -confidences[i])[:100]
            for component in ranked:
                left, top, width, height, _ = stats[component].tolist()
                boxes.append(prediction(row, [left, top, left+width, top+height], float(confidences[component])))
        pixels[threshold] = {'iou': tp / (tp + fp + fn), 'precision': tp / (tp + fp) if tp + fp else 0,
                             'recall': tp / (tp + fn), 'false_positive_pixels': fp}
        options[threshold] = boxes
    threshold = max(pixels, key=lambda key: (pixels[key]['iou'], key))
    # 640 matches the existing detector's thin-box buckets for the same reference annotations.
    return {'mask_threshold': threshold, 'pixels': pixels[threshold],
            'boxes': evaluate(coco, options[threshold], 640, threshold)}


def validation_probabilities(model, dataset):
    model.eval()
    probability = []
    loader = DataLoader(dataset, batch_size=8, num_workers=2)
    with torch.inference_mode():
        for rgb, _, _ in loader:
            probability.extend(model(rgb.cuda())['out'][:, 0].sigmoid().cpu().numpy())
    return probability


def measure_checkpoint(dataset, weights, output):
    validation = MaskImages(dataset, 'val', read_coco(dataset, 'val'))
    model = lraspp_mobilenet_v3_large(weights=None, weights_backbone=None, num_classes=1)
    model.load_state_dict(torch.load(weights, map_location='cpu', weights_only=True))
    probability = validation_probabilities(model.cuda(), validation)
    report = segmentation_metrics(probability, validation, read_coco(dataset, 'val'))
    thin_components = thin_pixels = thin_found = 0
    for scores, row in zip(probability, validation.images, strict=True):
        mask = validation.mask(row)
        count, labels, stats, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8), connectivity=8)
        scale = 640 / max(row['width'], row['height'])
        thin = np.zeros(count, dtype=bool)
        thin[1:] = stats[1:, 2:4].min(axis=1) * scale < 12
        pixels = thin[labels]
        foreground = cv2.resize(scores, (row['width'], row['height']), interpolation=cv2.INTER_LINEAR) >= report['mask_threshold']
        thin_components += int(thin.sum())
        thin_pixels += int(pixels.sum())
        thin_found += int((pixels & foreground).sum())
    report['thin_masks'] = {'components': thin_components, 'pixels': thin_pixels,
                            'pixel_recall': thin_found / thin_pixels if thin_pixels else None}
    write_json(output / 'results.json', report)


def run(dataset, weights, output):
    torch.manual_seed(42)
    train, val = (read_coco(dataset, split) for split in ('train', 'val'))
    learning = MaskImages(dataset, 'train', train)
    validation = MaskImages(dataset, 'val', val)
    train_loader = DataLoader(learning, batch_size=8, shuffle=True, drop_last=True, num_workers=2)
    model = lraspp_mobilenet_v3_large(weights=None, weights_backbone=None, num_classes=1)
    state = torch.load(weights, map_location='cpu', weights_only=True)
    excluded = ('classifier.low_classifier.', 'classifier.high_classifier.')
    missing, unexpected = model.load_state_dict({k: v for k, v in state.items() if not k.startswith(excluded)}, strict=False)
    if len(missing) != 4 or unexpected or any(not k.startswith(excluded) for k in missing):
        raise ValueError('Unexpected LR-ASPP pretrained tensor layout.')
    model.cuda()
    optimizer = torch.optim.AdamW([{'params': model.backbone.parameters(), 'lr': .00015},
                                   {'params': model.classifier.parameters(), 'lr': .001}])
    metrics = []
    best = -1
    for epoch in range(4):
        model.train()
        loss_total = 0
        for rgb, masks, _ in train_loader:
            rgb, masks = rgb.cuda(), masks.cuda()
            logits = model(rgb)['out'][:, 0]
            probabilities = logits.sigmoid()
            dice_loss = 1 - (2 * (probabilities * masks).sum() + 1) / (probabilities.sum() + masks.sum() + 1)
            loss = F.binary_cross_entropy_with_logits(logits, masks, pos_weight=logits.new_tensor(8.)) + dice_loss
            optimizer.zero_grad()
            loss.backward()
            optimizer.step()
            loss_total += loss.detach().item()
        probability = validation_probabilities(model, validation)
        report = segmentation_metrics(probability, validation, val) | {'epoch': epoch+1, 'mean_training_loss': loss_total/len(train_loader)}
        print(report, flush=True)
        metrics.append(report)
        if report['boxes']['coco_ap50'] > best:
            best = report['boxes']['coco_ap50']
            torch.save(model.state_dict(), output / 'lraspp-best.pth')
    write_json(output / 'results.json', {'epochs': metrics, 'training_images': len(learning),
                'validation_image_ids': [row['id'] for row in val['images']]})
