"""Central recovery orchestrator for RE:STORE.

One service connects the voice operator, conversation intelligence,
household twin, evidence vault, document intelligence, recovery planner,
task engine, approval center and command center through a single mission
context, a 10-stage recovery lifecycle, one rule-based decision engine,
a task priority engine and an append-only mission event history.

Safety rules enforced here:
- Lifecycle never jumps to RECOVERY_COMPLETED just because tasks are
  completed: verified outcomes are also required.
- The decision engine only reports facts, evidence and tasks that exist
  in the database. It never fabricates facts, evidence or outcomes.
- Event payloads are redacted before storage; the event table is
  append-only at the database level.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from uuid import uuid4

from backend.app.services import conversation_memory as memory

# --- Recovery lifecycle (Phase 2) ------------------------------------------

LIFECYCLE_STAGES = [
    "DISASTER_REPORTED",
    "HOUSEHOLD_ASSESSMENT",
    "EVIDENCE_COLLECTION",
    "DOCUMENT_IDENTIFICATION",
    "RECOVERY_PLANNING",
    "TASK_PREPARATION",
    "AWAITING_APPROVAL",
    "AUTHORIZED_ACTION",
    "OUTCOME_VERIFICATION",
    "RECOVERY_COMPLETED",
]

STAGE_INDEX = {stage: index for index, stage in enumerate(LIFECYCLE_STAGES)}

# Valid forward transitions, one step at a time (used by auto-reconcile).
VALID_TRANSITIONS: dict[str, str] = {
    LIFECYCLE_STAGES[i]: LIFECYCLE_STAGES[i + 1]
    for i in range(len(LIFECYCLE_STAGES) - 1)
}

STAGE_LABELS = {
    "DISASTER_REPORTED": "Disaster reported",
    "HOUSEHOLD_ASSESSMENT": "Household assessment",
    "EVIDENCE_COLLECTION": "Evidence collection",
    "DOCUMENT_IDENTIFICATION": "Document identification",
    "RECOVERY_PLANNING": "Recovery planning",
    "TASK_PREPARATION": "Task preparation",
    "AWAITING_APPROVAL": "Awaiting approval",
    "AUTHORIZED_ACTION": "Authorized action",
    "OUTCOME_VERIFICATION": "Outcome verification",
    "RECOVERY_COMPLETED": "Recovery completed",
}

EVENT_TYPES = {
    "mission_created",
    "household_information_updated",
    "evidence_uploaded",
    "document_processing_completed",
    "recovery_plan_generated",
    "task_created",
    "task_updated",
    "approval_requested",
    "approval_granted",
    "approval_rejected",
    "authorized_action_performed",
    "outcome_verified",
    "lifecycle_advanced",
    "claim_reviewed",
}

# --- Task priority engine (Phase 5) ----------------------------------------

CATEGORY_RULES: list[tuple[str, tuple[str, ...], int]] = [
    (
        "safety",
        (
            "shelter", "safe", "safety", "danger", "emergency", "evacuat",
            "injury", "water", "electric", "जोखि", "सुरक्षा", "खतरा",
            "आपात", "बचाव",
        ),
        100,
    ),
    (
        "identity_documentation",
        (
            "aadhaar", "aadhar", "pan card", "ration card", "birth certificate",
            "voter", "identity", "passport", "मतदाता", "आधार", "जन्म",
            "पहचान",
        ),
        80,
    ),
    (
        "housing_recovery",
        (
            "house", "housing", "repair", "rent", "makaan", "shelter home",
            "मकान", "मरम्मत", "घर",
        ),
        70,
    ),
    (
        "financial_recovery",
        (
            "bank", "loan", "compensation", "refund", "reimburse",
            "recovery certificate", "बैंक", "ऋण", "मुआवजा",
        ),
        60,
    ),
    (
        "insurance_documentation",
        ("insurance", "policy", "claim form", "bima", "बीमा", "पॉलिसी"),
        55,
    ),
    (
        "government_assistance",
        (
            "government", "govt", "scheme", "disaster relief", "revenue",
            "taluka", "welfare", "rehabilitation", "सरकार", "राहत",
            "योजना",
        ),
        50,
    ),
]

DEFAULT_CATEGORY = "administrative"
DEFAULT_CATEGORY_SCORE = 40

EMERGENCY_SAFETY_KEYWORDS = (
    "unsafe", "danger", "not safe", "at risk", "emergency",
    "खतरा", "जोखि", "असुरक्षित", "आपात",
)

NOTICE = (
    "Recommendations are AI-generated suggestions from recorded mission "
    "data. Nothing here is submitted, approved or verified. Human approval "
    "is required before any sensitive action."
)


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


# --- Mission event history (Phase 4) ---------------------------------------


def _redact_payload(payload: dict | None) -> str:
    """Serialize an event payload with sensitive values redacted."""
    text = json.dumps(payload or {}, ensure_ascii=False, sort_keys=True)
    from backend.app.services.voice_service import redact_text

    redacted, _flags = redact_text(text)
    return redacted


def record_event(
    connection,
    mission_id: str,
    event_type: str,
    source: str,
    payload: dict | None = None,
    dedupe_key: str | None = None,
) -> dict:
    """Append one mission event. Idempotent when dedupe_key is given."""
    if event_type not in EVENT_TYPES:
        raise ValueError(f"Unknown event type: {event_type}")

    if dedupe_key:
        existing = connection.execute(
            """
            SELECT * FROM mission_events
            WHERE mission_id = ? AND event_type = ? AND dedupe_key = ?
            """,
            (mission_id, event_type, dedupe_key),
        ).fetchone()
        if existing is not None:
            return {"created": False, "event": dict(existing)}

    event_id = str(uuid4())
    created_at = utc_now_iso()
    payload_json = _redact_payload(payload)

    try:
        connection.execute(
            """
            INSERT INTO mission_events
            (id, mission_id, event_type, source, payload_json, dedupe_key, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                event_id,
                mission_id,
                event_type,
                source,
                payload_json,
                dedupe_key,
                created_at,
            ),
        )
    except Exception:
        # Unique index race: another writer already recorded this dedupe key.
        if dedupe_key:
            existing = connection.execute(
                """
                SELECT * FROM mission_events
                WHERE mission_id = ? AND event_type = ? AND dedupe_key = ?
                """,
                (mission_id, event_type, dedupe_key),
            ).fetchone()
            if existing is not None:
                return {"created": False, "event": dict(existing)}
        raise

    row = connection.execute(
        "SELECT * FROM mission_events WHERE id = ?", (event_id,)
    ).fetchone()
    return {"created": True, "event": dict(row)}


def list_events(connection, mission_id: str, limit: int = 200) -> list[dict]:
    rows = connection.execute(
        """
        SELECT * FROM mission_events
        WHERE mission_id = ?
        ORDER BY created_at ASC, rowid ASC
        LIMIT ?
        """,
        (mission_id, limit),
    ).fetchall()
    events = []
    for row in rows:
        item = dict(row)
        try:
            item["payload"] = json.loads(item.pop("payload_json") or "{}")
        except (TypeError, ValueError):
            item["payload"] = {}
        events.append(item)
    return events


# --- Lifecycle (Phase 2) ----------------------------------------------------


def current_stage(connection, mission_id: str) -> str:
    row = connection.execute(
        "SELECT lifecycle_stage FROM missions WHERE id = ?", (mission_id,)
    ).fetchone()
    if row is None:
        raise KeyError(f"Mission not found: {mission_id}")
    return row["lifecycle_stage"] or LIFECYCLE_STAGES[0]


def forward_targets(stage: str) -> list[str]:
    """Stages reachable from `stage` by a valid forward transition."""
    index = STAGE_INDEX.get(stage, 0)
    return LIFECYCLE_STAGES[index + 1 :]


def transition_lifecycle(
    connection,
    mission_id: str,
    target_stage: str,
    source: str,
    reason: str | None = None,
) -> dict:
    """Move a mission to a later lifecycle stage with an audit event."""
    if target_stage not in STAGE_INDEX:
        raise ValueError(f"Unknown lifecycle stage: {target_stage}")

    stage = current_stage(connection, mission_id)
    if stage == target_stage:
        return {
            "changed": False,
            "from_stage": stage,
            "to_stage": stage,
            "message": "Mission is already in this stage.",
        }

    current_index = STAGE_INDEX[stage]
    target_index = STAGE_INDEX[target_stage]

    if target_index < current_index:
        raise ValueError(
            f"Invalid transition {stage} -> {target_stage}: "
            "the lifecycle only moves forward."
        )

    if target_stage == "RECOVERY_COMPLETED":
        gate = completion_gate(connection, mission_id)
        if not gate["allowed"]:
            raise ValueError(
                "Recovery cannot be marked completed yet: "
                + "; ".join(gate["unmet"])
            )

    connection.execute(
        "UPDATE missions SET lifecycle_stage = ? WHERE id = ?",
        (target_stage, mission_id),
    )
    record_event(
        connection,
        mission_id,
        "lifecycle_advanced",
        source,
        {
            "from_stage": stage,
            "to_stage": target_stage,
            "reason": reason or "advanced by orchestrator",
        },
    )
    return {
        "changed": True,
        "from_stage": stage,
        "to_stage": target_stage,
        "message": f"Lifecycle advanced to {target_stage}.",
    }


def _stage_preconditions(connection, mission_id: str) -> dict:
    facts = connection.execute(
        "SELECT fact_key, fact_value FROM conversation_memory WHERE mission_id = ?",
        (mission_id,),
    ).fetchall()
    fact_keys = {row["fact_key"] for row in facts}

    evidence_count = connection.execute(
        "SELECT COUNT(*) AS c FROM evidence_files WHERE mission_id = ?",
        (mission_id,),
    ).fetchone()["c"]

    job_count = connection.execute(
        "SELECT COUNT(*) AS c FROM document_processing_jobs WHERE mission_id = ?",
        (mission_id,),
    ).fetchone()["c"]

    plan_count = 0
    for table in ("recovery_plans", "ai_recovery_plans", "autonomous_recovery_plans"):
        plan_count += connection.execute(
            f"SELECT COUNT(*) AS c FROM {table} WHERE mission_id = ?",
            (mission_id,),
        ).fetchone()["c"]

    tasks = connection.execute(
        "SELECT status, approval_required FROM recovery_tasks WHERE mission_id = ?",
        (mission_id,),
    ).fetchall()
    task_count = len(tasks)
    completed_tasks = sum(1 for t in tasks if t["status"] == "completed")
    blocked_tasks = sum(1 for t in tasks if t["status"] == "blocked")
    approval_required_tasks = sum(1 for t in tasks if t["approval_required"])

    approvals = connection.execute(
        "SELECT status FROM approval_requests WHERE mission_id = ?",
        (mission_id,),
    ).fetchall()
    approval_count = len(approvals)
    pending_approvals = sum(1 for a in approvals if a["status"] == "pending")
    approved_approvals = sum(1 for a in approvals if a["status"] == "approved")

    confirmed_claims = connection.execute(
        """
        SELECT COUNT(*) AS c FROM extracted_claims
        WHERE mission_id = ? AND reviewer_decision = 'CONFIRMED'
        """,
        (mission_id,),
    ).fetchone()["c"]

    verified_evidence = connection.execute(
        """
        SELECT COUNT(*) AS c FROM evidence_files
        WHERE mission_id = ? AND verification_status = 'verified'
        """,
        (mission_id,),
    ).fetchone()["c"]

    voice_sessions = connection.execute(
        "SELECT COUNT(*) AS c FROM voice_sessions WHERE mission_id = ?",
        (mission_id,),
    ).fetchone()["c"]

    assessment_keys = {
        "disaster_type",
        "damaged_documents",
        "documents_mentioned",
        "household_location",
        "household_safety",
    }

    return {
        "fact_keys": fact_keys,
        "facts_count": len(facts),
        "evidence_count": evidence_count,
        "job_count": job_count,
        "plan_count": plan_count,
        "task_count": task_count,
        "completed_tasks": completed_tasks,
        "blocked_tasks": blocked_tasks,
        "approval_required_tasks": approval_required_tasks,
        "approval_count": approval_count,
        "pending_approvals": pending_approvals,
        "approved_approvals": approved_approvals,
        "confirmed_claims": confirmed_claims,
        "verified_evidence": verified_evidence,
        "voice_sessions": voice_sessions,
        "has_assessment": bool(fact_keys & assessment_keys),
        "verified_outcomes": confirmed_claims + verified_evidence,
    }


def _can_advance(stage: str, pre: dict) -> bool:
    """Whether the next stage's preconditions are met (never skips checks)."""
    if stage == "DISASTER_REPORTED":
        return pre["facts_count"] > 0 or pre["voice_sessions"] > 0
    if stage == "HOUSEHOLD_ASSESSMENT":
        return pre["has_assessment"] or pre["evidence_count"] > 0
    if stage == "EVIDENCE_COLLECTION":
        return (
            pre["evidence_count"] > 0
            or pre["job_count"] > 0
            or bool(
                pre["fact_keys"]
                & {"damaged_documents", "documents_mentioned"}
            )
        )
    if stage == "DOCUMENT_IDENTIFICATION":
        return pre["plan_count"] > 0
    if stage == "RECOVERY_PLANNING":
        return pre["task_count"] > 0
    if stage == "TASK_PREPARATION":
        return pre["approval_count"] > 0 or pre["approval_required_tasks"] > 0
    if stage == "AWAITING_APPROVAL":
        return pre["approved_approvals"] > 0 and pre["pending_approvals"] == 0
    if stage == "AUTHORIZED_ACTION":
        return pre["completed_tasks"] > 0 or pre["confirmed_claims"] > 0
    if stage == "OUTCOME_VERIFICATION":
        gate = {
            "no_pending": pre["pending_approvals"] == 0,
            "no_blocked": pre["blocked_tasks"] == 0,
            "has_tasks": pre["task_count"] > 0,
            "all_completed": (
                pre["task_count"] > 0
                and pre["completed_tasks"] == pre["task_count"]
            ),
            "has_verified_outcome": pre["verified_outcomes"] > 0,
        }
        return all(gate.values())
    return False


def completion_gate(connection, mission_id: str) -> dict:
    """What still blocks RECOVERY_COMPLETED (tasks alone are not enough)."""
    pre = _stage_preconditions(connection, mission_id)
    unmet = []
    if pre["pending_approvals"] > 0:
        unmet.append(f"{pre['pending_approvals']} approval(s) still pending")
    if pre["blocked_tasks"] > 0:
        unmet.append(f"{pre['blocked_tasks']} task(s) blocked")
    if pre["task_count"] == 0:
        unmet.append("no recovery tasks exist")
    elif pre["completed_tasks"] != pre["task_count"]:
        unmet.append(
            f"{pre['completed_tasks']}/{pre['task_count']} tasks completed"
        )
    if pre["verified_outcomes"] == 0:
        unmet.append("no verified outcomes (confirmed claims or verified evidence)")
    return {"allowed": not unmet, "unmet": unmet, "preconditions": pre}


def reconcile_lifecycle(connection, mission_id: str, source: str = "orchestrator") -> dict:
    """Advance the lifecycle forward while preconditions hold.

    Forward-only and idempotent. RECOVERY_COMPLETED additionally requires
    verified outcomes: completed tasks alone never complete a recovery.
    """
    stage = current_stage(connection, mission_id)
    start = stage
    advanced: list[dict] = []

    while stage in VALID_TRANSITIONS:
        pre = _stage_preconditions(connection, mission_id)
        if not _can_advance(stage, pre):
            break
        nxt = VALID_TRANSITIONS[stage]
        result = transition_lifecycle(
            connection, mission_id, nxt, source, reason="preconditions met"
        )
        if not result["changed"]:
            break
        advanced.append({"from_stage": stage, "to_stage": nxt})
        stage = nxt

    return {
        "stage": stage,
        "changed": stage != start,
        "advanced": advanced,
    }


def note_event(
    connection,
    mission_id: str,
    event_type: str,
    source: str,
    payload: dict | None = None,
    dedupe_key: str | None = None,
    reconcile: bool = True,
) -> dict:
    """Record an event and keep the lifecycle in sync (single entry point)."""
    outcome = record_event(
        connection, mission_id, event_type, source, payload, dedupe_key
    )
    if reconcile:
        reconcile_lifecycle(connection, mission_id, source="orchestrator")
    return outcome


# --- Shared mission context (Phase 1) --------------------------------------


def load_mission_context(connection, mission_id: str) -> dict:
    """The single mission context every component reads from."""
    mission = connection.execute(
        "SELECT * FROM missions WHERE id = ?", (mission_id,)
    ).fetchone()
    if mission is None:
        raise KeyError(f"Mission not found: {mission_id}")

    facts = [
        dict(row)
        for row in connection.execute(
            """
            SELECT fact_key, fact_value, provenance, source, updated_at
            FROM conversation_memory
            WHERE mission_id = ?
            ORDER BY updated_at DESC
            """,
            (mission_id,),
        ).fetchall()
    ]

    evidence = [
        dict(row)
        for row in connection.execute(
            """
            SELECT id, original_filename, content_type, file_size, sha256,
                   verification_status, created_at
            FROM evidence_files
            WHERE mission_id = ?
            ORDER BY created_at DESC
            """,
            (mission_id,),
        ).fetchall()
    ]

    tasks = []
    for row in connection.execute(
        """
        SELECT id, title, detail, source, status, approval_required,
               depends_on, order_index, created_at, updated_at
        FROM recovery_tasks
        WHERE mission_id = ?
        ORDER BY COALESCE(order_index, 9999), created_at ASC
        """,
        (mission_id,),
    ).fetchall():
        item = dict(row)
        raw_depends = item.get("depends_on")
        if isinstance(raw_depends, str) and raw_depends.strip():
            try:
                item["depends_on"] = json.loads(raw_depends)
            except ValueError:
                item["depends_on"] = []
        else:
            item["depends_on"] = []
        item["approval_required"] = bool(item.get("approval_required"))
        tasks.append(item)

    approvals = [
        dict(row)
        for row in connection.execute(
            """
            SELECT id, action, details, status, requested_at, decided_at,
                   task_id, source
            FROM approval_requests
            WHERE mission_id = ?
            ORDER BY requested_at DESC
            """,
            (mission_id,),
        ).fetchall()
    ]

    questions = [
        dict(row)
        for row in connection.execute(
            """
            SELECT topic, status, answer_summary, updated_at
            FROM conversation_questions
            WHERE mission_id = ?
            """,
            (mission_id,),
        ).fetchall()
    ]

    claims = [
        dict(row)
        for row in connection.execute(
            """
            SELECT id, evidence_id, extracted_value, verification_status,
                   reviewer_decision, reviewed_at
            FROM extracted_claims
            WHERE mission_id = ?
            """,
            (mission_id,),
        ).fetchall()
    ]

    plan_exists = any(
        connection.execute(
            f"SELECT COUNT(*) AS c FROM {table} WHERE mission_id = ?",
            (mission_id,),
        ).fetchone()["c"]
        for table in ("recovery_plans", "ai_recovery_plans", "autonomous_recovery_plans")
    )

    stage = current_stage(connection, mission_id)

    return {
        "mission": dict(mission),
        "lifecycle_stage": stage,
        "facts": facts,
        "evidence": evidence,
        "tasks": tasks,
        "approvals": approvals,
        "questions": questions,
        "claims": claims,
        "has_plan": plan_exists,
    }


# --- Evidence gaps (shared with decision engine) ----------------------------


def derive_evidence_gaps(connection, mission_id: str, facts: list[dict]) -> dict:
    """Required vs available evidence for this mission (from real records)."""
    evidence = load_mission_context(connection, mission_id)["evidence"]

    required: list[dict] = []
    autonomous = connection.execute(
        "SELECT plan_json FROM autonomous_recovery_plans WHERE mission_id = ?",
        (mission_id,),
    ).fetchone()
    if autonomous:
        try:
            plan = json.loads(autonomous["plan_json"])
            required = [
                dict(item) for item in plan.get("required_documents", [])
            ]
        except (TypeError, ValueError):
            required = []

    if not required:
        for fact in facts:
            if fact.get("fact_key") not in {"damaged_documents", "documents_mentioned"}:
                continue
            for name in str(fact.get("fact_value", "")).split(","):
                name = name.strip()
                if not name:
                    continue
                required.append(
                    {
                        "name": name,
                        "status": (
                            "damaged_or_lost"
                            if fact.get("fact_key") == "damaged_documents"
                            else "status_unknown"
                        ),
                        "provenance": fact.get("provenance"),
                        "matching_evidence_ids": [],
                        "evidence_status": "missing",
                    }
                )

    for item in required:
        if item.get("matching_evidence_ids") is None:
            item["matching_evidence_ids"] = []
        if not item.get("evidence_status"):
            needle = str(item.get("name", "")).lower()[:6]
            matches = [
                ev["id"]
                for ev in evidence
                if needle and needle in (ev.get("original_filename") or "").lower()
            ]
            item["matching_evidence_ids"] = matches
            item["evidence_status"] = "available" if matches else "missing"

    missing = [item for item in required if item.get("evidence_status") != "available"]
    return {"available": evidence, "required": required, "missing": missing}


# --- Priority engine (Phase 5) ---------------------------------------------


def categorize_task(title: str, detail: str = "") -> tuple[str, int]:
    text = f"{title} {detail}".lower()
    for category, keywords, score in CATEGORY_RULES:
        for keyword in keywords:
            if keyword.lower() in text:
                return category, score
    return DEFAULT_CATEGORY, DEFAULT_CATEGORY_SCORE


def detect_emergency(facts: list[dict]) -> tuple[bool, dict | None]:
    """Emergency = an explicit unsafe/danger signal in recorded facts."""
    for fact in facts:
        value = str(fact.get("fact_value", "")).lower()
        for keyword in EMERGENCY_SAFETY_KEYWORDS:
            if keyword.lower() in value:
                return True, fact
    return False, None


def _task_is_blocked(task: dict, tasks_by_id: dict[str, dict]) -> bool:
    if task.get("status") == "blocked":
        return True
    for dep_id in task.get("depends_on") or []:
        dep = tasks_by_id.get(dep_id)
        if dep is None or dep.get("status") != "completed":
            return True
    return False


def prioritize_tasks(tasks: list[dict], emergency_mode: bool = False) -> list[dict]:
    """Rank tasks: safety first, emergency before ordinary, blockers visible."""
    tasks_by_id = {task["id"]: task for task in tasks}
    ranked: list[dict] = []

    for task in tasks:
        category, base_score = categorize_task(
            task.get("title", ""), task.get("detail", "") or ""
        )
        score = base_score
        emergency = category == "safety"
        if emergency_mode and emergency:
            score += 25

        blocked = _task_is_blocked(task, tasks_by_id)
        if blocked:
            score -= 30

        completed = task.get("status") == "completed"
        if completed:
            score -= 1000

        ranked.append(
            {
                "task": task,
                "category": category,
                "score": score,
                "emergency": emergency,
                "blocked": blocked,
                "completed": completed,
            }
        )

    ranked.sort(
        key=lambda item: (
            -item["score"],
            item["task"].get("order_index") or 9999,
            item["task"].get("created_at") or "",
        )
    )
    return ranked


# --- Verified outcomes (Phase 2/4) -----------------------------------------


def verified_outcomes(connection, mission_id: str) -> list[dict]:
    """Outcomes a human confirmed. Never inferred from task status alone."""
    from backend.app.services.voice_service import redact_text

    outcomes: list[dict] = []

    for row in connection.execute(
        """
        SELECT id, evidence_id, extracted_value, reviewer_decision, reviewed_at
        FROM extracted_claims
        WHERE mission_id = ? AND reviewer_decision = 'CONFIRMED'
        ORDER BY reviewed_at DESC
        """,
        (mission_id,),
    ).fetchall():
        value = str(row["extracted_value"] or "")
        redacted, _ = redact_text(value)
        outcomes.append(
            {
                "type": "claim_confirmed",
                "claim_id": row["id"],
                "evidence_id": row["evidence_id"],
                "value": redacted[:120],
                "decided_at": row["reviewed_at"],
            }
        )

    for row in connection.execute(
        """
        SELECT id, original_filename, verification_decided_at
        FROM evidence_files
        WHERE mission_id = ? AND verification_status = 'verified'
        ORDER BY created_at DESC
        """,
        (mission_id,),
    ).fetchall():
        outcomes.append(
            {
                "type": "evidence_verified",
                "evidence_id": row["id"],
                "filename": row["original_filename"],
                "decided_at": row["verification_decided_at"],
            }
        )

    return outcomes


# --- Decision engine (Phase 3) ---------------------------------------------


def _select_supporting_facts(facts: list[dict], keywords: str) -> list[dict]:
    """Pick real recorded facts relevant to the recommendation."""
    tokens = {
        token
        for token in "".join(
            ch.lower() if ch.isalnum() else " " for ch in keywords
        ).split()
        if len(token) > 2
    }
    scored: list[tuple[int, dict]] = []
    for fact in facts:
        haystack = f"{fact.get('fact_key', '')} {fact.get('fact_value', '')}".lower()
        overlap = sum(1 for token in tokens if token in haystack)
        scored.append((overlap, fact))

    relevant = [
        {"key": f["fact_key"], "value": f["fact_value"], "provenance": f["provenance"]}
        for overlap, f in scored
        if overlap > 0
    ]
    if relevant:
        return relevant[:5]

    # No keyword overlap: fall back to the strongest recorded facts only.
    return [
        {"key": f["fact_key"], "value": f["fact_value"], "provenance": f["provenance"]}
        for _overlap, f in scored[:3]
    ]


def _select_evidence_refs(evidence: list[dict], keywords: str) -> list[dict]:
    tokens = {
        token
        for token in "".join(
            ch.lower() if ch.isalnum() else " " for ch in keywords
        ).split()
        if len(token) > 2
    }
    refs = []
    for ev in evidence:
        name = (ev.get("original_filename") or "").lower()
        refs.append(
            {
                "evidence_id": ev["id"],
                "filename": ev.get("original_filename"),
                "verification_status": ev.get("verification_status"),
                "relevant": any(token in name for token in tokens),
            }
        )
    refs.sort(key=lambda r: (not r["relevant"], r["filename"] or ""))
    for ref in refs:
        ref.pop("relevant", None)
    return refs[:5]


def decide_next_action(connection, mission_id: str) -> dict:
    """One central decision: the single most useful next recovery action."""
    ctx = load_mission_context(connection, mission_id)
    facts = ctx["facts"]
    tasks = ctx["tasks"]
    approvals = ctx["approvals"]
    evidence = ctx["evidence"]

    emergency, safety_fact = detect_emergency(facts)
    ranked = prioritize_tasks(tasks, emergency_mode=emergency)
    ready = [
        item
        for item in ranked
        if not item["blocked"] and item["task"]["status"] == "pending"
    ]
    blocked_items = [
        item for item in ranked if item["blocked"] and item["task"]["status"] != "completed"
    ]
    pending_approvals = [a for a in approvals if a["status"] == "pending"]
    gaps = derive_evidence_gaps(connection, mission_id, facts)
    missing_topics = memory.next_missing_topics(connection, mission_id)
    outcomes = verified_outcomes(connection, mission_id)

    decision: dict = {
        "mission_id": mission_id,
        "current_stage": ctx["lifecycle_stage"],
        "decided_at": utc_now_iso(),
        "emergency_mode": emergency,
        "recommended_action": None,
        "reason": "",
        "supporting_facts": [],
        "evidence_references": [],
        "confidence": "low",
        "missing_information": [],
        "requires_human_approval": False,
        "blocked_tasks": [
            {
                "id": item["task"]["id"],
                "title": item["task"]["title"],
                "category": item["category"],
                "depends_on": item["task"].get("depends_on") or [],
            }
            for item in blocked_items
        ],
        "pending_approvals": [
            {"id": a["id"], "action": a["action"], "task_id": a.get("task_id")}
            for a in pending_approvals
        ],
        "verified_outcomes_count": len(outcomes),
        "notice": NOTICE,
    }

    def finish(
        action_type: str,
        label: str,
        reason: str,
        confidence: str,
        requires_approval: bool,
        keywords: str,
        target_id: str | None = None,
        category: str | None = None,
    ) -> dict:
        decision["recommended_action"] = {
            "type": action_type,
            "label": label,
            "target_id": target_id,
            "category": category,
        }
        decision["reason"] = reason
        decision["confidence"] = confidence
        decision["requires_human_approval"] = requires_approval
        decision["supporting_facts"] = _select_supporting_facts(facts, keywords)
        decision["evidence_references"] = _select_evidence_refs(evidence, keywords)
        missing: list[str] = []
        if not ctx["has_plan"]:
            missing.append("No recovery plan generated yet")
        if gaps["missing"]:
            missing.append(
                "Missing evidence: "
                + ", ".join(str(item.get("name")) for item in gaps["missing"][:5])
            )
        for topic in missing_topics:
            missing.append(f"Unanswered: {topic.get('topic')}")
        if not tasks:
            missing.append("No recovery tasks defined yet")
        decision["missing_information"] = missing
        return decision

    # 1. Emergency household safety outranks everything.
    if emergency and safety_fact is not None:
        return finish(
            "safety_guidance",
            "Guide the household to immediate safety and away from danger",
            (
                "A recorded household safety fact flags danger, so safety "
                "comes before any documentation work."
            ),
            "high",
            False,
            f"{safety_fact['fact_key']} {safety_fact['fact_value']}",
            category="safety",
        )

    # 2. Pending human approvals gate everything sensitive.
    if pending_approvals:
        first = pending_approvals[0]
        return finish(
            "review_approval",
            f"Review pending approval: {first['action']}",
            (
                f"{len(pending_approvals)} approval request(s) are waiting "
                "in the Approval Center. Nothing sensitive executes without "
                "a human decision."
            ),
            "high",
            True,
            first["action"],
            target_id=first["id"],
        )

    # 3. Blocked tasks: surface the dependency chain first.
    if blocked_items:
        item = blocked_items[0]
        deps = ", ".join(item["task"].get("depends_on") or []) or "unknown"
        return finish(
            "unblock_task",
            f"Complete dependencies for: {item['task']['title']}",
            (
                "This task depends on other work that is not completed yet "
                f"(depends on: {deps})."
            ),
            "medium",
            False,
            f"{item['task']['title']} {item['task'].get('detail') or ''}",
            target_id=item["task"]["id"],
            category=item["category"],
        )

    # 4. A ready task that needs approval first.
    approval_ready = [
        item
        for item in ready
        if item["task"].get("approval_required")
        and not _task_has_approved_approval(connection, item["task"]["id"])
    ]
    if approval_ready:
        item = approval_ready[0]
        return finish(
            "request_approval",
            f"Request human approval for: {item['task']['title']}",
            (
                "This task is marked approval_required and no approval has "
                "been granted for it yet."
            ),
            "high",
            True,
            f"{item['task']['title']} {item['task'].get('detail') or ''}",
            target_id=item["task"]["id"],
            category=item["category"],
        )

    # 5. A ready task that can simply be worked on.
    if ready:
        item = ready[0]
        return finish(
            "work_task",
            f"Next task: {item['task']['title']}",
            (
                "Highest-priority task whose dependencies are satisfied"
                + (
                    " and whose approval is already granted."
                    if item["task"].get("approval_required")
                    else "."
                )
            ),
            "medium",
            False,
            f"{item['task']['title']} {item['task'].get('detail') or ''}",
            target_id=item["task"]["id"],
            category=item["category"],
        )

    # 6. Missing evidence for documents the household reported.
    if gaps["missing"]:
        names = ", ".join(str(item.get("name")) for item in gaps["missing"][:3])
        return finish(
            "collect_evidence",
            f"Upload missing evidence: {names}",
            (
                "Documents the household reported are still missing from "
                "the Evidence Vault."
            ),
            "medium",
            False,
            names,
        )

    # 7. Household information still needed.
    if missing_topics:
        topic = missing_topics[0]
        question = topic.get("question") or topic.get("topic", "")
        return finish(
            "ask_household",
            f"Ask the household: {question}",
            (
                "Required recovery information is still missing from the "
                "conversation record."
            ),
            "medium",
            False,
            str(topic.get("topic", "")),
        )

    # 8. No plan yet.
    if not ctx["has_plan"]:
        return finish(
            "generate_plan",
            "Generate the autonomous recovery plan",
            "No recovery plan exists for this mission yet.",
            "medium",
            False,
            "",
        )

    # 9. Work is done but nothing has been human-verified yet.
    if not outcomes and tasks:
        return finish(
            "verify_outcomes",
            "Verify recovery outcomes (confirm extracted claims)",
            (
                "Tasks exist but no outcome has been confirmed by a human "
                "reviewer yet. Completion cannot be claimed."
            ),
            "medium",
            False,
            "",
        )

    # 10. Nothing to recommend: keep gathering information.
    return finish(
        "gather_information",
        "Continue the household assessment",
        "No actionable task, evidence gap or approval is currently known.",
        "low",
        False,
        "",
    )


def _task_has_approved_approval(connection, task_id: str | None) -> bool:
    if not task_id:
        return False
    row = connection.execute(
        """
        SELECT COUNT(*) AS c FROM approval_requests
        WHERE task_id = ? AND status = 'approved'
        """,
        (task_id,),
    ).fetchone()
    return bool(row and row["c"])


# --- Aggregated status (voice + command center) -----------------------------


def _progress(stage: str, tasks: list[dict]) -> dict:
    index = STAGE_INDEX.get(stage, 0)
    stage_pct = round(index / (len(LIFECYCLE_STAGES) - 1) * 100)
    total = len(tasks)
    completed = sum(1 for t in tasks if t.get("status") == "completed")
    task_pct = round(completed / total * 100) if total else 0
    return {
        "percent": stage_pct,
        "stage_index": index,
        "stages_total": len(LIFECYCLE_STAGES),
        "tasks_total": total,
        "tasks_completed": completed,
        "task_completion_percent": task_pct,
    }


def recovery_status(connection, mission_id: str) -> dict:
    """Compact status for the voice operator (read-only)."""
    ctx = load_mission_context(connection, mission_id)
    stage = ctx["lifecycle_stage"]
    pre = _stage_preconditions(connection, mission_id)
    emergency, _ = detect_emergency(ctx["facts"])
    gaps = derive_evidence_gaps(connection, mission_id, ctx["facts"])
    outcomes = verified_outcomes(connection, mission_id)
    tasks_by_status: dict[str, int] = {}
    for task in ctx["tasks"]:
        tasks_by_status[task["status"]] = tasks_by_status.get(task["status"], 0) + 1

    return {
        "mission_id": mission_id,
        "mission_title": ctx["mission"]["title"],
        "lifecycle_stage": stage,
        "lifecycle_label": STAGE_LABELS.get(stage, stage),
        "progress": _progress(stage, ctx["tasks"]),
        "emergency_mode": emergency,
        "pending_approvals": pre["pending_approvals"],
        "blocked_tasks": sum(
            1
            for item in prioritize_tasks(ctx["tasks"], emergency)
            if item["blocked"] and item["task"]["status"] != "completed"
        ),
        "missing_evidence_count": len(gaps["missing"]),
        "missing_evidence": [
            str(item.get("name")) for item in gaps["missing"][:10]
        ],
        "tasks_by_status": tasks_by_status,
        "verified_outcomes": outcomes[:10],
        "verified_outcomes_count": len(outcomes),
        "notice": NOTICE,
    }


def mission_overview(connection, mission_id: str) -> dict:
    """Full command-center payload built from the shared mission context."""
    ctx = load_mission_context(connection, mission_id)
    stage = ctx["lifecycle_stage"]
    decision = decide_next_action(connection, mission_id)
    emergency, _ = detect_emergency(ctx["facts"])
    ranked = prioritize_tasks(ctx["tasks"], emergency_mode=emergency)
    gaps = derive_evidence_gaps(connection, mission_id, ctx["facts"])
    outcomes = verified_outcomes(connection, mission_id)
    events = list_events(connection, mission_id, limit=100)

    pending_approvals = [a for a in ctx["approvals"] if a["status"] == "pending"]
    decided_approvals = [a for a in ctx["approvals"] if a["status"] != "pending"]
    task_titles = {task["id"]: task["title"] for task in ctx["tasks"]}
    for approval in ctx["approvals"]:
        linked = approval.get("task_id")
        approval["task_title"] = task_titles.get(linked) if linked else None

    missing_topics = memory.next_missing_topics(connection, mission_id)

    return {
        "success": True,
        "mission_id": mission_id,
        "generated_at": utc_now_iso(),
        "mission": ctx["mission"],
        "lifecycle": {
            "current_stage": stage,
            "label": STAGE_LABELS.get(stage, stage),
            "stages": [
                {
                    "id": stage_id,
                    "label": STAGE_LABELS[stage_id],
                    "index": STAGE_INDEX[stage_id],
                    "status": (
                        "completed"
                        if STAGE_INDEX[stage_id] < STAGE_INDEX[stage]
                        else "current"
                        if stage_id == stage
                        else "upcoming"
                    ),
                }
                for stage_id in LIFECYCLE_STAGES
            ],
            "allowed_next": forward_targets(stage),
        },
        "progress": _progress(stage, ctx["tasks"]),
        "decision": decision,
        "priorities": {
            "emergency_mode": emergency,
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
                }
                for item in ranked
                if not item["completed"]
            ][:15],
        },
        "critical_missing_evidence": gaps["missing"],
        "blocked_tasks": decision["blocked_tasks"],
        "pending_approvals": pending_approvals,
        "decided_approvals_count": len(decided_approvals),
        "verified_outcomes": outcomes,
        "missing_information": decision["missing_information"],
        "missing_topics": missing_topics,
        "recent_events": events[-40:],
        "notice": NOTICE,
    }


__all__ = [
    "CATEGORY_RULES",
    "EVENT_TYPES",
    "LIFECYCLE_STAGES",
    "NOTICE",
    "STAGE_INDEX",
    "STAGE_LABELS",
    "VALID_TRANSITIONS",
    "categorize_task",
    "completion_gate",
    "current_stage",
    "decide_next_action",
    "derive_evidence_gaps",
    "detect_emergency",
    "forward_targets",
    "list_events",
    "load_mission_context",
    "mission_overview",
    "note_event",
    "prioritize_tasks",
    "reconcile_lifecycle",
    "record_event",
    "recovery_status",
    "transition_lifecycle",
    "verified_outcomes",
]
