"""Extend a development training split while preserving its original validation bytes."""

import argparse
import json
import shutil
from collections import Counter
from pathlib import Path

from ml.defect_dataset import FOLD_DIR, file_sha256, new_dataset_directory, rdd_samples, write_dataset, write_json


def read_coco(dataset, split):
    return json.loads(label_path(dataset, split).read_bytes())


def label_path(dataset, split):
    return dataset / 'annotations' / f'instances_{FOLD_DIR[split]}.json'


def extend_training(base: Path, extra: Path, output: Path) -> dict:
    manifest_file = base / 'dataset.json'
    metadata = json.loads(manifest_file.read_bytes())
    extra_manifest = extra / 'dataset.json'
    additions = json.loads(extra_manifest.read_bytes())
    if metadata['classes'] != additions['classes'] or set(additions['splits']) != {'train'}:
        raise ValueError('Supply a training-only extension with matching categories.')
    train = read_coco(base, 'train')
    new = read_coco(extra, 'train')
    if train['categories'] != new['categories']:
        raise ValueError('COCO category IDs must agree.')
    base_records = [record for record in metadata['records'] if record['split'] in ('train', 'val')]
    seen = {record['pixels_sha256'] for record in base_records}
    next_image = max(record['image_id'] for record in base_records)
    next_box = max((box['id'] for box in train['annotations']), default=0)
    new_records = {record['image_id']: record for record in additions['records']}
    merged_ids = {}
    with new_dataset_directory(output) as stage:
        (stage / 'annotations').mkdir()
        for split in ('train', 'val'):
            folder = FOLD_DIR[split]
            shutil.copytree(base / folder, stage / folder)
        shutil.copyfile(label_path(base, 'val'), label_path(stage, 'val'))
        for image in new['images']:
            record = new_records[image['id']]
            digest = record['pixels_sha256']
            if digest in seen:
                continue
            seen.add(digest)
            next_image += 1
            merged_ids[image['id']] = next_image
            train['images'].append({**image, 'id': next_image})
            base_records.append({**record, 'image_id': next_image})
            name = image['file_name']
            shutil.copyfile(extra / FOLD_DIR['train'] / name, stage / FOLD_DIR['train'] / name)
        for box in new['annotations']:
            if box['image_id'] in merged_ids:
                next_box += 1
                train['annotations'].append({**box, 'id': next_box, 'image_id': merged_ids[box['image_id']]})
        if not merged_ids:
            raise ValueError('The extension has no additional training images.')
        write_json(label_path(stage, 'train'), train)
        positives = len({box['image_id'] for box in train['annotations']})
        counts = Counter(box['category_id'] for box in train['annotations'])
        class_counts = {category['name']: counts[category['id']] for category in train['categories']}
        result = {**metadata, 'base_dataset_sha256': file_sha256(manifest_file), 'records': base_records,
                  'training_extension': additions['source'], 'training_extension_images': len(merged_ids),
                  'training_extension_sha256': file_sha256(extra_manifest),
                  'training_background_images': len(train['images']) - positives,
                  'splits': {'train': {'images': len(train['images']), 'boxes': class_counts},
                             'val': metadata['splits']['val']}}
        write_json(stage / 'dataset.json', result)
    return result


def build_rdd_training_extension(archive: Path, country: str, output: Path) -> dict:
    if country not in ('United_States', 'Norway', 'China_Drone', 'China_MotorBike'):
        raise ValueError('Extension must come from an RDD2022 country outside the base benchmark.')
    return write_dataset(rdd_samples(archive, country), output, ('pothole',), {
        'dataset_scope': 'rdd2022_training_extension', 'source': f'RDD2022 {country}',
        'archive_sha256': file_sha256(archive),
    }, required_splits=('train',), exclude_incompatible_images=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest='mode', required=True)
    merge = modes.add_parser('merge')
    for name in ('base', 'extra', 'output'):
        merge.add_argument(name, type=Path)
    rdd = modes.add_parser('rdd')
    rdd.add_argument('country')
    rdd.add_argument('archive', type=Path)
    rdd.add_argument('output', type=Path)
    args = parser.parse_args()
    report = (extend_training(args.base, args.extra, args.output) if args.mode == 'merge'
              else build_rdd_training_extension(args.archive, args.country, args.output))
    print(json.dumps(report['splits']))
