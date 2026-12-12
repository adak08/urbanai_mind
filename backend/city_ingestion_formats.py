"""Bounded, offline extraction of tabular and spatial government source rows."""

import csv
import json
import os
from io import BytesIO, StringIO
from itertools import islice
from math import ceil
from threading import BoundedSemaphore
from zipfile import ZipFile

from pydantic import BaseModel, ConfigDict, Field


MAX_BYTES = 16 * 1024 * 1024
MAX_ROWS = 15000
OCR_SLOTS = BoundedSemaphore(2)


class Extraction(BaseModel, extra="forbid"):
    sheet: str | None = Field(None, max_length=100)
    header_row: int = Field(1, ge=0, le=200)
    pages: list[int] = Field(default_factory=list, max_length=20)
    table: int | None = Field(None, ge=1, le=100)
    ocr: bool = False


class Mapping(BaseModel):
    model_config = ConfigDict(extra="forbid")
    external_id: str = Field(max_length=160, min_length=1)
    label: str = Field(max_length=160, min_length=1)
    metric: str | None = Field(None, max_length=160)
    value: str | None = Field(None, max_length=160)
    unit: str | None = Field(None, max_length=160)
    status: str | None = Field(None, max_length=160)
    observed_on: str | None = Field(None, max_length=160)
    longitude: str | None = Field(None, max_length=160)
    latitude: str | None = Field(None, max_length=160)
    geometry: str | None = Field(None, max_length=160)


class MappingHint(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mapping: Mapping | None = None


def table_rows(rows, options, locator):
    iterator = iter(rows)
    if options.header_row:
        header = next(islice(iterator, options.header_row - 1, None), None)
    else:
        first = next(iterator, None)
        if first is None:
            return
        from itertools import chain

        header = [f"column_{n}" for n in range(1, len(first) + 1)]
        iterator = chain((first,), iterator)
    if not header or len(header) > 256:
        raise ValueError("Expected a header of at most 256 columns.")
    names = [str(cell).strip() if cell is not None else "" for cell in header]
    if not any(names):
        raise ValueError("The selected header is empty. Choose a different row or use header_row 0.")
    if any(len(name) > 160 for name in names) or len(set(filter(None, names))) != sum(bool(name) for name in names):
        raise ValueError("Column names must be distinct and at most 160 characters.")
    for number, row in enumerate(iterator, start=options.header_row + 1):
        if number > options.header_row + MAX_ROWS:
            raise ValueError("The input exceeds the row limit.")
        if any(cell not in (None, "") for cell in row):
            if len(row) > len(names):
                raise ValueError(f"Unexpected columns in {locator} row {number}.")
            yield {name: cell for name, cell in zip(names, row) if name} | {"_locator": f"{locator} row {number}"}


def pdf_rows(raw, options):
    import pymupdf

    if not options.pages or len(set(options.pages)) != len(options.pages):
        raise ValueError("Choose distinct PDF page numbers for review.")
    if not raw.startswith(b"%PDF-"):
        raise ValueError("The snapshot is not a PDF.")
    with pymupdf.open(stream=raw, filetype="pdf") as document:
        if document.needs_pass or any(not 1 <= page <= len(document) for page in options.pages):
            raise ValueError("PDF is encrypted or the selected page is unavailable.")
        for index in options.pages:
            page = document[index - 1]
            if options.ocr and len(page.get_text().strip()) < 25:
                data = ocr_page(page)
                with pymupdf.open(stream=data, filetype="pdf") as searchable:
                    tables = searchable[0].find_tables(strategy="text").tables
                    for number, table in enumerate(tables, start=1):
                        if options.table is None or options.table == number:
                            yield from table_rows(table.extract(), options, f"page {index} OCR table {number}")
            else:
                for number, table in enumerate(page.find_tables().tables, start=1):
                    if options.table is None or options.table == number:
                        yield from table_rows(table.extract(), options, f"page {index} table {number}")


def ocr_page(page):
    if not os.environ.get("TESSDATA_PREFIX"):
        raise ValueError("English OCR is unavailable. Set TESSDATA_PREFIX to reviewed language data.")
    width, height = ceil(page.rect.width * 165 / 72), ceil(page.rect.height * 165 / 72)
    if min(width, height) < 1 or max(width, height) > 6000 or width * height > 10_500_000:
        raise ValueError("Scanned page exceeds the OCR pixel guard.")
    if not OCR_SLOTS.acquire(blocking=False):
        raise ValueError("OCR capacity is busy. Retry this snapshot shortly.")
    try:
        return page.get_pixmap(dpi=165).pdfocr_tobytes(language="eng", tessdata=os.environ["TESSDATA_PREFIX"])
    except RuntimeError:
        raise ValueError("OCR could not read this page with the configured English data.") from None
    finally:
        OCR_SLOTS.release()


def extract_rows(raw, format_name, options):
    if not 0 < len(raw) <= MAX_BYTES:
        raise ValueError("Snapshot must be between 1 byte and 16 MiB.")
    if format_name == "csv":
        rows = list(table_rows(csv.reader(StringIO(raw.decode("utf-8-sig")), strict=True), options, "CSV"))
    elif format_name == "xlsx":
        from openpyxl import load_workbook

        with ZipFile(BytesIO(raw)) as archive:
            if len(archive.infolist()) > 256 or sum(item.file_size for item in archive.infolist()) > 40 * 1024 * 1024:
                raise ValueError("Excel archive expands beyond the supported bounds.")
            if any("vbaproject" in name.lower() or name.lower().startswith("xl/embeddings/") for name in archive.namelist()):
                raise ValueError("Excel uploads must be macro-free and have no embedded files.")
        workbook = load_workbook(BytesIO(raw), read_only=True, data_only=True, keep_links=False)
        try:
            sheet = workbook[options.sheet] if options.sheet else workbook.active
            if sheet.max_column > 256:
                raise ValueError("Excel sheet exceeds the column limit.")
            rows = list(table_rows(sheet.values, options, f"sheet {sheet.title}"))
        finally:
            workbook.close()
    elif format_name == "pdf":
        rows = list(islice(pdf_rows(raw, options), MAX_ROWS + 1))
    else:
        data = json.loads(raw)
        if isinstance(data, dict) and data.get("type") == "FeatureCollection":
            features = data.get("features")
            if not isinstance(features, list) or len(features) > MAX_ROWS:
                raise ValueError("Expected a bounded GeoJSON feature list.")
            data = []
            for feature in features:
                if not isinstance(feature, dict) or feature.get("type") != "Feature":
                    raise ValueError("Expected a GeoJSON Feature.")
                properties = {} if feature.get("properties") is None else feature["properties"]
                if not isinstance(properties, dict) or "geometry" in properties:
                    raise ValueError("GeoJSON properties must be an object without an embedded geometry field.")
                if "id" in feature and "id" not in properties:
                    properties = properties | {"id": feature["id"]}
                data.append(properties | {"geometry": feature.get("geometry")})
        elif isinstance(data, dict):
            data = data.get("records")
        if not isinstance(data, list) or any(not isinstance(row, dict) for row in data):
            raise ValueError("Expected JSON records or a GeoJSON FeatureCollection.")
        rows = [row | {"_locator": f"JSON row {number}"} for number, row in enumerate(data, 1)]
    if not rows or len(rows) > MAX_ROWS:
        raise ValueError("No usable records found within the extraction limits.")
    return rows
