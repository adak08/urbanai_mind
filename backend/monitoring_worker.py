"""Dedicated APScheduler worker for validated weather, PM2.5 and warning checks."""

import argparse
import json
import logging
import os
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from statistics import mean, stdev
from uuid import uuid4

from apscheduler.schedulers.blocking import BlockingScheduler
from fastapi import HTTPException
from sqlalchemy import create_engine, text

from backend.copilot import CopilotContext, CopilotQuery, build_copilot_workflow
from backend.current_pm25 import create_pm25_reader
from backend.current_weather import create_weather_reader
from backend.early_warnings import anomaly_score
from backend.inspection_priority import PRIORITY_SCORES
from backend.pollution_forecast import forecast_pollution


LOG = logging.getLogger(__name__)
LOCK_ID = 42101716
CPCB_PM25_REFERENCE = "https://cpcb.nic.in/openpdffile.php?id=UHVibGljYXRpb25GaWxlLzk5OV8xNzM1NjIyNTA0X21lZGlhcGhvdG8xNjkzMC5wZGY%3D#page=7"
BASELINE = text("""
    WITH observations AS (
        SELECT observed_at,value,'worker' AS source, retrieved_at
        FROM monitoring_pm25 WHERE station_id=:station AND sensor_id=:sensor
            AND averaging_period_minutes IS NOT DISTINCT FROM CAST(:period AS integer)
        UNION ALL
        SELECT r.observed_at,r.concentration_ug_m3 AS value,'archive' AS source,s.retrieved_at
        FROM pm25_samples s JOIN pm25_readings r ON r.sample_sha256=s.sha256
        WHERE s.city_id='IN-CH' AND s.location_id=:station AND s.sensor_id=:sensor AND CAST(:period AS integer) IS NULL
    )
    SELECT DISTINCT ON (CAST(observed_at AT TIME ZONE 'UTC' AS date)) value, source
    FROM observations
    WHERE observed_at < date_trunc('day', CAST(:observed AS timestamptz), 'UTC')
      AND observed_at >= CAST(:observed AS timestamptz) - interval '30 days'
      AND extract(hour FROM observed_at AT TIME ZONE 'UTC') =
          extract(hour FROM CAST(:observed AS timestamptz) AT TIME ZONE 'UTC')
    ORDER BY CAST(observed_at AT TIME ZONE 'UTC' AS date), observed_at DESC, source DESC, retrieved_at DESC, value
""")
REPORT_ACTIVITY = text("""
    WITH canonical AS (
        SELECT DISTINCT ON (COALESCE(report.incident_id, report.id))
            report.h3_id, report.category, review.reviewed_at
        FROM citizen_reports AS report
        JOIN LATERAL (
            SELECT reviewed_at FROM report_reviews WHERE report_id = report.id AND decision = 'verified'
            ORDER BY reviewed_at LIMIT 1
        ) AS review ON true
        JOIN geo_cells AS cell ON cell.city_id = report.city_id AND cell.h3_id = report.h3_id
        WHERE report.city_id = 'IN-CH' AND report.status = 'submitted' AND report.verification_status = 'verified'
        ORDER BY COALESCE(report.incident_id, report.id), review.reviewed_at, report.id
    ), daily AS (
        SELECT h3_id, category, date_trunc('day', reviewed_at, 'UTC') AS day, count(*) AS value
        FROM canonical
        WHERE reviewed_at >= CAST(:day AS timestamptz) - interval '30 days'
          AND reviewed_at < CAST(:day AS timestamptz) + interval '1 day'
          AND (CAST(:cell AS text) IS NULL OR h3_id=:cell AND category=:category)
        GROUP BY h3_id, category, day
    )
    SELECT h3_id, category, max(value) FILTER (WHERE day = :day) AS latest,
           array_agg(value ORDER BY day) FILTER (WHERE day < :day) AS baseline
    FROM daily GROUP BY h3_id, category
    HAVING count(*) FILTER (WHERE day < :day) >= 12 AND max(value) FILTER (WHERE day = :day) IS NOT NULL
    ORDER BY latest DESC, h3_id, category LIMIT 50
""")


def screen_report_scopes(engine, connection, day, cell=None, category=None):
    published = 0
    connection.execute(text("SET LOCAL statement_timeout = '3500ms'"))
    records = connection.execute(REPORT_ACTIVITY, {"day": day, "cell": cell, "category": category}).all()
    for record in records:
        score = anomaly_score(record.latest, record.baseline)
        if score is None or score < 3:
            continue
        scope = {"cell": record.h3_id, "category": record.category, "day": day}
        prior = connection.execute(text("""
            SELECT EXISTS(SELECT 1 FROM early_warnings WHERE cell_id=:cell AND incident_category=:category
                AND occurred_at >= CAST(:day AS timestamptz) - interval '2 days')
        """), scope).scalar_one()
        if prior:
            continue
        investigation = uuid4()
        copilot = build_copilot_workflow(engine)
        verified = copilot.invoke({"investigation_id": investigation, "account": None,
                                  "request": CopilotQuery(message="Summarize this cell and its neighbours; find nearby facilities",
                                                          context=CopilotContext(selected_cell_id=record.h3_id))},
                                 config={"recursion_limit": 7})["response"]
        if not any(action.type == "select_cell" and action.cell_ids == [record.h3_id] for action in verified.map_actions):
            if cell is not None:
                raise RuntimeError("Copilot could not verify the report scope")
            continue
        priority = connection.execute(text(f"""
            WITH local_scores AS ({PRIORITY_SCORES})
            SELECT count(score) AS scored_groups, max(score) AS peak_priority
            FROM local_scores WHERE category=:category
        """), {"city_id": "IN-CH", "cell_id": record.h3_id, "category": record.category}).one()
        evidence = {"value": record.latest, "comparable_days": len(record.baseline), "score": round(score, 2),
                    "baseline_mean": round(mean(record.baseline), 2), "baseline_stdev": round(stdev(record.baseline), 2),
                    "screened_at": datetime.now(UTC).isoformat(),
                    "rule": "daily-distinct-verified-groups-upper-zscore-v1",
                    "inspection_context": dict(priority._mapping),
                    "facility_context": [item.model_dump(mode="json") for section in verified.sections
                                         if section.title == "Nearby mapped facilities"
                                         for item in section.city_evidence],
                    "recommended_review": "Check reporting coverage and review verified field evidence in the affected cell.",
                    "limitation": "Verification activity can change with reporting and review coverage."}
        inserted = connection.execute(text("""
            INSERT INTO early_warnings
                (id, investigation_id, city_id, cell_id, incident_category, category, occurred_at, expires_at, status, evidence)
            VALUES (:id, :investigation, 'IN-CH', :cell, :category, 'verified_report_anomaly',
                    :day, :expires, 'active', CAST(:evidence AS jsonb))
            ON CONFLICT DO NOTHING
        """), {**scope, "id": uuid4(), "investigation": investigation, "evidence": json.dumps(evidence),
                  "expires": datetime.now(UTC) + timedelta(days=1)})
        published += inserted.rowcount
    return {"comparable_scopes": len(records), "published": published}


def monitor_report_activity(engine):
    day = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=1)
    with engine.begin() as connection:
        return screen_report_scopes(engine, connection, day)


def process_report_events(engine):
    """Claim verified reviews in bounded batches. Only fresh scopes can publish warnings."""
    today = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    counts = {"processed": 0, "failed": 0, "stale": 0, "published": 0}
    with engine.begin() as connection:
        events = connection.execute(text("""
            SELECT review.id, report.h3_id, report.category, date_trunc('day', review.reviewed_at, 'UTC') AS day
            FROM report_reviews review JOIN citizen_reports report ON report.id=review.report_id
            WHERE review.decision='verified' AND review.monitor_processed_at IS NULL
                AND report.city_id='IN-CH' AND review.reviewed_at <= now()
            ORDER BY review.monitor_attempted_at NULLS FIRST, review.id
            LIMIT 100 FOR UPDATE OF review SKIP LOCKED
        """)).all()
        scopes = defaultdict(list)
        for event in events:
            scopes[event.day, event.h3_id, event.category].append(event.id)
        for (day, cell, category), ids in scopes.items():
            params = {"day": day, "cell": cell, "category": category, "ids": ids}
            connection.execute(text("""
                UPDATE report_reviews SET monitor_attempted_at=now() WHERE id=ANY(:ids)
            """), params)
            stale = day < today - timedelta(days=1)
            try:
                with connection.begin_nested():
                    result = {"published": 0}
                    if cell and not stale:
                        result = screen_report_scopes(engine, connection, day, cell, category)
                    connection.execute(text("""
                        UPDATE report_reviews SET monitor_processed_at=now(), monitor_warning_id=(
                            SELECT id FROM early_warnings WHERE category='verified_report_anomaly'
                                AND cell_id=:cell AND incident_category=:category AND occurred_at=:day
                        ) WHERE id=ANY(:ids)
                    """), params)
            except Exception as error:
                LOG.error("Report event screening will retry (%s)", type(error).__name__)
                counts["failed"] += len(ids)
                continue
            counts["processed"] += len(ids)
            counts["stale"] += len(ids) if stale else 0
            counts["published"] += result["published"]
    return counts


def station_day_comparison(samples, observed):
    """Compare only a complete day of 96 consecutive verified 15-minute readings."""
    interval = timedelta(minutes=15)
    expected = [observed - offset * interval for offset in reversed(range(96))]
    if [row.observed_at for row in samples] != expected:
        return None
    value = mean(row.value for row in samples)
    return {"value": round(value, 2), "reference": 60, "hours": 24, "observations": 96,
            "above_reference": value > 60, "source_url": CPCB_PM25_REFERENCE}


def monitor_once(engine, read_pm25, read_weather, read_forecast=None):
    weather_snapshot = None
    forecast_snapshot = None
    try:
        weather_snapshot = read_weather("IN-CH")
    except (HTTPException, OSError, ValueError):
        LOG.info("Weather refresh unavailable")
    if read_forecast is not None:
        try:
            forecast_snapshot = read_forecast("IN-CH")
        except (HTTPException, OSError, ValueError):
            LOG.info("External PM2.5 forecast refresh unavailable")
    try:
        data = read_pm25("IN-CH")
    except HTTPException:
        LOG.info("PM2.5 refresh unavailable")
        data = {"stations": []}
    counts = {"stations": len(data["stations"]), "recent": 0, "stored": 0, "comparable": 0, "published": 0,
              "failed": 0, "stale": 0, "unavailable": 0}
    with engine.begin() as connection:
        for station in data["stations"]:
            if station["status"] != "recent":
                counts["stale" if station["status"] == "stale" else "unavailable"] += 1
                continue
            counts["recent"] += 1
            params = {"station": station["location_id"], "sensor": station["sensor_id"],
                      "observed": station["valid_at"], "retrieved": station["retrieved_at"],
                      "value": station["concentration_ug_m3"], "period": station.get("averaging_period_minutes")}
            stored = connection.execute(text("""
                INSERT INTO monitoring_pm25 (station_id, sensor_id, observed_at, retrieved_at, value, averaging_period_minutes)
                VALUES (:station, :sensor, :observed, :retrieved, :value, :period)
                ON CONFLICT DO NOTHING RETURNING station_id
            """), params).scalar_one_or_none()
            if stored is not None:
                counts["stored"] += 1
            else:
                prior = connection.execute(text("""
                    SELECT value,averaging_period_minutes FROM monitoring_pm25
                    WHERE station_id=:station AND sensor_id=:sensor AND observed_at=:observed
                """), params).one()
                prior_period = prior.averaging_period_minutes
                if prior.value != params["value"] or (
                    prior_period is not None and params["period"] not in (None, prior_period)
                ):
                    LOG.warning("Station observation changed after ingestion, station=%s", params["station"])
                    counts["failed"] += 1
                    continue
                if params["period"] is None:
                    params["period"] = prior_period
                elif prior_period is None:
                    connection.execute(text("""
                        UPDATE monitoring_pm25 SET averaging_period_minutes=:period
                        WHERE station_id=:station AND sensor_id=:sensor AND observed_at=:observed
                    """), params)
            baseline = connection.execute(BASELINE, params).all()
            values = [float(row.value) for row in baseline]
            score = anomaly_score(params["value"], values)
            if score is None:
                continue
            counts["comparable"] += 1
            if score < 1:
                connection.execute(text("""
                    UPDATE early_warnings SET status = 'recovered'
                    WHERE station_id = :station AND status = 'active' AND occurred_at < :observed
                        AND evidence->>'averaging_period_minutes' IS NOT DISTINCT FROM CAST(:period AS text)
                """), params)
            if score < 3:
                continue
            cooldown = connection.execute(text("""
                SELECT EXISTS (SELECT 1 FROM early_warnings
                    WHERE station_id = :station AND occurred_at > CAST(:observed AS timestamptz) - interval '6 hours')
            """), params).scalar_one()
            if cooldown:
                continue
            investigation_id = uuid4()
            weather = (lambda _: weather_snapshot) if weather_snapshot is not None else None
            forecast = (lambda _: forecast_snapshot) if forecast_snapshot is not None else None
            workflow = build_copilot_workflow(engine, pm25=lambda _: data, weather=weather, forecast=forecast)
            question = "What is the latest PM2.5 measurement in Chandigarh?"
            if weather:
                question = "What is the current weather and latest PM2.5 measurement in Chandigarh?"
            if forecast:
                question = question.rstrip("?") + "; forecast PM2.5 in Chandigarh for the next 6 hours"
            try:
                answer = workflow.invoke({
                    "investigation_id": investigation_id, "account": None,
                    "request": CopilotQuery(message=question),
                }, config={"recursion_limit": 7})["response"]
            except Exception as error:
                LOG.warning("Station investigation will retry, station=%s (%s)", params["station"], type(error).__name__)
                counts["failed"] += 1
                continue
            if answer.status != "answered" or not any(
                item.kind == "measured" and item.freshness == "recent"
                and item.valid_at == station["valid_at"] and item.source_url == station["source_url"]
                for section in answer.sections for item in section.city_evidence
            ):
                counts["failed"] += 1
                continue
            evidence = {"station": station["name"], "source": data["source"], "source_url": station["source_url"],
                        "unit": data["unit"], "value": params["value"], "comparable_days": len(values),
                        "score": round(score, 2), "rule": "same-UTC-hour-upper-zscore-v2",
                        "averaging_period_minutes": params["period"],
                        "archive_baseline_days": sum(row.source == "archive" for row in baseline),
                        "baseline_mean": round(mean(values), 2), "baseline_stdev": round(stdev(values), 2),
                        "weather": [item.model_dump(mode="json") for section in answer.sections
                                    for item in section.city_evidence if item.kind == "estimated"],
                        "forecast_context": [item.model_dump(mode="json") for section in answer.sections
                                             for item in section.city_evidence if item.kind == "predicted"],
                        "recommended_review": "Check recent station readings and source quality before interpreting this signal.",
                        "limitation": "A statistical screening signal. Cause and health implications are unverified."}
            if params["period"] == 15:
                period_samples = connection.execute(text("""
                    SELECT observed_at,value FROM monitoring_pm25
                    WHERE station_id=:station AND sensor_id=:sensor AND averaging_period_minutes=15
                        AND observed_at > CAST(:observed AS timestamptz) - interval '24 hours'
                        AND observed_at <= :observed
                    ORDER BY observed_at
                """), params).all()
                evidence["daily_reference"] = station_day_comparison(period_samples, params["observed"])
            inserted = connection.execute(text("""
                INSERT INTO early_warnings
                    (id, investigation_id, city_id, station_id, category, occurred_at, expires_at, status, evidence)
                VALUES (:id, :investigation, 'IN-CH', :station, 'station_pm25_anomaly', :observed,
                        :expires, 'active', CAST(:evidence AS jsonb))
                ON CONFLICT DO NOTHING
            """), {**params, "id": uuid4(), "investigation": investigation_id, "evidence": json.dumps(evidence),
                      "expires": datetime.now(UTC) + timedelta(hours=6)})
            counts["published"] += inserted.rowcount
    LOG.info("Station screening %s", counts)
    return counts


def expire_warnings(engine):
    with engine.begin() as connection:
        result = connection.execute(text("""
            UPDATE early_warnings SET status='expired' WHERE status='active' AND expires_at <= now()
        """))
        return {"expired": result.rowcount}


def run_monitoring_checks(engine, read_pm25, read_weather, read_forecast=None):
    from backend.city_profile_sources import refresh_sources

    checks = (
        ("alert_expiry", lambda: expire_warnings(engine)),
        ("station_pm25", lambda: monitor_once(engine, read_pm25, read_weather, read_forecast)),
        ("report_events", lambda: process_report_events(engine)),
        ("verified_reports", lambda: monitor_report_activity(engine)),
        ("city_source_refresh", lambda: refresh_sources(engine)),
    )
    failures = []
    for name, check in checks:
        try:
            counts = check()
            status = "failed" if counts.get("failed") else "ok"
            if status == "failed":
                failures.append(name)
        except Exception as error:
            LOG.error("Monitoring check %s failed (%s)", name, type(error).__name__)
            failures.append(name)
            status, counts = "failed", {}
        try:
            with engine.begin() as connection:
                connection.execute(text("""
                    INSERT INTO monitoring_checks (name, status, counts) VALUES (:name, :status, CAST(:counts AS jsonb))
                    ON CONFLICT (name) DO UPDATE SET checked_at=excluded.checked_at,
                        status=excluded.status, counts=excluded.counts
                """), {"name": name, "status": status, "counts": json.dumps(counts)})
        except Exception as error:
            LOG.error("Could not record monitor check %s (%s)", name, type(error).__name__)
            failures.append(name)
    return failures


def main():
    from backend.account_mail import deliver_account_mail
    from backend.account_security import validate_configuration
    from backend.config import load_runtime_environment
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--check-config", action="store_true", help="Check settings without starting jobs.")
    args = parser.parse_args()
    if args.check_config:
        from scripts.check_config import main as check_config
        return check_config([])
    load_runtime_environment()
    validate_configuration()
    if not os.getenv("DATABASE_URL"):
        parser.exit(1, "Set DATABASE_URL or POSTGRES_PASSWORD before starting monitoring.\n")
    logging.basicConfig(level=logging.INFO)
    engine = create_engine(os.environ["DATABASE_URL"], hide_parameters=True, connect_args={"timeout": 3})
    forecast_on = os.getenv("ENABLE_LOCAL_PM25_SAMPLE") == "1"
    read_pm25 = create_pm25_reader(os.getenv("OPENAQ_API_KEY", "") if forecast_on else "", verify_period=True)
    read_weather = create_weather_reader()
    with engine.connect() as lock:
        if not lock.execute(text("SELECT pg_try_advisory_lock(:lock_id)"), {"lock_id": LOCK_ID}).scalar_one():
            parser.exit(1, "The Chandigarh monitoring worker is already running.\n")
        def run():
            return run_monitoring_checks(engine, read_pm25, read_weather, forecast_pollution if forecast_on else None)
        def account_mail():
            counts = deliver_account_mail(engine)
            if any(counts.values()):
                LOG.info("account_mail sent=%s retry=%s failed=%s", counts["sent"], counts["retry"], counts["failed"])
        try:
            if args.once:
                if os.getenv("ACCOUNT_CRYPTO_KEY"):
                    account_mail()
                if run():
                    parser.exit(1, "One or more monitoring checks failed.\n")
            else:
                scheduler = BlockingScheduler(timezone=UTC)
                scheduler.add_job(run, "interval", minutes=15, coalesce=True, max_instances=1,
                                  next_run_time=datetime.now(UTC), id="chandigarh-monitoring")
                if os.getenv("ACCOUNT_CRYPTO_KEY"):
                    scheduler.add_job(account_mail, "interval", seconds=30, coalesce=True,
                                      max_instances=1, next_run_time=datetime.now(UTC), id="account-mail")
                scheduler.start()
        finally:
            lock.execute(text("SELECT pg_advisory_unlock(:lock_id)"), {"lock_id": LOCK_ID})


if __name__ == "__main__":
    raise SystemExit(main())
