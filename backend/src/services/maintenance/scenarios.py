"""Scenarios application logic."""

import json
from uuid import UUID, uuid4
from fastapi import HTTPException
from sqlalchemy import Engine, text

from backend.src.schemas.maintenance import ScenarioInput

from backend.src.repositories.maintenance import (
    insert_scenario,
    scenario_cell,
    scenario_eligible_incidents,
    scenario_priority_queue,
)

def scenario_result(connection, payload: ScenarioInput) -> dict:
    if payload.cell_id and scenario_cell(connection, {"cell": payload.cell_id}).scalar_one_or_none() is None:
        raise HTTPException(404, "The selected pilot cell is unavailable.")
    rows = scenario_eligible_incidents(connection, {"cell_id": payload.cell_id, "incident_id": None}).all()
    if len(rows) > 10_000:
        raise HTTPException(422, "Narrow the scenario to a pilot cell.")
    baseline = {row.id: row for row in rows}
    selected = payload.incident_ids
    if payload.top_k is not None:
        ranked = scenario_priority_queue(connection, {"city_id": "IN-CH", "limit": 10_000, "offset": 0}).all()
        selected = [item.incident_id for item in ranked if item.incident_id in baseline and item.score is not None][:payload.top_k]
        if len(selected) < payload.top_k:
            raise HTTPException(422, "There are too few eligible incidents with a reviewed score.")
    if any(incident not in baseline for incident in selected):
        raise HTTPException(422, "Each selection must be a verified unresolved canonical incident in scope.")
    total, repaired = len(baseline), len(selected)
    return {
        "kind": "hypothetical", "baseline_incident_ids": [str(item) for item in baseline],
        "selected_incident_ids": [str(item) for item in selected], "baseline_count": total,
        "selected_count": repaired, "remaining_count": total - repaired,
        "reduction_percent": round(100 * repaired / total, 2) if total else None,
        "affected_cells": sorted({cell for item in selected for cell in baseline[item].cells or []}),
        "assumption": "Each selected incident is repaired successfully.",
        "coverage": "Verified unresolved canonical incidents with linked submissions in UrbanMind.",
    }


def save_scenario(engine: Engine, payload: ScenarioInput, actor: UUID) -> dict:
    scenario_id = uuid4()
    with engine.begin() as connection:
        connection.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ"))
        connection.execute(text("SET LOCAL statement_timeout = '2500ms'"))
        result = scenario_result(connection, payload)
        timestamp = insert_scenario(connection, {"id": scenario_id, "actor": actor, "snapshot": json.dumps(result)}).scalar_one()
    return {"scenario_id": scenario_id, "snapshot_at": timestamp, **result}
