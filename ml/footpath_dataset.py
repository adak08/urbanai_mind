"""Prepare development boxes from published footpath damage masks."""

import argparse
import hashlib
import json
from collections import defaultdict
from io import BytesIO
from pathlib import Path, PurePosixPath
from zipfile import ZipFile

import numpy as np
from PIL import Image
from scipy.ndimage import find_objects, label

from ml.defect_dataset import Box, IncompatibleImage, MAX_IMAGE_BYTES, Sample, write_dataset
from ml.defect_training_data import read_coco


SOURCE = "Chakurkar et al., Indian Footpath Damage Segmentation Dataset v2, Zenodo 10.5281/zenodo.17154852"
RIGHTS = "CC BY 4.0, https://creativecommons.org/licenses/by/4.0/"
ARCHIVE_MD5 = "edafaba9d33ba8d9c3e989a33e0affb4"
CATEGORY = "footpath_surface_defect"
DEVELOPMENT_SPLITS = {"Train": 411, "Val": 85}


def derive_sample(image_data: bytes, mask_data: bytes, source_id: str, split: str) -> tuple[Sample, dict]:
    with Image.open(BytesIO(image_data), formats=["JPEG"]) as image, Image.open(BytesIO(mask_data), formats=["PNG"]) as mask:
        if image.size != mask.size or image.width * image.height > 60_000_000:
            raise IncompatibleImage("Image and mask dimensions are incompatible.")
        if any(item.getexif().get(274, 1) != 1 for item in (image, mask)):
            raise IncompatibleImage("Image or mask orientation requires annotation review.")
        if mask.mode not in ("1", "L"):
            raise IncompatibleImage("Expected a binary grayscale damage mask.")
        histogram = mask.convert("L").histogram()
        if sum(histogram[1:255]):
            raise IncompatibleImage("Damage mask contains pixel values other than 0 and 255.")
        photo = image.convert("RGB")
        photo.thumbnail((768, 768), Image.Resampling.LANCZOS)
        resized = mask.resize(photo.size, Image.Resampling.NEAREST)
        foreground = np.asarray(resized) != 0
        regions, _ = label(foreground, structure=np.ones((3, 3), dtype=bool))
        boxes = [Box(category=CATEGORY, xyxy=(x.start, y.start, x.stop, y.stop))
                 for y, x in find_objects(regions)]
        if histogram[255] and not boxes:
            raise IncompatibleImage("Damage mask became empty at development resolution.")
        encoded = BytesIO()
        photo.save(encoded, format="JPEG", quality=92)
        sample = Sample(source_id, Path(source_id).stem, split, SOURCE, RIGHTS, boxes, encoded.getvalue())
        statistics = {"source_id": source_id, "split": split, "components": len(boxes),
                      "annotated_image_fraction": histogram[255] / (image.width * image.height)}
        return sample, statistics


def build_footpath_development(path: Path, output: Path) -> dict:
    with path.open("rb") as raw:
        if hashlib.file_digest(raw, lambda: hashlib.md5(usedforsecurity=False)).hexdigest() != ARCHIVE_MD5:
            raise ValueError("Archive differs from the Zenodo v2 release checksum.")
    with ZipFile(path) as archive:
        pairs = {name: {} for name in DEVELOPMENT_SPLITS}
        for entry in archive.infolist():
            name = PurePosixPath(entry.filename)
            if entry.is_dir() or len(name.parts) != 3 or name.parent.name not in pairs:
                continue
            if name.suffix not in (".jpg", ".png") or entry.file_size > MAX_IMAGE_BYTES:
                raise ValueError("Unexpected development image or mask format or size.")
            pair = pairs[name.parent.name].setdefault(name.stem, {})
            if name.suffix in pair:
                raise ValueError("Duplicate source image or mask filename.")
            pair[name.suffix] = entry
        for split, count in DEVELOPMENT_SPLITS.items():
            if len(pairs[split]) != count or any(len(pair) != 2 for pair in pairs[split].values()):
                raise ValueError(f"Unexpected number of paired images and masks for {split}.")
        if set(pairs["Train"]) & set(pairs["Val"]):
            raise ValueError("An image identifier occurs in both development splits.")

        statistics, excluded = [], []

        def samples():
            grouped = defaultdict(list)
            for split, entries in pairs.items():
                for _, pair in sorted(entries.items()):
                    image, mask = pair[".jpg"], pair[".png"]
                    image_data, mask_data = archive.read(image), archive.read(mask)
                    try:
                        sample, stats = derive_sample(image_data, mask_data, image.filename, split.lower())
                    except IncompatibleImage as error:
                        excluded.append({"source_id": image.filename, "reason": str(error)})
                        continue
                    except (OSError, Image.DecompressionBombError):
                        excluded.append({"source_id": image.filename, "reason": "Photo or PNG mask could not be safely decoded."})
                        continue
                    grouped[hashlib.sha256(sample.data).digest()].append((sample, stats))
            for group in grouped.values():
                if len(group) > 1:
                    for sample, _ in group:
                        excluded.append({"source_id": sample.source_id, "reason": "Duplicate prepared photo requires annotation review."})
                    continue
                sample, stats = group[0]
                statistics.append(stats)
                yield sample

        return write_dataset(samples(), output, (CATEGORY,), {
            "dataset_scope": "footpath_external_development",
            "source": SOURCE,
            "rights": RIGHTS,
            "archive_md5": ARCHIVE_MD5,
            "split_countries": {"train": "India (published footpath dataset)", "val": "India (published footpath dataset)"},
            "mask_conversion": "Nearest-neighbor resize then 8-connected component boxes.",
            "validation_scope": "Publisher split. Capture locations and independence require review.",
            "mask_statistics": statistics,
            "excluded_images": excluded,
        }, required_splits=("train", "val"))


def build_training_crops(path: Path, base: Path, output: Path) -> dict:
    with path.open('rb') as raw:
        if hashlib.file_digest(raw, lambda: hashlib.md5(usedforsecurity=False)).hexdigest() != ARCHIVE_MD5:
            raise ValueError('Archive differs from the Zenodo v2 release checksum.')
    metadata = json.loads((base / 'dataset.json').read_bytes())
    if metadata.get('archive_md5') != ARCHIVE_MD5 or metadata['classes'] != [CATEGORY]:
        raise ValueError('Use the prepared Zenodo footpath dataset.')
    records = {row['image_id']: row for row in metadata['records'] if row['split'] == 'train'}
    coco = read_coco(base, 'train')
    annotations = defaultdict(list)
    for annotation in coco['annotations']:
        annotations[annotation['image_id']].append(annotation['bbox'])

    with ZipFile(path) as archive:
        def samples():
            for row in coco['images']:
                record = records[row['id']]
                member = PurePosixPath(record['source_id'])
                if len(member.parts) != 3 or member.parent.name != 'Train':
                    raise ValueError('Cropping is limited to the public training split.')
                with (Image.open(BytesIO(archive.read(str(member))), formats=['JPEG']) as photo,
                      Image.open(BytesIO(archive.read(str(member.with_suffix('.png')))), formats=['PNG']) as mask):
                    width, height = mask.size
                    sx, sy = width / row['width'], height / row['height']
                    x, y, box_width, box_height = max(annotations[row['id']], key=lambda box: box[2] * box[3])
                    side = min(width, height, max(round(min(width, height) * .46), round(max(box_width * sx, box_height * sy) * 1.45)))
                    left = min(width - side, max(0, round((x + box_width / 2) * sx - side / 2)))
                    top = min(height - side, max(0, round((y + box_height / 2) * sy - side / 2)))
                    positive = (left, top, left + side, top + side)
                    background_side = round(min(width, height) * .40)
                    candidates = [(x, y, x + background_side, y + background_side)
                                  for y in (0, height - background_side) for x in (0, width - background_side)]
                    background = next((rect for rect in candidates if mask.crop(rect).getbbox() is None), None)
                    for kind, rect in [('detail', positive), ('background', background)]:
                        if rect is None:
                            continue
                        patch = photo.crop(rect).convert('RGB')
                        patch.thumbnail((768, 768), Image.Resampling.LANCZOS)
                        mask_patch = mask.crop(rect).resize(patch.size, Image.Resampling.NEAREST)
                        image_bytes, mask_bytes = BytesIO(), BytesIO()
                        patch.save(image_bytes, format='JPEG', quality=92)
                        mask_patch.save(mask_bytes, format='PNG')
                        sample, _ = derive_sample(image_bytes.getvalue(), mask_bytes.getvalue(), f'{member}#{kind}', 'train')
                        if kind == 'detail' and not sample.boxes:
                            continue
                        sample.capture_group = record['capture_group']
                        yield sample

        return write_dataset(samples(), output, (CATEGORY,), {
            'dataset_scope': 'footpath_training_crops', 'source': SOURCE + ' (training crops)', 'rights': RIGHTS,
            'archive_md5': ARCHIVE_MD5,
        }, required_splits=('train',))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument('--training-crops-from', type=Path)
    args = parser.parse_args()
    result = (build_training_crops(args.archive, args.training_crops_from, args.output)
              if args.training_crops_from else build_footpath_development(args.archive, args.output))
    print(json.dumps({"splits": result["splits"], "excluded_images": len(result.get('excluded_images', []))}))
