"""Tasks application logic."""

from uuid import UUID
from fastapi import HTTPException


from backend.src.repositories.maintenance import (
    insert_transition_event,
    lock_task,
    scenario_eligible_incidents,
    scenario_priority_queue,
    update_task_status,
)

ALLOWED = {"assigned": {"in_progress"}, "in_progress": {"resolution_pending"},
           "resolution_pending": {"closed", "in_progress"}, "closed": {"reopened"}, "reopened": {"in_progress"}}


def transition_task(connection, task_id, payload, actor):
    task = lock_task(connection, {"id": task_id}).one_or_none()
    if task is None:
        raise HTTPException(404, "Task not found.")
    if task.version != payload.expected_version or payload.status not in ALLOWED[task.status]:
        raise HTTPException(409, "Invalid transition or outdated task version.")
    if payload.status in ("resolution_pending", "closed", "reopened") and not payload.evidence:
        raise HTTPException(422, "Provide reviewed evidence or field notes.")
    version = task.version + 1
    params = {"id": task_id, "version": version, "actor": actor, "previous": task.status,
              "status": payload.status, "reason": payload.reason, "evidence": payload.evidence}
    update_task_status(connection, params)
    insert_transition_event(connection, params)
    return version


def build_draft(connection, incident_id: UUID) -> dict:
    incident = scenario_eligible_incidents(connection, {"cell_id": None, "incident_id": incident_id}).one_or_none()
    if incident is None:
        raise HTTPException(404, "Eligible incident not found.")
    ranked = scenario_priority_queue(connection, {"city_id": "IN-CH", "limit": 10_000, "offset": 0}).all()
    priority = next((item.score for item in ranked if item.incident_id == incident_id), None)
    return {
        "kind": "draft", "incident_id": incident_id, "category": incident.category, "cells": incident.cells or [],
        "priority": priority, "suggested_action": "Review the original verified evidence and inspect the reported condition.",
        "limitation": "Internal draft requires official approval before task creation.",
    }
