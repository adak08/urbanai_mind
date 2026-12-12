"""YOLOX-Tiny experiment for the prepared UrbanMind COCO dataset."""

import json
import os
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path

from loguru import logger
from pycocotools.cocoeval import COCOeval
from yolox.data import COCODataset, ValTransform
from yolox.evaluators import COCOEvaluator
from yolox.exp import Exp as YOLOXExperiment
from yolox.utils import is_main_process

from ml.defect_dataset import CLASSES, FOLD_DIR, audit_coco_split
from ml.defect_metrics import operating_metrics, select_validation_confidence, validation_errors


class DefectEvaluator(COCOEvaluator):
    def __init__(self, *, report_confidence, dataset_scope, split, region, report_errors, tile_inference, **kwargs):
        super().__init__(per_class_AP=True, **kwargs)
        if not self.confthre <= report_confidence <= 1:
            raise ValueError("Report confidence must be at least the prediction score floor and at most one.")
        self.report_confidence = report_confidence
        self.dataset_scope = dataset_scope
        self.split = split
        self.region = region
        self.report_errors = report_errors
        self.tile_inference = tile_inference

    def evaluate(self, model, distributed=False, half=False, trt_file=None, decoder=None, test_size=None, return_outputs=False):
        if not self.tile_inference:
            return super().evaluate(model, distributed, half, trt_file, decoder, test_size, return_outputs)
        if self.split != 'val' or distributed or trt_file or decoder or return_outputs:
            raise ValueError('Tiled diagnostics are limited to single-GPU development validation.')
        from ml.defect_tiles import tiled_predictions

        results = tiled_predictions(model.eval(), self.dataloader.dataset, self.img_size,
                                    self.num_classes, self.confthre, self.nmsthre)
        return self.evaluate_prediction(results, None)

    def evaluate_prediction(self, data_dict, statistics):
        if not is_main_process():
            return 0, 0, None
        coco = self.dataloader.dataset.coco
        confidence = self.report_confidence
        validation_f1 = None
        if self.dataset_scope in {"rdd2022_country_benchmark", "footpath_external_development"} and self.split == "val":
            confidence, scores, validation_f1 = select_validation_confidence(
                coco.dataset, data_dict, confidence, self.confthre,
            )
        else:
            scores = operating_metrics(coco.dataset, data_dict, confidence)
        report = {
            "dataset_scope": self.dataset_scope, "split": self.split, "region": self.region,
            "confidence": confidence, "iou": 0.5, "classes": scores,
            "input_size": list(self.img_size), "inference_views": 5 if self.tile_inference else 1,
        }
        if validation_f1 is not None:
            report["validation_macro_f1"] = validation_f1
        if self.report_errors and self.split == 'val':
            report['validation_errors'] = validation_errors(coco.dataset, data_dict, confidence, self.img_size)
        with redirect_stdout(StringIO()) as summary:
            if data_dict:
                # Standard COCO evaluation works without a native compiler or temporary results file.
                coco.dataset.setdefault("info", {})
                evaluator = COCOeval(coco, coco.loadRes(data_dict), "bbox")
                evaluator.evaluate()
                evaluator.accumulate()
                evaluator.summarize()
                ap, ap50 = (float(value) for value in evaluator.stats[:2])
                for index, category_id in enumerate(evaluator.params.catIds):
                    precision = evaluator.eval["precision"][:, :, index, 0, -1]
                    valid = precision[precision >= 0]
                    scores[coco.cats[category_id]["name"]]["coco_ap"] = float(valid.mean()) if valid.size else None
            else:
                ap, ap50 = 0.0, 0.0
                for score in scores.values():
                    score["coco_ap"] = 0.0 if score["ground_truth"] else None
                print("No detections at the evaluation score floor.")
            report.update({"coco_map": ap, "coco_ap50": ap50})
            self.validation_ap50 = ap50
            print("\nEvaluation results:\n" + json.dumps(report, indent=2))
        return ap, ap50, summary.getvalue()


class Exp(YOLOXExperiment):
    def __init__(self):
        super().__init__()
        self.data_dir = str(Path(os.environ["URBANMIND_DEFECT_DATASET"]).resolve(strict=True))
        metadata = json.loads((Path(self.data_dir) / "dataset.json").read_text(encoding="utf-8"))
        classes = metadata["classes"]
        self.dataset_scope = metadata.get("dataset_scope", "chandigarh")
        self.split_countries = metadata.get("split_countries", {})
        if not classes or len(set(classes)) != len(classes) or any(name not in CLASSES for name in classes):
            raise ValueError("Prepare a dataset with supported UrbanMind defect classes.")
        self.num_classes = len(classes)
        self.defect_classes = classes
        self.depth = 0.33
        self.width = 0.375
        self.input_size = (416, 416)
        self.test_size = (416, 416)
        self.mosaic_scale = (0.5, 1.5)
        self.random_size = (10, 20)
        self.enable_mixup = False
        self.seed = 42
        self.test_conf = 0.001
        self.report_confidence = 0.25
        self.eval_split = "val"
        self.use_adamw = False
        self.positive_fraction = 0.0
        self.detail_fraction = 0.0
        self.training_details = {row['image_id'] for row in metadata.get('records', [])
                                 if row['split'] == 'train' and row['source_id'].endswith('#detail')}
        self.report_errors = False
        self.tile_inference = False
        self.select_ap50 = False
        # Zero workers also disables the upstream persistent-worker path on Windows.
        self.data_num_workers = 0
        self.output_dir = str(Path("data/ml/runs").resolve())
        self.exp_name = (
            "urbanmind-rdd2022-potholes-tiny"
            if self.dataset_scope == "rdd2022_country_benchmark"
            else "urbanmind-defects-tiny"
        )
        self.save_history_ckpt = False

    def get_optimizer(self, batch_size):
        if self.use_adamw:
            import torch

            if not hasattr(self, "optimizer"):
                rate = self.warmup_lr if self.warmup_epochs else self.basic_lr_per_img * batch_size
                self.optimizer = torch.optim.AdamW(self.get_model().parameters(), lr=rate, weight_decay=1e-4)
            return self.optimizer
        return super().get_optimizer(batch_size)

    def get_trainer(self, args):
        if self.dataset_scope == "chandigarh_holdout":
            raise ValueError("Chandigarh holdout images are for test evaluation only.")
        if self.eval_split != "val":
            raise ValueError("Training must evaluate with the validation split.")
        for split, size in (("train", self.input_size), ("val", self.test_size)):
            logger.info("COCO {} preflight: {}", split, audit_coco_split(Path(self.data_dir), split, size, self.defect_classes))
        if args.ckpt and args.ckpt.startswith("/checkpoints/") and not args.resume:
            import torch

            source = torch.load(args.ckpt, map_location="cpu", weights_only=True)["model"]
            target = self.get_model().state_dict()
            unexpected = [key for key, value in target.items() if not key.startswith("head.cls_preds.")
                          and (key not in source or source[key].shape != value.shape)]
            if unexpected:
                raise ValueError(f"Pretrained transfer is missing compatible non-classifier tensors: {unexpected[:10]}")
        if self.select_ap50:
            from yolox.core import Trainer

            class AP50Trainer(Trainer):
                def save_ckpt(self, ckpt_name, update_best_ckpt=False, ap=None):
                    if ap is not None:
                        ap = self.evaluator.validation_ap50
                        update_best_ckpt = ap > getattr(self, 'best_ap50', -1)
                        self.best_ap50 = max(ap, getattr(self, 'best_ap50', -1))
                    super().save_ckpt(ckpt_name, update_best_ckpt, ap)

            return AP50Trainer(self, args)
        return super().get_trainer(args)

    def get_data_loader(self, batch_size, is_distributed, no_aug=False, cache_img=None):
        loader = super().get_data_loader(batch_size, is_distributed, no_aug, cache_img)
        if self.positive_fraction:
            import torch
            from yolox.data.samplers import InfiniteSampler

            fraction = self.positive_fraction
            if not 0 < fraction < 1:
                raise ValueError('Positive sampling fraction must be between zero and one.')
            dataset = loader.dataset._dataset
            positive = torch.tensor([bool(len(rows[0])) for rows in dataset.annotations])
            count = int(positive.sum())
            if not 0 < count < len(positive):
                raise ValueError('Balanced sampling requires both positive and background training images.')
            weights = torch.where(positive, fraction / count, (1 - fraction) / (len(positive) - count))
            if self.detail_fraction and self.training_details:
                detail = torch.tensor([image_id in self.training_details for image_id in dataset.ids])
                detail_count = int(detail.sum())
                if not 0 < self.detail_fraction < fraction or not 0 < detail_count < count or (detail & ~positive).any():
                    raise ValueError('Detail sampling requires both cropped and full-photo positives.')
                weights[positive & ~detail] = (fraction - self.detail_fraction) / (count - detail_count)
                weights[detail] = self.detail_fraction / detail_count

            class BalancedSampler(InfiniteSampler):
                def _infinite_indices(self):
                    generator = torch.Generator().manual_seed(self._seed)
                    while True:
                        yield from torch.multinomial(weights, len(weights), replacement=True, generator=generator).tolist()

            loader.batch_sampler.sampler = BalancedSampler(len(weights), seed=self.seed)
            logger.info('Training sampler draws {:.0%} positives from {} positive and {} background images', fraction, count, len(positive) - count)
        return loader

    def get_eval_dataset(self, **kwargs):
        if self.dataset_scope == "chandigarh_holdout" and self.eval_split != "test":
            raise ValueError("Use eval_split test for the Chandigarh holdout.")
        if self.eval_split not in ("val", "test") or kwargs.get("testdev"):
            raise ValueError("Use eval_split val or test with the normal COCO evaluator.")
        directory = FOLD_DIR[self.eval_split]
        return COCODataset(
            data_dir=self.data_dir, json_file=f"instances_{directory}.json", name=directory,
            img_size=self.test_size, preproc=ValTransform(legacy=kwargs.get("legacy", False)),
        )

    def get_evaluator(self, batch_size, is_distributed, testdev=False, legacy=False):
        return DefectEvaluator(
            dataloader=self.get_eval_loader(batch_size, is_distributed, testdev=testdev, legacy=legacy),
            img_size=self.test_size, confthre=self.test_conf, nmsthre=self.nmsthre,
            num_classes=self.num_classes, report_confidence=self.report_confidence,
            dataset_scope=self.dataset_scope, split=self.eval_split,
            region=self.split_countries.get(self.eval_split, "Chandigarh"), report_errors=self.report_errors,
            tile_inference=self.tile_inference,
        )
