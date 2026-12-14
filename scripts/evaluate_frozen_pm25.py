"""Evaluate frozen station forecasts on a future OpenAQ window without refitting."""

import argparse
import json
import os
from datetime import UTC, date, datetime, time, timedelta
from hashlib import file_digest
from pathlib import Path
from statistics import mean, quantiles

from sqlalchemy import create_engine

from backend.src.models.stations import STATIONS
from scripts.pm25_weather_archive import WEATHER_FEATURES, load_archive
from scripts.train_pm25_forecast import FEATURES, HORIZON, HOURLY, records, scores


def audit(directory, hours, start, stop, weather=None, weather_sources=None):
    import xgboost as xgb

    metadata = json.loads((directory / "evaluation.json").read_text(encoding="utf-8"))
    train = metadata["splits"]["train"]
    training_start = datetime.fromisoformat(train["from"])
    training_end = datetime.fromisoformat(train["through"])
    original_end = datetime.fromisoformat(metadata["splits"]["test"]["through"]) + HORIZON
    feature_names = FEATURES + WEATHER_FEATURES if weather is not None else FEATURES
    if (start <= original_end or metadata["feature_schema"] != list(feature_names)
            or metadata["horizon_hours"] != 6 or not metadata["predicts_residual"]):
        raise ValueError("The evaluation requires a compatible residual model and a future window")
    original = set(metadata["source_sha256"])
    if weather is not None and not {item["sha256"] for item in metadata["weather_sources"]} <= {
        item["sha256"] for item in (weather_sources or [])
    }:
        raise ValueError("Frozen model weather snapshots changed")
    training = [item for item in records([row for row in hours if set(row.hashes) <= original], weather)
                if training_start <= item[0] <= training_end]
    if len(training) != train["size"]:
        raise ValueError("Unable to reproduce the frozen model's training coverage")
    threshold = quantiles([item[2] for item in training], n=10, method="inclusive")[8]
    holdout = ([item for item in records(hours, weather) if start <= item[0] and item[0] + HORIZON < stop]
               if weather is not None else records([row for row in hours if start <= row.at < stop]))
    result = {"station": metadata["location_id"], "from": start.isoformat(), "before": stop.isoformat(),
              "count": len(holdout), "high_threshold": threshold}
    if not holdout:
        return result
    artifact = directory / "model.json"
    model = xgb.Booster(model_file=artifact, params={"nthread": 2})
    with artifact.open("rb") as stream:
        result["model_sha256"] = file_digest(stream, "sha256").hexdigest()
    raw = model.predict(xgb.DMatrix([item[1] for item in holdout], feature_names=list(feature_names)))
    baseline = [item[1][0] for item in holdout]
    actual = [item[2] for item in holdout]
    predictions = [max(0, prior + metadata["weight"] * float(delta))
                   for prior, delta in zip(baseline, raw, strict=True)]
    high = [(item[0], prediction, prior, value)
            for item, prediction, prior, value in zip(holdout, predictions, baseline, actual, strict=True)
            if value >= threshold]
    result.update(test=scores(predictions, actual), persistence=scores(baseline, actual), high_count=len(high),
                  interval_coverage=mean(abs(a - b) <= metadata["validation_interval_radius_ug_m3"]
                                         for a, b in zip(predictions, actual, strict=True)))
    if high:
        instants, predicted, prior, observed = zip(*high, strict=True)
        result.update(high_test=scores(predicted, observed), high_persistence=scores(prior, observed),
                      high_episodes=1 + sum(b - a > HORIZON for a, b in zip(instants, instants[1:])))
    result["source_sha256"] = sorted({digest for row in hours if start <= row.at < stop for digest in row.hashes})
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifacts", type=Path, required=True)
    parser.add_argument("--from", dest="start", type=date.fromisoformat, required=True)
    parser.add_argument("--through", type=date.fromisoformat, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--weather-archive", type=Path)
    parser.add_argument("--station", type=int, choices=[station.location_id for station in STATIONS])
    args = parser.parse_args()
    if args.start > args.through:
        parser.error("The end date must follow the start date")
    start = datetime.combine(args.start, time(), UTC)
    stop = datetime.combine(args.through + timedelta(days=1), time(), UTC)
    engine = create_engine(os.environ["DATABASE_URL"], connect_args={"timeout": 3})
    try:
        with engine.connect() as connection:
            results = [audit(args.artifacts / f"station-{station.location_id}", connection.execute(
                HOURLY, {"station": station.location_id, "sensor": station.sensor_id, "before": stop}
            ).all(), start, stop, *(load_archive(args.weather_archive, station) if args.weather_archive else (None, None)))
                       for station in STATIONS if args.station is None or station.location_id == args.station]
    finally:
        engine.dispose()
    with args.report.open("x", encoding="utf-8") as stream:
        json.dump(results, stream, indent=2)
    for result in results:
        print(json.dumps({key: value for key, value in result.items() if key != "source_sha256"}))


if __name__ == "__main__":
    main()
