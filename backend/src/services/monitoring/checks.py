"""Dedicated APScheduler worker for validated weather, PM2.5 and warning checks."""

import json
import logging
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from statistics import mean, stdev
from uuid import uuid4
from fastapi import HTTPException
from sqlalchemy import text
from backend.src.schemas.copilot import CopilotContext, CopilotQuery
from backend.src.agents.workflow import build_copilot_workflow
from backend.src.services.monitoring.warnings import anomaly_score


from backend.src.repositories.monitoring import (
    expire_active_warnings,
    insert_report_warning,
    insert_station_observation,
    insert_station_warning,
    mark_events_attempted,
    mark_events_processed,
    pending_report_events,
    recent_report_warning,
    recent_station_warning,
    recover_station_warnings,
    report_activity,
    report_activity_priority,
    station_baseline,
    station_day_observations,
    stored_observation,
    update_averaging_period,
    upsert_monitoring_check,
)

LOG = logging.getLogger(__name__)


CPCB_PM25_REFERENCE = "https://cpcb.nic.in/openpdffile.php?id=UHVibGljYXRpb25GaWxlLzk5OV8xNzM1NjIyNTA0X21lZGlhcGhvdG8xNjkzMC5wZGY%3D#page=7"


def screen_report_scopes(engine, connection, day, cell=None, category=None):
    published = 0
    connection.execute(text("SET LOCAL statement_timeout = '3500ms'"))
    records = report_activity(connection, {"day": day, "cell": cell, "category": category}).all()
    for record in records:
        score = anomaly_score(record.latest, record.baseline)
        if score is None or score < 3:
            continue
        scope = {"cell": record.h3_id, "category": record.category, "day": day}
        prior = recent_report_warning(connection, scope).scalar_one()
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
        priority = report_activity_priority(connection, {"city_id": "IN-CH", "cell_id": record.h3_id, "category": record.category}).one()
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
        inserted = insert_report_warning(connection, {**scope, "id": uuid4(), "investigation": investigation, "evidence": json.dumps(evidence),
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
        events = pending_report_events(connection).all()
        scopes = defaultdict(list)
        for event in events:
            scopes[event.day, event.h3_id, event.category].append(event.id)
        for (day, cell, category), ids in scopes.items():
            params = {"day": day, "cell": cell, "category": category, "ids": ids}
            mark_events_attempted(connection, params)
            stale = day < today - timedelta(days=1)
            try:
                with connection.begin_nested():
                    result = {"published": 0}
                    if cell and not stale:
                        result = screen_report_scopes(engine, connection, day, cell, category)
                    mark_events_processed(connection, params)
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
            stored = insert_station_observation(connection, params).scalar_one_or_none()
            if stored is not None:
                counts["stored"] += 1
            else:
                prior = stored_observation(connection, params).one()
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
                    update_averaging_period(connection, params)
            baseline = station_baseline(connection, params).all()
            values = [float(row.value) for row in baseline]
            score = anomaly_score(params["value"], values)
            if score is None:
                continue
            counts["comparable"] += 1
            if score < 1:
                recover_station_warnings(connection, params)
            if score < 3:
                continue
            cooldown = recent_station_warning(connection, params).scalar_one()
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
                period_samples = station_day_observations(connection, params).all()
                evidence["daily_reference"] = station_day_comparison(period_samples, params["observed"])
            inserted = insert_station_warning(connection, {**params, "id": uuid4(), "investigation": investigation_id, "evidence": json.dumps(evidence),
                      "expires": datetime.now(UTC) + timedelta(hours=6)})
            counts["published"] += inserted.rowcount
    LOG.info("Station screening %s", counts)
    return counts


def expire_warnings(engine):
    with engine.begin() as connection:
        result = expire_active_warnings(connection)
        return {"expired": result.rowcount}


def run_monitoring_checks(engine, read_pm25, read_weather, read_forecast=None):
    from backend.src.services.ingestion.source_refresh import refresh_sources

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
                upsert_monitoring_check(connection, {"name": name, "status": status, "counts": json.dumps(counts)})
        except Exception as error:
            LOG.error("Could not record monitor check %s (%s)", name, type(error).__name__)
            failures.append(name)
    return failures
