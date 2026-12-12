"""Synthetic fixtures for the offline CV pipeline. No real measurements."""

import json
from io import BytesIO
from zipfile import ZipFile

import pytest
from PIL import Image
from pydantic import ValidationError

from ml.defect_dataset import audit_coco_split, build_dataset, build_rdd_benchmark
from ml.defect_metrics import operating_metrics, select_validation_confidence, validation_errors
from ml.defect_training_data import extend_training, label_path


@pytest.fixture
def manifest(tmp_path):
    images = []
    for number, split in enumerate(("train", "val", "test"), 1):
        path = tmp_path / f"synthetic-{number}.png"
        Image.new("RGB", (20, 20), (number * 50, 0, 0)).save(path)
        images.append({
            "path": path.name, "capture_group": f"synthetic-site-{number}", "split": split,
            "city": "Chandigarh", "rights": "Synthetic test fixture", "use_authorized": True,
            "boxes": [{"category": "pothole", "xyxy": [2, 3, 9, 11]}],
        })
    return tmp_path / "manifest.json", images


def save(path, images):
    path.write_text(json.dumps({"images": images}), encoding="utf-8")


def test_preflight_checks_boxes_after_dataset_preparation(tmp_path, manifest):
    manifest_path, images = manifest
    save(manifest_path, images)
    output = tmp_path / "prepared"
    build_dataset(manifest_path, output, classes=("pothole",))
    assert audit_coco_split(output, "train", (416, 416), ["pothole"]) == {
        "images": 1, "positive_images": 1, "boxes": 1, "short_edge_at_most_one_pixel": 0,
    }
    annotations = output / "annotations/instances_train2017.json"
    data = json.loads(annotations.read_bytes())
    data["annotations"][0]["bbox"][2] = 100
    annotations.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="invalid box"):
        audit_coco_split(output, "train", (416, 416), ["pothole"])


def test_training_extension_preserves_original_validation_and_excludes_holdout(tmp_path, manifest):
    from ml.defect_dataset import local_samples, read_manifest, write_dataset

    path, images = manifest
    save(path, images)
    base = tmp_path / 'base'
    build_dataset(path, base, ('pothole',))
    new_image = tmp_path / 'additional.png'
    Image.new('RGB', (20, 20), (9, 20, 10)).save(new_image)
    save(path, [{**images[0], 'path': new_image.name, 'capture_group': 'additional'}])
    extra = tmp_path / 'extra'
    write_dataset(local_samples(path, read_manifest(path)), extra, ('pothole',),
                  {'dataset_scope': 'synthetic', 'source': 'isolated synthetic fixture'}, required_splits=('train',))
    merged = tmp_path / 'merged'
    result = extend_training(base, extra, merged)
    assert result['splits']['train']['images'] == 2
    assert label_path(merged, 'val').read_bytes() == label_path(base, 'val').read_bytes()
    assert not (merged / 'test2017').exists()
    assert not label_path(merged, 'test').exists()
    assert len({row['image_id'] for row in result['records']}) == 3


def test_error_breakdown_matches_one_to_one_operating_point():
    ground_truth = {'images': [{'id': 1, 'height': 100, 'width': 100}, {'id': 2, 'height': 100, 'width': 100}],
                    'annotations': [{'id': 9, 'image_id': 1, 'category_id': 1, 'bbox': [0, 0, 10, 10]},
                                    {'id': 10, 'image_id': 1, 'category_id': 1, 'bbox': [50, 50, 2, 20]}]}
    predictions = [{'category_id': 1, 'image_id': image, 'bbox': box, 'score': score}
                   for image, box, score in [(1, [0, 0, 10, 10], .9), (1, [0, 0, 10, 10], .8),
                                              (1, [6, 0, 10, 10], .7), (2, [0, 0, 10, 10], .6)]]
    result = validation_errors(ground_truth, predictions, .5, (100, 100))
    assert result['false_positives'] == {'duplicate': 1, 'localization': 1, 'background': 1}
    assert result['box_thickness']['under_4px'] == {'ground_truth': 1, 'missed': 1}


def test_builds_grouped_coco_with_rdd_train_only(manifest, tmp_path):
    path, images = manifest
    save(path, images)
    xml = """<annotation><size><width>20</width><height>20</height></size>
    <object><name>D40</name><bndbox><xmin>1</xmin><ymin>1</ymin>
    <xmax>10</xmax><ymax>10</ymax></bndbox></object><object><name>D00</name></object></annotation>"""
    image = BytesIO()
    Image.new("RGB", (20, 20), (0, 50, 0)).save(image, format="JPEG")
    archive = tmp_path / "synthetic-rdd.zip"
    with ZipFile(archive, "w") as zipped:
        zipped.writestr("India/train/annotations/xmls/sample.xml", xml)
        zipped.writestr("India/train/images/sample.jpg", image.getvalue())
    output = tmp_path / "prepared"
    metadata = build_dataset(path, output, ("pothole",), archive)
    assert metadata["splits"] == {
        "train": {"images": 2, "boxes": {"pothole": 2}},
        "val": {"images": 1, "boxes": {"pothole": 1}},
        "test": {"images": 1, "boxes": {"pothole": 1}},
    }
    assert metadata["records"][-1]["split"] == "train"
    assert metadata["inputs"]["rdd_archive_sha256"]
    labels = json.loads((output / "annotations/instances_test2017.json").read_text(encoding="utf-8"))
    assert labels["annotations"][0]["bbox"] == [2, 3, 7, 8]
    assert labels["images"][0]["id"] == labels["annotations"][0]["image_id"]
    with pytest.raises(ValueError, match="lacks footpath"):
        build_dataset(path, tmp_path / "other", ("pothole", "footpath_surface_defect"), archive)


@pytest.fixture
def country_archives(tmp_path):
    archives = []
    d40 = """<object><name>D40</name><bndbox><xmin>1</xmin><ymin>1</ymin>
    <xmax>10</xmax><ymax>10</ymax></bndbox></object>"""
    for country_index, country in enumerate(("India", "Japan", "Czech"), 1):
        archive = tmp_path / f"{country}.zip"
        with ZipFile(archive, "w") as zipped:
            for index, label in enumerate((d40, "<object><name>D00</name></object>")):
                stem = f"{country}/train"
                xml = f"<annotation><size><width>20</width><height>20</height></size>{label}</annotation>"
                image = BytesIO()
                Image.new("RGB", (20, 20), (country_index * 50, index * 80, 0)).save(image, format="JPEG")
                zipped.writestr(f"{stem}/annotations/xmls/{index}.xml", xml)
                zipped.writestr(f"{stem}/images/{index}.jpg", image.getvalue())
            zipped.writestr(f"{country}/test/images/unlabeled.jpg", b"excluded by design")
        archives.append(archive)
    return tuple(archives)


def test_chandigarh_holdout_has_only_reviewed_test_images(manifest, tmp_path):
    path, images = manifest
    positive, negative = images[1:]
    negative["boxes"] = []
    save(path, [positive, negative])
    with pytest.raises(ValueError, match="only local images marked test"):
        build_dataset(path, tmp_path / "prepared", ("pothole",), holdout_only=True)

    positive["split"] = "test"
    save(path, [positive])
    output = tmp_path / "prepared"
    with pytest.raises(ValueError, match="needs reviewed images without pothole"):
        build_dataset(path, output, ("pothole",), holdout_only=True)
    assert not output.exists()

    save(path, [positive, negative])
    result = build_dataset(path, output, ("pothole",), holdout_only=True)
    assert result["dataset_scope"] == "chandigarh_holdout"
    assert result["splits"] == {"test": {"images": 2, "boxes": {"pothole": 1}}}
    assert not (output / "train2017").exists()
    assert not (output / "val2017").exists()
    assert (output / "annotations/instances_test2017.json").exists()


def test_country_benchmark_uses_public_labels_and_country_holdout(country_archives, tmp_path):
    output = tmp_path / "benchmark"
    result = build_rdd_benchmark(country_archives, output)
    assert result["dataset_scope"] == "rdd2022_country_benchmark"
    assert result["holdout_city"] is None
    assert result["split_countries"] == {"train": "India", "val": "Japan", "test": "Czech"}
    for split, country in result["split_countries"].items():
        assert result["splits"][split] == {"images": 2, "boxes": {"pothole": 1}}
        assert result["inputs"]["rdd_archives"][split]["country"] == country
        assert len(result["inputs"]["rdd_archives"][split]["sha256"]) == 64
        assert all(
            row["source"] == f"RDD2022 {country}" and "/train/images/" in row["source_id"]
            for row in result["records"] if row["split"] == split
        )


def test_country_benchmark_rejects_archives_in_the_wrong_order(country_archives, tmp_path):
    output = tmp_path / "benchmark"
    with pytest.raises(ValueError, match="RDD2022 India ZIP"):
        build_rdd_benchmark(tuple(reversed(country_archives)), output)
    assert not output.exists()


def test_country_benchmark_records_ambiguous_image_exclusions(country_archives, tmp_path):
    archived_image = BytesIO()
    exif = Image.Exif()
    exif[274] = 6
    Image.new("RGB", (20, 20)).save(archived_image, format="JPEG", exif=exif)
    with ZipFile(country_archives[1], "a") as archive:
        archive.writestr(
            "Japan/train/annotations/xmls/rotated.xml",
            "<annotation><size><width>20</width><height>20</height></size></annotation>",
        )
        archive.writestr("Japan/train/images/rotated.jpg", archived_image.getvalue())
    result = build_rdd_benchmark(country_archives, tmp_path / "benchmark")
    assert result["splits"]["val"]["images"] == 2
    assert result["excluded_images"] == [{
        "source_id": "Japan/train/images/rotated.jpg",
        "split": "val",
        "reason": "Image EXIF orientation makes the annotation coordinate frame ambiguous.",
        "boxes": 0,
    }]


@pytest.mark.parametrize("problem,message", [
    ("group", "capture group"),
    ("pixels", "pixels occur in different"),
    ("bounds", "outside its image"),
    ("missing", "test has no labeled examples"),
    ("authorization", "explicitly authorized"),
])
def test_rejects_invalid_dataset(manifest, tmp_path, problem, message):
    path, images = manifest
    if problem == "group":
        images[1]["capture_group"] = images[0]["capture_group"]
    elif problem == "pixels":
        images[1]["path"] = images[0]["path"]
    elif problem == "bounds":
        images[1]["boxes"][0]["xyxy"][2] = 21
    elif problem == "missing":
        images[2]["boxes"] = []
    else:
        images[2]["use_authorized"] = 1
    save(path, images)
    output = tmp_path / "prepared"
    with pytest.raises(ValidationError if problem == "authorization" else ValueError, match=message):
        build_dataset(path, output, ("pothole",))
    assert not output.exists()


def test_precision_recall_matches_each_box_once():
    truth = {
        "categories": [{"id": 1, "name": "pothole"}],
        "images": [{"id": 1}, {"id": 2}],
        "annotations": [
            {"category_id": 1, "image_id": 1, "bbox": [0, 0, 10, 10]},
            {"category_id": 1, "image_id": 2, "bbox": [0, 0, 10, 10]},
        ],
    }
    predictions = [
        {"category_id": 1, "image_id": 1, "bbox": [0, 0, 10, 10], "score": 0.7},
        {"category_id": 1, "image_id": 1, "bbox": [0, 0, 10, 10], "score": 0.9},
        {"category_id": 1, "image_id": 2, "bbox": [0, 0, 10, 10], "score": 0.2},
    ]
    assert operating_metrics(truth, predictions, 0.25)["pothole"] == {
        "ground_truth": 2, "true_positives": 1, "false_positives": 1,
        "false_negatives": 1, "precision": 0.5, "recall": 0.5,
    }
    assert operating_metrics(truth, [], 0.25)["pothole"]["precision"] is None
    with pytest.raises(ValueError, match="evaluated split"):
        operating_metrics(truth, [{**predictions[0], "image_id": 3}], 0.25)


def test_confidence_selection_uses_validation_f1():
    target = {"category_id": 1, "image_id": 1, "bbox": [0, 0, 10, 10]}
    truth = {
        "categories": [{"id": 1, "name": "pothole"}],
        "images": [{"id": 1}],
        "annotations": [target],
    }
    predictions = [
        {**target, "score": 0.48},
        {**target, "bbox": [20, 20, 10, 10], "score": 0.32},
    ]
    confidence, metrics, f1 = select_validation_confidence(truth, predictions, 0.25, 0.001)
    assert confidence == 0.35
    assert metrics["pothole"]["false_positives"] == 0
    assert f1 == 1.0
    assert select_validation_confidence(truth, [], 0.25, 0.001)[0] == 0.25
