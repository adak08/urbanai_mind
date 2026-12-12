"""Build a COCO dataset for Chandigarh or an RDD2022 pothole benchmark."""

import argparse
import hashlib
import json
import math
import os
import shutil
import zipfile
from collections import Counter
from collections.abc import Iterable
from contextlib import contextmanager
from dataclasses import dataclass
from io import BytesIO
from itertools import chain
from pathlib import Path, PurePosixPath
from typing import Annotated, Literal
from xml.etree import ElementTree

from PIL import Image
from pydantic import BaseModel, ConfigDict, FiniteFloat, StringConstraints, field_validator


CLASSES = ("pothole", "footpath_surface_defect")
FOLD_DIR = {"train": "train2017", "val": "val2017", "test": "test2017"}
RDD_COUNTRIES = {"train": "India", "val": "Japan", "test": "Czech"}
RDD_RIGHTS = "CC BY-SA 4.0, doi:10.6084/m9.figshare.21431547.v1"
MAX_IMAGE_BYTES = 32 * 1024 * 1024
ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]


class Box(BaseModel):
    model_config = ConfigDict(extra="forbid")
    category: Literal["pothole", "footpath_surface_defect"]
    xyxy: tuple[FiniteFloat, FiniteFloat, FiniteFloat, FiniteFloat]


class LocalImage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: ShortText
    capture_group: ShortText
    split: Literal["train", "val", "test"]
    city: Literal["Chandigarh"]
    rights: ShortText
    use_authorized: Literal[True]
    boxes: list[Box]

    @field_validator("use_authorized", mode="before")
    @classmethod
    def require_explicit_authorization(cls, value: object) -> bool:
        if value is not True:
            raise ValueError("Image use must be explicitly authorized.")
        return True


class Manifest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    images: list[LocalImage]
    cvat_annotations_sha256: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")] | None = None


class IncompatibleImage(ValueError):
    """The original image cannot be safely matched to its annotation."""


@dataclass
class Sample:
    source_id: str
    capture_group: str
    split: str
    source: str
    rights: str
    boxes: list[Box]
    data: bytes
    declared_size: tuple[int, int] | None = None


def read_manifest(path: Path) -> Manifest:
    return Manifest.model_validate_json(path.read_bytes())


def resolve_local_image(base: Path, name: str) -> Path:
    candidate = (base / name).resolve()
    if Path(name).is_absolute() or not candidate.is_relative_to(base):
        raise ValueError("Manifest image paths must stay inside its folder.")
    if candidate.stat().st_size > MAX_IMAGE_BYTES:
        raise ValueError("An image exceeds the 32 MiB input limit.")
    return candidate


def check_box(box: Box, width: int, height: int, source_id: str) -> None:
    x1, y1, x2, y2 = box.xyxy
    if not (0 <= x1 < x2 <= width and 0 <= y1 < y2 <= height):
        raise ValueError(f"Annotation is outside its image: {source_id}")


def check_image(photo: Image.Image) -> None:
    if photo.width * photo.height > 24_000_000:
        raise IncompatibleImage("Image exceeds 24 megapixels.")
    if photo.getexif().get(274, 1) != 1:
        raise IncompatibleImage("Image EXIF orientation makes the annotation coordinate frame ambiguous.")
    if "A" in photo.getbands() or "transparency" in photo.info:
        raise IncompatibleImage("Flatten transparent images before annotation.")


def audit_coco_split(directory: Path, split: str, size: tuple[int, int], classes: list[str]) -> dict:
    """Check prepared annotations in model coordinates before a training run."""
    folder = FOLD_DIR[split]
    dataset = json.loads((directory / "annotations" / f"instances_{folder}.json").read_bytes())
    category_ids = {category["id"] for category in dataset["categories"]}
    if {category["name"] for category in dataset["categories"]} != set(classes):
        raise ValueError("COCO category names differ from the dataset manifest.")
    images = {image["id"]: image for image in dataset["images"]}
    if not images or len(images) != len(dataset["images"]):
        raise ValueError("COCO split has no images or has repeated image IDs.")
    for image in images.values():
        name = image["file_name"]
        if (Path(name).name != name or not (directory / folder / name).is_file()
                or min(image["height"], image["width"]) <= 0):
            raise ValueError("COCO image path or dimensions are invalid.")
    positives, small_boxes = set(), 0
    for box in dataset["annotations"]:
        image = images.get(box["image_id"])
        x, y, width, height = box["bbox"]
        if (image is None or box["category_id"] not in category_ids
                or not all(math.isfinite(value) for value in (x, y, width, height))
                or not (0 <= x < x + width <= image["width"] and 0 <= y < y + height <= image["height"])):
            raise ValueError("COCO split contains an invalid box, image or category reference.")
        scale = min(size[0] / image["height"], size[1] / image["width"])
        small_boxes += min(width, height) * scale <= 1
        positives.add(box["image_id"])
    if not positives:
        raise ValueError("COCO split contains no positive instances.")
    return {"images": len(images), "positive_images": len(positives), "boxes": len(dataset["annotations"]),
            "short_edge_at_most_one_pixel": small_boxes}


def build_fit_check(source: Path, output: Path) -> dict:
    """Select four clear annotated training images for a memorization check."""
    metadata_file = source / "dataset.json"
    metadata = json.loads(metadata_file.read_bytes())
    if metadata["dataset_scope"] != "rdd2022_country_benchmark" or metadata["classes"] != ["pothole"]:
        raise ValueError("Use the prepared pothole benchmark as the training source.")
    folder = FOLD_DIR["train"]
    labels = json.loads((source / "annotations" / f"instances_{folder}.json").read_bytes())
    images = {row["id"]: row for row in labels["images"]}
    counts = Counter(row["image_id"] for row in labels["annotations"])
    candidates = []
    for box in labels["annotations"]:
        image = images[box["image_id"]]
        x, y, width, height = box["bbox"]
        short_edge = min(width, height) * 416 / max(image["height"], image["width"])
        if counts[image["id"]] == 1 and x > 0 and y > 0 and x + width < image["width"] and y + height < image["height"]:
            candidates.append((short_edge, image, box))
    selected = sorted(candidates, key=lambda item: (-item[0], item[1]["id"]))[:4]
    if len(selected) != 4 or selected[-1][0] < 16:
        raise ValueError("The fit check needs four clear training annotations.")
    with new_dataset_directory(output) as stage:
        (stage / "annotations").mkdir()
        for split in ("train", "val"):
            target = FOLD_DIR[split]
            (stage / target).mkdir()
            for _, image, _ in selected:
                shutil.copyfile(source / folder / image["file_name"], stage / target / image["file_name"])
            write_json(stage / "annotations" / f"instances_{target}.json", {
                "images": [image for _, image, _ in selected], "annotations": [box for _, _, box in selected],
                "categories": labels["categories"],
            })
        result = {"dataset_scope": "rdd2022_training_fit_diagnostic", "classes": ["pothole"],
                  "source_dataset_sha256": file_sha256(metadata_file), "positive_images": len(selected), "negative_images": 0,
                  "split_countries": {"train": "India", "val": "India (same training images)"},
                  "purpose": "Memorization check on identical India training images. No holdout evidence.",
                  "image_ids": [image["id"] for _, image, _ in selected]}
        write_json(stage / "dataset.json", result)
    return result


def local_samples(path: Path, manifest: Manifest):
    base = path.resolve().parent
    for row in manifest.images:
        candidate = resolve_local_image(base, row.path)
        yield Sample(
            candidate.relative_to(base).as_posix(), row.capture_group, row.split,
            "Chandigarh authorized image", row.rights, row.boxes, candidate.read_bytes(),
        )


def read_rdd_annotation(data: bytes) -> tuple[tuple[int, int], list[Box]]:
    xml = data.decode("utf-8-sig")
    if "<!DOCTYPE" in xml.upper():
        raise ValueError("RDD annotation contains a DTD.")
    document = ElementTree.fromstring(xml)
    if document.tag != "annotation":
        raise ValueError("Expected a Pascal VOC annotation.")
    size = (int(document.findtext("size/width", "0")), int(document.findtext("size/height", "0")))
    boxes = [
        Box(category="pothole", xyxy=tuple(float(obj.findtext(f"bndbox/{field}", "nan")) for field in ("xmin", "ymin", "xmax", "ymax")))
        for obj in document.findall("object") if obj.findtext("name") == "D40"
    ]
    return size, boxes


def rdd_samples(path: Path, country: str = "India", split: str = "train"):
    with zipfile.ZipFile(path) as archive:
        candidates = []
        for raw_path in archive.namelist():
            name = PurePosixPath(raw_path)
            if (name.suffix.lower() == ".xml" and name.parts[-4:-1] == ("train", "annotations", "xmls")
                    and any(part.casefold() == country.casefold() for part in name.parts[:-4])):
                candidates.append(name)
        if not candidates:
            raise ValueError(f"Use an RDD2022 {country} ZIP containing {country}/train/annotations/xmls.")
        for name in sorted(candidates):
            if archive.getinfo(str(name)).file_size > 65_536:
                raise ValueError("RDD annotation exceeds the input limit.")
            size, boxes = read_rdd_annotation(archive.read(str(name)))
            image_path = name.parents[2] / "images" / name.with_suffix(".jpg").name
            if archive.getinfo(str(image_path)).file_size > MAX_IMAGE_BYTES:
                raise ValueError("RDD image exceeds the input limit.")
            yield Sample(str(image_path), f"rdd2022-{country.lower()}", split, f"RDD2022 {country}", RDD_RIGHTS, boxes,
                         archive.read(str(image_path)), size)


def write_json(path: Path, data: object) -> None:
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

def file_sha256(path: Path) -> str:
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def build_dataset(
    manifest_path: Path, output: Path, classes: tuple[str, ...], rdd_archive: Path | None = None,
    *, holdout_only: bool = False,
) -> dict:
    if not classes or len(set(classes)) != len(classes) or any(label not in CLASSES for label in classes):
        raise ValueError("Select distinct supported defect classes.")
    if rdd_archive and classes != ("pothole",):
        raise ValueError("Use RDD only for pothole-only training. It lacks footpath annotations.")
    manifest = read_manifest(manifest_path)
    if holdout_only and (rdd_archive or any(item.split != "test" for item in manifest.images)):
        raise ValueError("A Chandigarh holdout accepts only local images marked test.")
    groups = {"rdd2022-india": "train"} if rdd_archive else {}
    for item in manifest.images:
        if groups.setdefault(item.capture_group, item.split) != item.split:
            raise ValueError("A capture group crosses dataset splits.")

    samples = local_samples(manifest_path, manifest)
    if rdd_archive:
        samples = chain(samples, rdd_samples(rdd_archive))
    return write_dataset(samples, output, classes, {
        "dataset_scope": "chandigarh_holdout" if holdout_only else "chandigarh",
        "holdout_city": "Chandigarh",
        "inputs": {
            "local_manifest_sha256": file_sha256(manifest_path),
            "cvat_annotations_sha256": manifest.cvat_annotations_sha256,
            "rdd_archive_sha256": file_sha256(rdd_archive) if rdd_archive else None,
        },
    }, required_splits=("test",) if holdout_only else tuple(FOLD_DIR))


def build_rdd_benchmark(archives: tuple[Path, Path, Path], output: Path) -> dict:
    """Hold out entire countries to avoid splitting untracked capture sequences."""
    sources = [
        (split, country, path)
        for (split, country), path in zip(RDD_COUNTRIES.items(), archives, strict=True)
    ]
    return write_dataset(
        chain.from_iterable(rdd_samples(path, country, split) for split, country, path in sources),
        output,
        ("pothole",),
        {
            "dataset_scope": "rdd2022_country_benchmark",
            "holdout_city": None,
            "split_countries": RDD_COUNTRIES,
            "inputs": {
                "rdd_archives": {
                    split: {"country": country, "sha256": file_sha256(path)}
                    for split, country, path in sources
                },
            },
        },
        exclude_incompatible_images=True,
    )


@contextmanager
def new_dataset_directory(output: Path):
    target = output.resolve()
    target.mkdir(parents=True, exist_ok=False)
    created_directory = target.stat()
    try:
        yield target
    except BaseException:
        if not target.is_symlink() and target.exists() and os.path.samestat(created_directory, target.stat()):
            shutil.rmtree(target)
        raise


def write_dataset(
    samples: Iterable[Sample], output: Path, classes: tuple[str, ...], provenance: dict,
    *, exclude_incompatible_images: bool = False, required_splits: tuple[str, ...] = tuple(FOLD_DIR),
) -> dict:
    if output.exists():
        raise ValueError("Choose a new output directory so previous datasets stay reproducible.")
    image_hashes = {}
    categories = [{"id": index, "name": name} for index, name in enumerate(classes, 1)]
    category_ids = {item["name"]: item["id"] for item in categories}
    records = []
    excluded = []
    folds = {name: {"images": [], "annotations": [], "categories": categories} for name in required_splits}
    class_counts = {name: Counter() for name in folds}
    with new_dataset_directory(output) as stage:
        (stage / "annotations").mkdir()
        for split in folds:
            (stage / FOLD_DIR[split]).mkdir()

        def append(sample: Sample) -> None:
            with Image.open(BytesIO(sample.data), formats=["JPEG", "PNG"]) as photo:
                width, height = photo.size
                check_image(photo)
                if sample.declared_size and sample.declared_size != photo.size:
                    raise IncompatibleImage("RDD annotated dimensions differ from the source image.")
                image = photo.convert("RGB")
            pixels = hashlib.sha256(f"{width}x{height}:".encode("ascii"))
            pixels.update(image.tobytes())
            digest = pixels.hexdigest()
            for box in sample.boxes:
                check_box(box, width, height, sample.source_id)
            labels = sorted((box.category, box.xyxy) for box in sample.boxes if box.category in category_ids)
            if digest in image_hashes:
                previous_split, previous_labels = image_hashes[digest]
                if previous_split != sample.split:
                    raise ValueError("Identical image pixels occur in different dataset splits.")
                if previous_labels != labels:
                    raise ValueError("Identical image pixels have conflicting annotations.")
                return
            image_hashes[digest] = (sample.split, labels)
            image_id = len(records) + 1
            name = f"{digest}.jpg"
            fold = folds[sample.split]
            for box in sample.boxes:
                if box.category not in category_ids:
                    continue
                x1, y1, x2, y2 = box.xyxy
                box_width, box_height = x2 - x1, y2 - y1
                fold["annotations"].append({
                    "id": len(fold["annotations"]) + 1, "image_id": image_id,
                    "category_id": category_ids[box.category], "bbox": [x1, y1, box_width, box_height],
                    "area": box_width * box_height, "iscrowd": 0,
                })
                class_counts[sample.split][box.category] += 1
            fold["images"].append({"id": image_id, "file_name": name, "width": width, "height": height})
            clean = Image.new("RGB", image.size)
            clean.paste(image)
            clean.save(stage / FOLD_DIR[sample.split] / name, format="JPEG", quality=90)
            records.append({
                "image_id": image_id, "source_id": sample.source_id, "source": sample.source, "rights": sample.rights,
                "capture_group": sample.capture_group, "split": sample.split, "pixels_sha256": digest,
            })

        for item in samples:
            try:
                append(item)
            except IncompatibleImage as error:
                if not exclude_incompatible_images:
                    raise IncompatibleImage(f"{item.source_id}: {error}") from error
                excluded.append({
                    "source_id": item.source_id, "split": item.split, "reason": str(error),
                    "boxes": len(item.boxes),
                })
        for split, fold in folds.items():
            missing = [name for name in classes if class_counts[split][name] == 0]
            if missing:
                raise ValueError(f"{split} has no labeled examples for: {', '.join(missing)}.")
            if provenance["dataset_scope"] == "chandigarh_holdout":
                for name, category_id in category_ids.items():
                    positive_ids = {row["image_id"] for row in fold["annotations"] if row["category_id"] == category_id}
                    if len(positive_ids) == len(fold["images"]):
                        raise ValueError(f"The holdout needs reviewed images without {name}.")
            write_json(stage / "annotations" / f"instances_{FOLD_DIR[split]}.json", fold)

        metadata = {
            **provenance,
            "classes": list(classes),
            "splits": {
                split: {"images": len(fold["images"]), "boxes": dict(class_counts[split])}
                for split, fold in folds.items()
            },
            "records": records,
        }
        if exclude_incompatible_images:
            metadata["excluded_images"] = excluded
        pending_metadata = stage / "dataset.json.tmp"
        write_json(pending_metadata, metadata)
        pending_metadata.replace(stage / "dataset.json")
    return metadata


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--manifest", type=Path)
    source.add_argument("--rdd-benchmark", nargs=3, type=Path, metavar=("INDIA", "JAPAN", "CZECH"))
    source.add_argument("--fit-from", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--rdd-india-zip", type=Path)
    parser.add_argument("--holdout-only", action="store_true", help="Prepare a test-only Chandigarh dataset.")
    parser.add_argument("--class", dest="classes", action="append", choices=CLASSES)
    args = parser.parse_args()
    if args.fit_from:
        if args.rdd_india_zip or args.classes or args.holdout_only:
            parser.error("--fit-from selects only the prepared India training split.")
        print(json.dumps(build_fit_check(args.fit_from, args.output)))
        return
    if args.rdd_benchmark and (args.rdd_india_zip or args.classes or args.holdout_only):
        parser.error("--rdd-benchmark already selects potholes and accepts only its three country archives.")
    try:
        if args.rdd_benchmark:
            result = build_rdd_benchmark(tuple(args.rdd_benchmark), args.output)
        else:
            result = build_dataset(
                args.manifest, args.output, tuple(args.classes or ["pothole"]), args.rdd_india_zip,
                holdout_only=args.holdout_only,
            )
    except (OSError, ValueError, KeyError, zipfile.BadZipFile, ElementTree.ParseError, Image.DecompressionBombError) as error:
        parser.exit(1, f"Dataset preparation failed: {error}\n")
    summary = {"dataset_scope": result["dataset_scope"], "splits": result["splits"]}
    if "excluded_images" in result:
        summary["excluded_images"] = len(result["excluded_images"])
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
