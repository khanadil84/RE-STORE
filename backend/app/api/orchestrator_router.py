"""Recovery orchestration API: lifecycle, events, decision and priorities."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from backend.app.core import database
from backend.app.services import recovery_orchestrator as orchestrator

router = APIRouter(prefix="/api", tags=["orchestrator"])


class LifecycleTransition(BaseModel):
    target_stage: str = Field(min_length=1, max_length=64)
    reason: str | None = Field(default=None, max_length=500)


def _load_mission_or_404(connection, mission_id: str):
    row = connection.execute(
        "SELECT * FROM missions WHERE id = ?", (mission_id,)
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Mission not found")
    return row


@router.get("/missions/{mission_id}/orchestrator")
def get_orchestrator_overview(mission_id: str):
    with database.get_connection() as connection:
        _load_mission_or_404(connection, mission_id)
        orchestrator.reconcile_lifecycle(connection, mission_id, source="orchestrator")
        connection.commit()
        overview = orchestrator.mission_overview(connection, mission_id)
    return overview


@router.get("/missions/{mission_id}/lifecycle")
def get_lifecycle(mission_id: str):
    with database.get_connection() as connection:
        mission = _load_mission_or_404(connection, mission_id)
        stage = mission["lifecycle_stage"] or orchestrator.LIFECYCLE_STAGES[0]
        events = [
            event
            for event in orchestrator.list_events(connection, mission_id, limit=500)
            if event["event_type"] == "lifecycle_advanced"
        ]

    return {
        "success": True,
        "mission_id": mission_id,
        "current_stage": stage,
        "label": orchestrator.STAGE_LABELS.get(stage, stage),
        "stages": [
            {
                "id": stage_id,
                "label": orchestrator.STAGE_LABELS[stage_id],
                "index": orchestrator.STAGE_INDEX[stage_id],
                "status": (
                    "completed"
                    if orchestrator.STAGE_INDEX[stage_id]
                    < orchestrator.STAGE_INDEX[stage]
                    else "current"
                    if stage_id == stage
                    else "upcoming"
                ),
            }
            for stage_id in orchestrator.LIFECYCLE_STAGES
        ],
        "allowed_next": orchestrator.forward_targets(stage),
        "history": events,
    }


@router.post("/missions/{mission_id}/lifecycle")
def transition_lifecycle(mission_id: str, payload: LifecycleTransition):
    target = payload.target_stage.strip().upper()
    with database.get_connection() as connection:
        _load_mission_or_404(connection, mission_id)
        try:
            result = orchestrator.transition_lifecycle(
                connection,
                mission_id,
                target,
                source="api",
                reason=payload.reason,
            )
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc))
        connection.commit()

    return {"success": True, "mission_id": mission_id, **result}


@router.get("/missions/{mission_id}/events")
def get_mission_events(
    mission_id: str,
    limit: int = Query(default=200, ge=1, le=500),
):
    with database.get_connection() as connection:
        _load_mission_or_404(connection, mission_id)
        events = orchestrator.list_events(connection, mission_id, limit=limit)

    return {
        "success": True,
        "mission_id": mission_id,
        "count": len(events),
        "events": events,
        "notice": "Audit history is append-only and redacted.",
    }


@router.get("/missions/{mission_id}/next-action")
def get_next_action(mission_id: str):
    with database.get_connection() as connection:
        _load_mission_or_404(connection, mission_id)
        decision = orchestrator.decide_next_action(connection, mission_id)
    return {"success": True, **decision}


@router.get("/missions/{mission_id}/task-priorities")
def get_task_priorities(mission_id: str):
    with database.get_connection() as connection:
        _load_mission_or_404(connection, mission_id)
        ctx = orchestrator.load_mission_context(connection, mission_id)
        emergency, _safety = orchestrator.detect_emergency(ctx["facts"])
        ranked = orchestrator.prioritize_tasks(
            ctx["tasks"], emergency_mode=emergency
        )

    return {
        "success": True,
        "mission_id": mission_id,
        "emergency_mode": emergency,
        "count": len(ranked),
        "tasks": [
            {
                "id": item["task"]["id"],
                "title": item["task"]["title"],
                "status": item["task"]["status"],
                "category": item["category"],
                "score": item["score"],
                "emergency": item["emergency"],
                "blocked": item["blocked"],
                "approval_required": item["task"]["approval_required"],
                "depends_on": item["task"].get("depends_on") or [],
            }
            for item in ranked
        ],
    }
