"""Train only when audited station history can support chronological evaluation."""

import argparse
import json
import math
import os
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from statistics import mean, quantiles

from sqlalchemy import create_engine, text

from backend.src.models.stations import STATIONS
from scripts.pm25_weather_archive import WEATHER_FEATURES, load_archive


HOUR = timedelta(hours=1)
HORIZON = 6 * HOUR
FEATURES = ("lag_0", "lag_1", "lag_3", "lag_6", "lag_24", "mean_6h", "mean_24h",
            "available_6h", "available_24h", "utc_hour", "weekday")

HOURLY = text("""
    WITH canonical AS (
        SELECT DISTINCT ON (reading.observed_at)
            reading.observed_at, reading.concentration_ug_m3, sample.sha256, sample.archive_url
        FROM pm25_samples AS sample JOIN pm25_readings AS reading ON reading.sample_sha256=sample.sha256
        WHERE sample.city_id='IN-CH' AND sample.location_id=:station AND sample.sensor_id=:sensor
          AND extract(second FROM reading.observed_at)=0
          AND mod(CAST(extract(minute FROM reading.observed_at) AS integer), 15) = 0
          AND (CAST(:before AS timestamptz) IS NULL OR reading.observed_at < :before)
        ORDER BY reading.observed_at, sample.retrieved_at DESC, sample.sha256
    )
    SELECT date_trunc('hour', observed_at, 'UTC') AS at, avg(concentration_ug_m3) AS value,
           array_agg(DISTINCT sha256) AS hashes, array_agg(DISTINCT archive_url) AS sources
    FROM canonical GROUP BY at HAVING count(*) >= 3 ORDER BY at
""")


def records(hourly, weather=None):
    # Legacy artifacts use hour-start keys. Weather-aligned origins are at the end of the completed PM window.
    shift = HOUR if weather is not None else timedelta()
    series = {row.at + shift: float(row.value) for row in hourly}
    examples = []
    for instant in sorted(series):
        if instant + HORIZON not in series:
            continue
        features = features_at(series, instant)
        if features is None:
            continue
        if weather is not None:
            target_weather = weather.get(instant + HORIZON)
            if target_weather is None:
                continue
            # The archive values for the target were forecast 24 hours ahead, 18 hours before this origin.
            features.extend(target_weather)
        examples.append((instant, features, series[instant + HORIZON]))
    return examples


def features_at(series, instant):
    past = [series.get(instant - lag * HOUR) for lag in range(25)]
    required = [past[lag] for lag in (0, 1, 3, 6, 24)]
    recent = [item for item in past[:6] if item is not None]
    daily = [item for item in past[:24] if item is not None]
    if any(value is None for value in required) or len(recent) < 5 or len(daily) < 18:
        return None
    return [*required, mean(recent), mean(daily), len(recent), len(daily), instant.hour, instant.weekday()]


def chronological(examples):
    validation_at = examples[len(examples) * 7 // 10][0]
    test_at = examples[len(examples) * 85 // 100][0]
    return (
        [item for item in examples if item[0] + HORIZON < validation_at],
        [item for item in examples if validation_at <= item[0] and item[0] + HORIZON < test_at],
        [item for item in examples if item[0] >= test_at],
    )


def scores(predictions, actual):
    errors = [abs(prediction - value) for prediction, value in zip(predictions, actual, strict=True)]
    return {"mae": mean(errors), "rmse": math.sqrt(mean(error * error for error in errors))}


def train(station, hourly, output: Path | None, *, residual: bool = False, robust: bool = False,
          weather=None, weather_sources=None) -> dict:
    examples = records(hourly, weather)
    feature_names = FEATURES + WEATHER_FEATURES if weather is not None else FEATURES
    objective = "reg:absoluteerror" if robust else "reg:squarederror"
    summary = {"location_id": station.location_id, "sensor_id": station.sensor_id,
               "qualified_hours": len(hourly), "complete_examples": len(examples), "objective": objective,
               "weather_sources": weather_sources or []}
    if len(examples) < 720 or examples[-1][0] - examples[0][0] < timedelta(days=90):
        return {**summary, "status": "insufficient_history"}
    training, validation, testing = chronological(examples)
    if any(len(split) < 100 for split in (training, validation, testing)):
        return {**summary, "status": "insufficient_split_coverage"}
    if output is None:
        return {**summary, "status": "ready_for_local_evaluation"}
    import xgboost as xgb

    def data(split, *, fitting=False):
        labels = [item[2] - item[1][0] if fitting and residual else item[2] for item in split]
        return xgb.DMatrix([item[1] for item in split], label=labels, feature_names=list(feature_names))

    model = xgb.train({"objective": objective, "eta": 0.05, "max_depth": 4, "nthread": 2, "seed": 42},
                      data(training, fitting=True), num_boost_round=200, verbose_eval=False)
    validation_actual = [item[2] for item in validation]
    validation_baseline = [item[1][0] for item in validation]
    validation_raw = model.predict(data(validation)).tolist()

    def combine(raw, baseline, weight):
        return [max(0, prior + weight * (value if residual else value - prior))
                for value, prior in zip(raw, baseline, strict=True)]

    selected_weight = min((0.25, 0.5, 0.75, 1) if residual else (1,),
                          key=lambda weight: scores(combine(validation_raw, validation_baseline, weight),
                                                    validation_actual)["mae"])
    validation_predictions = combine(validation_raw, validation_baseline, selected_weight)
    validated = scores(validation_predictions, validation_actual)
    persistence_validation = scores(validation_baseline, validation_actual)
    if validated["mae"] >= persistence_validation["mae"]:
        return {**summary, "status": "validation_did_not_beat_persistence", "validation": validated,
                "persistence_validation": persistence_validation}
    actual = [item[2] for item in testing]
    baseline = [item[1][0] for item in testing]
    predictions = combine(model.predict(data(testing)).tolist(), baseline, selected_weight)
    metrics = scores(predictions, actual)
    persistence = scores(baseline, actual)
    residuals = [abs(a - b) for a, b in zip(validation_predictions, validation_actual, strict=True)]
    radius = quantiles(residuals, n=10, method="inclusive")[8]
    high_threshold = quantiles([row[2] for row in training], n=10, method="inclusive")[8]
    high_errors = [abs(prediction - value) for prediction, value in zip(predictions, actual, strict=True)
                   if value >= high_threshold]
    coverage = mean(abs(prediction - value) <= radius for prediction, value in zip(predictions, actual, strict=True))
    accepted = coverage >= 0.8 and all(metrics[key] < persistence[key] for key in ("mae", "rmse"))
    result = {
        **summary, "status": "candidate" if accepted else "rejected",
        "validation": validated, "persistence_validation": persistence_validation,
        "test": metrics, "persistence_test": persistence, "high_pollution_mae": mean(high_errors) if high_errors else None,
        "high_pollution_test_count": len(high_errors), "validation_interval_radius_ug_m3": radius,
        "test_interval_coverage": coverage, "weight": selected_weight, "predicts_residual": residual,
        "feature_schema": list(feature_names), "horizon_hours": 6,
        "model_version": ("pm25-lag-xgboost-residual-mae-v1" if robust else
                          "pm25-lag-xgboost-residual-v1" if residual else "pm25-lag-xgboost-v2")
                         + ("-weather-lead24" if weather is not None else ""),
        "trained_at": datetime.now().astimezone().isoformat(),
        "source_sha256": sorted({digest for row in hourly for digest in row.hashes}),
        "source_urls": sorted({url for row in hourly for url in row.sources}),
        "splits": {name: {"size": len(split), "from": split[0][0].isoformat(), "through": split[-1][0].isoformat()}
                   for name, split in (("train", training), ("validation", validation), ("test", testing))},
    }
    if result["status"] == "candidate":
        target = output / f"station-{station.location_id}"
        target.mkdir(parents=True, exist_ok=False)
        model.save_model(target / "model.json")
        (target / "evaluation.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="Evaluate and export qualified candidates under a new local directory.")
    parser.add_argument("--through", type=date.fromisoformat, help="Include observations through this UTC date.")
    parser.add_argument("--residual", action="store_true", help="Fit the change from persistence and tune blend on validation.")
    parser.add_argument("--robust", action="store_true", help="Fit residuals with an absolute-error objective.")
    parser.add_argument("--report", type=Path, help="Save diagnostics, held-out outcomes, and complete source provenance.")
    parser.add_argument("--weather-archive", type=Path, help="Use verified fixed-lead Open-Meteo snapshots.")
    parser.add_argument("--station", type=int, choices=[station.location_id for station in STATIONS])
    args = parser.parse_args()
    if args.robust and not args.residual:
        parser.error("--robust requires --residual")
    before = datetime.combine(args.through + timedelta(days=1), time(), UTC) if args.through else None
    results = []
    engine = create_engine(os.environ["DATABASE_URL"], connect_args={"timeout": 3})
    try:
        for station in STATIONS:
            if args.station is not None and station.location_id != args.station:
                continue
            with engine.connect() as connection:
                rows = connection.execute(HOURLY, {"station": station.location_id, "sensor": station.sensor_id,
                                                   "before": before}).all()
            weather, sources = load_archive(args.weather_archive, station) if args.weather_archive else (None, None)
            result = train(station, rows, args.output, residual=args.residual, robust=args.robust,
                           weather=weather, weather_sources=sources)
            results.append(result)
            print(json.dumps({key: value for key, value in result.items()
                              if key not in ("source_sha256", "source_urls", "weather_sources")}),
                  flush=True)
    finally:
        engine.dispose()
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        with args.report.open("x", encoding="utf-8") as stream:
            json.dump(results, stream, indent=2)


if __name__ == "__main__":
    main()
