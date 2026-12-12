"""Materialize the already-reviewed public development masks for an offline trial."""

import argparse
import hashlib
import json
import shutil
from io import BytesIO
from pathlib import Path, PurePosixPath
from zipfile import ZipFile

from PIL import Image

from ml.defect_dataset import FOLD_DIR, new_dataset_directory, write_json
from ml.defect_training_data import label_path, read_coco
from ml.footpath_dataset import ARCHIVE_MD5


def prepare(archive, dataset, output):
    with archive.open('rb') as source:
        digest = hashlib.file_digest(source, lambda: hashlib.md5(usedforsecurity=False)).hexdigest()
    metadata = json.loads((dataset / 'dataset.json').read_bytes())
    if digest != ARCHIVE_MD5 or metadata.get('archive_md5') != digest:
        raise ValueError('Use the verified Zenodo archive and its prepared development dataset.')
    records = {(r['split'], r['image_id']): r for r in metadata['records']}
    with ZipFile(archive) as source, new_dataset_directory(output) as destination:
        (destination / 'annotations').mkdir()
        for split, limit in [('train', 192), ('val', None)]:
            fold = FOLD_DIR[split]
            (destination / fold).mkdir()
            (destination / f'{fold}-masks').mkdir()
            coco = read_coco(dataset, split)
            selected = sorted(coco['images'], key=lambda row: hashlib.sha256(row['file_name'].encode()).digest())[:limit]
            keep = {row['id'] for row in selected}
            for row in selected:
                member = PurePosixPath(records[split, row['id']]['source_id']).with_suffix('.png')
                if len(member.parts) != 3 or member.parent.name.lower() != split:
                    raise ValueError('Only the matching publisher development fold may supply masks.')
                width, height = row['width'], row['height']
                with Image.open(BytesIO(source.read(str(member))), formats=['PNG']) as mask:
                    resized = mask.convert('L').resize((width, height), Image.Resampling.NEAREST)
                    counts = resized.histogram()
                    if not counts[255] or sum(counts[1:255]):
                        raise ValueError(f'Invalid reviewed binary mask: {member}')
                    resized.save(destination / f'{fold}-masks' / Path(row['file_name']).with_suffix('.png'))
                shutil.copyfile(dataset / fold / row['file_name'], destination / fold / row['file_name'])
            out_labels = (coco | {'images': selected, 'annotations': [a for a in coco['annotations'] if a['image_id'] in keep]})
            if limit is None:
                shutil.copyfile(label_path(dataset, split), label_path(destination, split))
            else:
                write_json(label_path(destination, split), out_labels)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('archive', 'dataset', 'output'):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    prepare(args.archive, args.dataset, args.output)
