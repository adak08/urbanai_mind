"""Convert a reviewed CVAT for images 1.1 export to a Chandigarh defect manifest."""

import argparse
import csv
import hashlib
import json
from pathlib import Path
from xml.etree import ElementTree

from PIL import Image

from ml.defect_dataset import Box, LocalImage, Manifest, check_box, check_image, resolve_local_image


REVIEW_FIELDS = {"path", "capture_group", "split", "rights", "use_authorized", "review"}
MAX_XML_BYTES = 32 * 1024 * 1024


def read_reviews(path: Path) -> dict:
    with path.open(encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source)
        if not reader.fieldnames or set(reader.fieldnames) != REVIEW_FIELDS or len(reader.fieldnames) != len(REVIEW_FIELDS):
            raise ValueError("The review CSV must use the documented six columns.")
        reviews = {}
        for row in reader:
            if None in row or any(value is None for value in row.values()):
                raise ValueError(f"Malformed review CSV row {reader.line_num}.")
            name = row["path"].strip()
            if not name or name in reviews:
                raise ValueError(f"Empty or duplicate image path in review CSV row {reader.line_num}.")
            reviews[name] = row
    return reviews


def convert(xml_path: Path, reviews_path: Path, output: Path) -> Manifest:
    if xml_path.stat().st_size > MAX_XML_BYTES:
        raise ValueError("The CVAT XML is too large. Export the work in smaller batches.")
    raw = xml_path.read_bytes()
    xml = raw.decode("utf-8-sig")
    if "<!DOCTYPE" in xml.upper():
        raise ValueError("CVAT XML cannot contain a DTD.")
    root = ElementTree.fromstring(xml)
    if root.tag != "annotations" or root.findtext("version") != "1.1" or root.findall("track"):
        raise ValueError("Export CVAT for images 1.1 with rectangle annotations.")

    reviews = read_reviews(reviews_path)
    base = output.resolve().parent
    images = []
    visited_paths = set()
    groups = {}
    for frame in root.findall("image"):
        name = frame.attrib["name"]
        review = reviews.pop(name, None)
        if review is None or review["use_authorized"].strip() != "true":
            raise ValueError(f"Missing review or explicit training authorization for {name}.")
        path = resolve_local_image(base, name)
        if path in visited_paths:
            raise ValueError(f"Duplicate image in CVAT XML: {name}.")
        visited_paths.add(path)
        with Image.open(path, formats=["JPEG", "PNG"]) as image:
            size = (int(frame.attrib["width"]), int(frame.attrib["height"]))
            if size != image.size:
                raise ValueError(f"CVAT dimensions do not match {name}.")
            check_image(image)
            image.load()

        boxes = []
        for shape in frame:
            if shape.tag != "box" or float(shape.get("rotation", "0")) != 0 or shape.get("outside", "0") != "0":
                raise ValueError(f"Use visible, axis-aligned rectangles for {name}.")
            box = Box(
                category=shape.attrib["label"],
                xyxy=tuple(float(shape.attrib[key]) for key in ("xtl", "ytl", "xbr", "ybr")),
            )
            check_box(box, *size, name)
            boxes.append(box)

        if review["review"].strip() != ("positive" if boxes else "negative"):
            raise ValueError(f"Review status must agree with the boxes for {name}.")
        record = LocalImage(
            path=path.relative_to(base).as_posix(), capture_group=review["capture_group"],
            split=review["split"], city="Chandigarh", rights=review["rights"],
            use_authorized=True, boxes=boxes,
        )
        if groups.setdefault(record.capture_group, record.split) != record.split:
            raise ValueError(f"A capture group crosses dataset splits: {record.capture_group}.")
        images.append(record)
    if reviews:
        raise ValueError(f"{len(reviews)} reviewed images are absent from the CVAT XML.")
    if not images:
        raise ValueError("The CVAT XML contains no images.")

    manifest = Manifest(images=images, cvat_annotations_sha256=hashlib.sha256(raw).hexdigest())
    payload = manifest.model_dump_json(indent=2)
    with output.open("x", encoding="utf-8") as destination:
        destination.write(payload + "\n")
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--xml", required=True, type=Path)
    parser.add_argument("--reviews", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    try:
        manifest = convert(args.xml, args.reviews, args.output)
    except (OSError, ValueError, KeyError, ElementTree.ParseError, Image.DecompressionBombError) as error:
        parser.exit(1, f"CVAT import failed: {error}\n")
    print(json.dumps({"images": len(manifest.images), "boxes": sum(len(item.boxes) for item in manifest.images)}))


if __name__ == "__main__":
    main()
