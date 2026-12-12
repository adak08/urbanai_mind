"""Synthetic image and mask pairs for development preprocessing tests."""

import hashlib
from io import BytesIO
from zipfile import ZipFile

import pytest
from PIL import Image

from ml.defect_dataset import IncompatibleImage
from ml import footpath_dataset
from ml.footpath_dataset import derive_sample


def encoded(image, format):
    buffer = BytesIO()
    image.save(buffer, format=format)
    return buffer.getvalue()


def test_binary_mask_preserves_distinct_damage_regions_and_measures_source_area():
    photo = Image.new("RGB", (16, 12))
    mask = Image.new("L", photo.size)
    mask.paste(255, (2, 3, 5, 7))
    mask.paste(255, (8, 6, 10, 8))
    sample, stats = derive_sample(encoded(photo, "JPEG"), encoded(mask, "PNG"), "Train/synthetic.jpg", "train")
    assert [box.xyxy for box in sample.boxes] == [(2, 3, 5, 7), (8, 6, 10, 8)]
    assert stats["components"] == 2
    assert stats["annotated_image_fraction"] == 16 / (16 * 12)


def test_rejects_unaligned_or_nonbinary_mask():
    photo = encoded(Image.new("RGB", (16, 12)), "JPEG")
    for mask, message in ((Image.new("L", (8, 6)), "dimensions"), (Image.new("L", (16, 12), 128), "pixel values")):
        with pytest.raises(IncompatibleImage, match=message):
            derive_sample(photo, encoded(mask, "PNG"), "Train/synthetic.jpg", "train")


def test_development_preparation_never_reads_test_images(tmp_path, monkeypatch):
    archive = tmp_path / "synthetic.zip"
    mask = Image.new("L", (16, 12))
    mask.paste(255, (2, 3, 5, 7))
    with ZipFile(archive, "w") as source:
        for name, number in [("Train", 1), ("Val", 2)]:
            stem = f"Synthetic/{name}/{number}"
            source.writestr(f"{stem}.jpg", encoded(Image.new("RGB", mask.size, (number * 60, 0, 0)), "JPEG"))
            source.writestr(f"{stem}.png", encoded(mask, "PNG"))
        source.writestr("Synthetic/Train/misnamed.jpg", encoded(Image.new("RGB", mask.size), "JPEG"))
        source.writestr("Synthetic/Train/misnamed.png", b"unreadable development mask")
        duplicate = encoded(Image.new("RGB", mask.size, (0, 60, 0)), "JPEG")
        for split in ("Train", "Val"):
            source.writestr(f"Synthetic/{split}/{split}-duplicate.jpg", duplicate)
            source.writestr(f"Synthetic/{split}/{split}-duplicate.png", encoded(mask, "PNG"))
        source.writestr("Synthetic/Test/held-out.jpg", b"unreadable test image")
        source.writestr("Synthetic/Test/held-out.png", b"unreadable test mask")
    monkeypatch.setattr(footpath_dataset, "ARCHIVE_MD5", hashlib.md5(archive.read_bytes(), usedforsecurity=False).hexdigest())
    monkeypatch.setattr(footpath_dataset, "DEVELOPMENT_SPLITS", {"Train": 3, "Val": 2})
    result = footpath_dataset.build_footpath_development(archive, tmp_path / "prepared")
    assert set(result["splits"]) == {"train", "val"}
    assert len(result["mask_statistics"]) == 2
    assert [item["source_id"] for item in result["excluded_images"]] == [
        "Synthetic/Train/misnamed.jpg", "Synthetic/Train/Train-duplicate.jpg", "Synthetic/Val/Val-duplicate.jpg",
    ]
