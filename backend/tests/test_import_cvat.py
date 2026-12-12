import csv
import json
from xml.etree import ElementTree

import pytest
from PIL import Image

from ml.defect_dataset import build_dataset
from ml.import_cvat import convert


@pytest.fixture
def batch(tmp_path):
    xml = ElementTree.Element("annotations")
    ElementTree.SubElement(xml, "version").text = "1.1"
    reviews = []
    for index, split in enumerate(("train", "val", "test", "test")):
        name = f"synthetic-{index}.png"
        Image.new("RGB", (30, 20), (index * 25, 0, 0)).save(tmp_path / name)
        frame = ElementTree.SubElement(xml, "image", name=name, width="30", height="20")
        if index != 3:
            ElementTree.SubElement(
                frame, "box", label="pothole", xtl="2.5", ytl="3", xbr="15", ybr="12",
            )
        reviews.append({
            "path": name, "capture_group": f"synthetic-site-{index}", "split": split,
            "rights": "Synthetic test fixture", "use_authorized": "true",
            "review": "negative" if index == 3 else "positive",
        })
    return xml, reviews


def save_batch(path, xml, reviews):
    xml_path, review_path = path / "annotations.xml", path / "reviews.csv"
    ElementTree.ElementTree(xml).write(xml_path, encoding="utf-8")
    with review_path.open("w", newline="", encoding="utf-8") as destination:
        writer = csv.DictWriter(destination, fieldnames=list(reviews[0]))
        writer.writeheader()
        writer.writerows(reviews)
    return xml_path, review_path


def test_cvat_export_flows_to_coco_with_reviewed_negative(batch, tmp_path):
    xml, reviews = batch
    sources = save_batch(tmp_path, xml, reviews)
    manifest_path = tmp_path / "manifest.json"
    manifest = convert(*sources, manifest_path)
    output = tmp_path / "dataset"
    metadata = build_dataset(manifest_path, output, ("pothole",))
    assert metadata["inputs"]["cvat_annotations_sha256"] == manifest.cvat_annotations_sha256
    annotation = json.loads((output / "annotations/instances_test2017.json").read_text(encoding="utf-8"))
    assert len(annotation["images"]) == 2
    assert [box["bbox"] for box in annotation["annotations"]] == [[2.5, 3, 12.5, 9]]
    with pytest.raises(FileExistsError):
        convert(*sources, manifest_path)


@pytest.mark.parametrize("problem, expected", [
    ("unreviewed", "Missing review"),
    ("unauthorized", "training authorization"),
    ("bad_size", "dimensions"),
    ("path_escape", "stay inside"),
    ("missing_box", "status must agree"),
    ("different_splits", "group crosses"),
    ("polygon", "axis-aligned"),
])
def test_cvat_import_rejects_incomplete_or_invalid_batch(batch, tmp_path, problem, expected):
    xml, reviews = batch
    frame = xml.find("image")
    if problem == "unreviewed":
        reviews.pop(0)
    elif problem == "unauthorized":
        reviews[0]["use_authorized"] = "false"
    elif problem == "bad_size":
        frame.set("width", "31")
    elif problem == "path_escape":
        frame.set("name", "../synthetic-0.png")
        reviews[0]["path"] = "../synthetic-0.png"
    elif problem == "missing_box":
        frame.remove(frame.find("box"))
    elif problem == "different_splits":
        reviews[1]["capture_group"] = reviews[0]["capture_group"]
    else:
        frame.find("box").tag = "polygon"
    sources = save_batch(tmp_path, xml, reviews)
    output = tmp_path / "manifest.json"
    with pytest.raises(ValueError, match=expected):
        convert(*sources, output)
    assert not output.exists()
