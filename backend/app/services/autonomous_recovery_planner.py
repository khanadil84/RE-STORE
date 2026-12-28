"""Autonomous recovery planning for RE:STORE.

Builds a structured recovery plan from what is actually known: the mission
description, conversation memory (with provenance), uploaded evidence and
tracked recovery tasks.

Hard rules enforced here:

- Official procedures are never invented. Every procedure entry is emitted
  as TO_VERIFY with no URL, fee, form number or timeline.
- Nothing is ever marked submitted, applied for, approved or executed.
- Facts keep their provenance; AI-inferred facts are surfaced as unverified.
"""

import json
from datetime import datetime, timezone

from backend.app.services import conversation_memory as memory

PLAN_VERSION = "2.0"
PLANNING_MODE = "autonomous_rule_based"

STATUS_PENDING = "pending"
STATUS_AWAITING_APPROVAL = "awaiting_approval"
STATUS_BLOCKED = "blocked"

SAFETY_GUARANTEES = [
    "No application, form or request has been submitted to any authority.",
    "No external action runs without explicit human approval in the Approval Center.",
    "Official procedures are listed only as items to verify — none are asserted as current.",
    "AI-inferred facts are never presented as verified.",
    "No document is claimed to be authentic, verified or genuine.",
]

PROCEDURE_VERIFICATION_STEP = (
    "Confirm the current replacement procedure directly with the issuing authority "
    "(official website counter or nearest office) before preparing anything."
)


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _fact_map(facts: list[dict]) -> dict[str, dict]:
    mapped: dict[str, dict] = {}
    for fact in facts:
        key = fact.get("fact_key")
        if key and key not in mapped:
            mapped[key] = fact
    return mapped


def derive_required_documents(facts: list[dict]) -> list[dict]:
    """Documents the household needs, strictly from recorded facts."""
    fact_map = _fact_map(facts)
    required: list[dict] = []

    damaged = fact_map.get("damaged_documents")
    if damaged:
        for name in str(damaged.get("fact_value", "")).split(","):
            name = name.strip()
            if name:
                required.append(
                    {
                        "name": name,
                        "reason": "Reported damaged or lost by the household.",
                        "status": "damaged_or_lost",
                        "provenance": damaged.get("provenance", memory.PROVENANCE_UNKNOWN),
                        "source": damaged.get("source"),
                    }
                )

    mentioned = fact_map.get("documents_mentioned")
    if mentioned:
        for name in str(mentioned.get("fact_value", "")).split(","):
            name = name.strip()
            if name and not any(item["name"] == name for item in required):
                required.append(
                    {
                        "name": name,
                        "reason": "Mentioned in conversation; damage status not established.",
                        "status": "status_unknown",
                        "provenance": mentioned.get("provenance", memory.PROVENANCE_UNKNOWN),
                        "source": mentioned.get("source"),
                    }
                )

    return required


def _load_evidence(connection, mission_id: str) -> list[dict]:
    rows = connection.execute(
        """
        SELECT id, original_filename, content_type, file_size, sha256,
               verification_status, created_at
        FROM evidence_files
        WHERE mission_id = ?
        ORDER BY created_at DESC
        """,
        (mission_id,),
    ).fetchall()
    return [dict(row) for row in rows]


def _load_tracked_tasks(connection, mission_id: str) -> list[dict]:
    rows = connection.execute(
        """
        SELECT id, title, detail, source, status, approval_required,
               depends_on, order_index, created_at
        FROM recovery_tasks
        WHERE mission_id = ?
        ORDER BY COALESCE(order_index, 9999), created_at ASC
        """,
        (mission_id,),
    ).fetchall()
    tasks = []
    for row in rows:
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
    return tasks


def build_recovery_objective(mission: dict, fact_map: dict[str, dict]) -> str:
    disaster = fact_map.get("disaster_type")
    disaster_label = str(disaster["fact_value"]) if disaster else "reported disaster"
    documents = fact_map.get("damaged_documents")
    if documents:
        document_label = str(documents["fact_value"])
        goal = f"restore or replace {document_label}"
    else:
        goal = "establish which household records still exist and which must be replaced"

    return (
        f"Help mission “{mission['title']}” {goal} after a {disaster_label} incident, "
        f"using only evidence the household actually holds, and stop at human approval "
        f"before any external submission."
    )


def build_household_situation(facts: list[dict], mission: dict) -> dict:
    fact_map = _fact_map(facts)
    fields = {}
    for key in (
        "disaster_type",
        "household_safety",
        "household_location",
        "family_situation",
        "recovery_priority",
        "damaged_documents",
        "available_evidence",
    ):
        fact = fact_map.get(key)
        if fact:
            fields[key] = {
                "value": fact["fact_value"],
                "provenance": fact["provenance"],
                "source": fact.get("source"),
                "updated_at": fact.get("updated_at"),
            }
        else:
            fields[key] = {"value": None, "provenance": memory.PROVENANCE_UNKNOWN}

    known = [k for k, v in fields.items() if v.get("value")]
    unknown = [k for k, v in fields.items() if not v.get("value")]

    return {
        "mission_id": mission["id"],
        "mission_status": mission["status"],
        "summary": mission["description"],
        "fields": fields,
        "known_topics": known,
        "unknown_topics": unknown,
        "contains_unverified_inferences": any(
            v.get("provenance") == memory.PROVENANCE_AI_INFERRED for v in fields.values()
        ),
    }


def build_missing_information(connection, mission_id: str, facts: list[dict]) -> list[dict]:
    missing: list[dict] = []
    fact_keys = {fact.get("fact_key") for fact in facts}

    for item in memory.next_missing_topics(connection, mission_id, limit=10):
        missing.append(
            {
                "kind": "conversation_topic",
                "reference": item["topic"],
                "description": item["label"],
                "why": "Not answered by the household yet.",
            }
        )

    for fact in facts:
        if fact.get("provenance") == memory.PROVENANCE_AI_INFERRED:
            missing.append(
                {
                    "kind": "unverified_fact",
                    "reference": fact.get("fact_key"),
                    "description": f"{fact.get('fact_key')} = {fact.get('fact_value')}",
                    "why": "AI-inferred; must be confirmed by the household before use.",
                }
            )

    if "damaged_documents" not in fact_keys and "documents_mentioned" not in fact_keys:
        missing.append(
            {
                "kind": "conversation_topic",
                "reference": "damaged_documents",
                "description": memory.TOPIC_REGISTRY["damaged_documents"]["label"],
                "why": "Required documents cannot be planned without knowing what was lost.",
            }
        )

    return missing


def build_required_documents(facts: list[dict], evidence: list[dict]) -> list[dict]:
    required = derive_required_documents(facts)
    for item in required:
        needle = item["name"].lower()
        matches = [
            ev["id"]
            for ev in evidence
            if needle[:6] in (ev.get("original_filename") or "").lower()
            or (ev.get("original_filename") or "").lower() in needle
        ]
        item["matching_evidence_ids"] = matches
        item["evidence_status"] = "available" if matches else "missing"
    return required


def build_recovery_tasks(
    required_documents: list[dict],
    tracked_tasks: list[dict],
) -> list[dict]:
    tasks = [
        {
            "id": "task_confirm_safety",
            "order": 1,
            "title": "Confirm household safety and shelter",
            "detail": "Establish where the household is staying and whether anyone is injured.",
            "depends_on": [],
            "approval_required": False,
            "status": STATUS_PENDING,
            "execution": "NOT_EXECUTED",
        },
        {
            "id": "task_inventory_evidence",
            "order": 2,
            "title": "Inventory available evidence",
            "detail": "List every document copy, photograph or receipt the household still holds.",
            "depends_on": ["task_confirm_safety"],
            "approval_required": False,
            "status": STATUS_PENDING,
            "execution": "NOT_EXECUTED",
        },
        {
            "id": "task_record_missing_documents",
            "order": 3,
            "title": "Record damaged and missing documents",
            "detail": "Capture the exact list of damaged or lost documents with provenance.",
            "depends_on": ["task_inventory_evidence"],
            "approval_required": False,
            "status": STATUS_PENDING,
            "execution": "NOT_EXECUTED",
        },
        {
            "id": "task_verify_official_procedures",
            "order": 4,
            "title": "Verify official replacement procedures",
            "detail": PROCEDURE_VERIFICATION_STEP,
            "depends_on": ["task_record_missing_documents"],
            "approval_required": False,
            "status": STATUS_PENDING,
            "execution": "NOT_EXECUTED",
        },
        {
            "id": "task_prepare_application_drafts",
            "order": 5,
            "title": "Prepare application drafts and evidence bundle",
            "detail": (
                "Draft locally for human review. Drafting is not submission; "
                "nothing leaves this system at this step."
            ),
            "depends_on": ["task_verify_official_procedures"],
            "approval_required": False,
            "status": STATUS_PENDING,
            "execution": "NOT_EXECUTED",
        },
        {
            "id": "task_human_authorization",
            "order": 6,
            "title": "Obtain human authorization before any external action",
            "detail": (
                "No application may be submitted and no personal record may be shared "
                "until a human approves this step in the Approval Center."
            ),
            "depends_on": ["task_prepare_application_drafts"],
            "approval_required": True,
            "status": STATUS_AWAITING_APPROVAL,
            "execution": "NOT_EXECUTED",
        },
        {
            "id": "task_verify_outcomes",
            "order": 7,
            "title": "Verify acknowledgements and record outcomes",
            "detail": (
                "Only after an approval is approved AND execution is independently "
                "confirmed by the household. Never assume an application went through."
            ),
            "depends_on": ["task_human_authorization"],
            "approval_required": False,
            "status": STATUS_BLOCKED,
            "execution": "NOT_EXECUTED",
            "blocked_reason": "Waiting for confirmed human-authorized execution.",
        },
    ]

    for item in required_documents:
        tasks.append(
            {
                "id": f"task_document_{item['name'].lower().replace(' ', '_')[:32]}",
                "order": 3,
                "title": f"Recover document: {item['name']}",
                "detail": (
                    f"Status: {item['status']}. Provenance: {item['provenance']}. "
                    f"Evidence status: {item.get('evidence_status', 'missing')}."
                ),
                "depends_on": ["task_record_missing_documents"],
                "approval_required": False,
                "status": STATUS_PENDING,
                "execution": "NOT_EXECUTED",
            }
        )

    for tracked in tracked_tasks:
        tasks.append(
            {
                "id": tracked["id"],
                "order": tracked.get("order_index") or 99,
                "title": tracked["title"],
                "detail": tracked.get("detail") or "",
                "depends_on": tracked.get("depends_on") or [],
                "approval_required": tracked.get("approval_required", False),
                "status": tracked.get("status") or STATUS_PENDING,
                "execution": "NOT_EXECUTED",
                "source": tracked.get("source"),
                "tracked": True,
            }
        )

    return tasks


def build_official_procedures(required_documents: list[dict]) -> list[dict]:
    if not required_documents:
        return [
            {
                "document": "unknown",
                "verification_step": PROCEDURE_VERIFICATION_STEP,
                "status": "TO_VERIFY",
                "submitted": False,
                "note": "Required documents are not yet known; verify after they are recorded.",
            }
        ]

    return [
        {
            "document": item["name"],
            "verification_step": PROCEDURE_VERIFICATION_STEP,
            "status": "TO_VERIFY",
            "submitted": False,
            "note": (
                "RE:STORE does not store, invent or assert procedure details, "
                "fees, forms, timelines or eligibility."
            ),
        }
        for item in required_documents
    ]


def build_dependencies_and_risks(
    facts: list[dict],
    required_documents: list[dict],
    evidence: list[dict],
    missing_information: list[dict],
) -> list[dict]:
    risks: list[dict] = [
        {
            "id": "risk_unverified_procedure",
            "severity": "high",
            "description": (
                "Official replacement procedures are unverified. Acting on an assumed "
                "procedure can waste time or submit wrong paperwork."
            ),
            "affects": ["task_verify_official_procedures"],
            "mitigation": "Verify with the issuing authority before preparing anything.",
        },
        {
            "id": "risk_no_execution_guarantee",
            "severity": "high",
            "description": (
                "Approval records authorization only. Execution never happens "
                "automatically and must be confirmed independently."
            ),
            "affects": ["task_human_authorization", "task_verify_outcomes"],
            "mitigation": "Keep every action NOT_EXECUTED until execution is confirmed.",
        },
    ]

    if not evidence:
        risks.append(
            {
                "id": "risk_no_evidence",
                "severity": "high",
                "description": "No evidence records exist yet for this mission.",
                "affects": ["task_inventory_evidence", "task_prepare_application_drafts"],
                "mitigation": "Collect document copies and photographs before drafting.",
            }
        )

    unverified = [
        item
        for item in missing_information
        if item["kind"] == "unverified_fact"
    ]
    if unverified:
        risks.append(
            {
                "id": "risk_ai_inference",
                "severity": "medium",
                "description": (
                    f"{len(unverified)} fact(s) in memory are AI-inferred and not "
                    "confirmed by the household."
                ),
                "affects": ["task_record_missing_documents"],
                "mitigation": "Confirm each inferred fact with the household before use.",
            }
        )

    if not required_documents:
        risks.append(
            {
                "id": "risk_unknown_documents",
                "severity": "high",
                "description": "Required documents are unknown; the plan cannot target them.",
                "affects": ["task_record_missing_documents"],
                "mitigation": "Record damaged and missing documents with the household.",
            }
        )

    return risks


def build_human_approval_requirements(tasks: list[dict]) -> list[dict]:
    requirements = []
    for task in tasks:
        if task.get("approval_required"):
            requirements.append(
                {
                    "task_ref": task["id"],
                    "title": task["title"],
                    "reason": (
                        "Sensitive external action: sharing personal records or "
                        "submitting an application requires explicit human authorization."
                    ),
                    "status": "required_before_any_external_action",
                    "execution": "NOT_EXECUTED",
                }
            )
    if not requirements:
        requirements.append(
            {
                "task_ref": "any_external_action",
                "title": "Any external submission or data sharing",
                "reason": (
                    "No approval-gated task exists yet; any external action still "
                    "requires explicit human authorization."
                ),
                "status": "required_before_any_external_action",
                "execution": "NOT_EXECUTED",
            }
        )
    return requirements


def build_autonomous_recovery_plan(connection, mission_id: str) -> dict:
    mission = connection.execute(
        "SELECT * FROM missions WHERE id = ?",
        (mission_id,),
    ).fetchone()
    if mission is None:
        raise ValueError("Mission not found")

    mission = dict(mission)
    facts = memory.load_facts(connection, mission_id)
    fact_map = _fact_map(facts)
    evidence = _load_evidence(connection, mission_id)
    tracked_tasks = _load_tracked_tasks(connection, mission_id)

    missing_information = build_missing_information(connection, mission_id, facts)
    required_documents = build_required_documents(facts, evidence)
    tasks = build_recovery_tasks(required_documents, tracked_tasks)
    procedures = build_official_procedures(required_documents)
    risks = build_dependencies_and_risks(
        facts, required_documents, evidence, missing_information
    )
    approvals = build_human_approval_requirements(tasks)

    plan = {
        "plan_version": PLAN_VERSION,
        "planning_mode": PLANNING_MODE,
        "mission_id": mission_id,
        "created_at": utc_now_iso(),
        "recovery_objective": build_recovery_objective(mission, fact_map),
        "household_situation": build_household_situation(facts, mission),
        "available_evidence": evidence,
        "missing_information": missing_information,
        "required_documents": required_documents,
        "recovery_tasks": sorted(tasks, key=lambda item: (item["order"], item["id"])),
        "official_procedures_to_verify": procedures,
        "dependencies_and_risks": risks,
        "human_approval_requirements": approvals,
        "tracked_recovery_tasks": tracked_tasks,
        "provenance_legend": memory.PROVENANCE_LEGEND,
        "safety_guarantees": SAFETY_GUARANTEES,
        "counts": {
            "facts": len(facts),
            "evidence": len(evidence),
            "tasks": len(tasks),
            "approval_gated_tasks": len(approvals),
            "missing_information": len(missing_information),
            "procedures_to_verify": len(procedures),
        },
    }
    return plan


def plan_contains_invented_procedure(plan: dict) -> bool:
    """True when the plan asserts an official procedure instead of flagging it."""
    for entry in plan.get("official_procedures_to_verify", []):
        if entry.get("status") != "TO_VERIFY":
            return True
        if entry.get("submitted") is True:
            return True
        blob = json.dumps(entry, ensure_ascii=False).lower()
        if "http://" in blob or "https://" in blob or "www." in blob:
            return True
    return False


def save_autonomous_recovery_plan(connection, mission_id: str, plan: dict) -> None:
    now = plan.get("created_at") or utc_now_iso()
    connection.execute(
        """
        INSERT INTO autonomous_recovery_plans (mission_id, plan_json, created_at)
        VALUES (?, ?, ?)
        ON CONFLICT(mission_id) DO UPDATE SET
            plan_json = excluded.plan_json,
            created_at = excluded.created_at
        """,
        (mission_id, json.dumps(plan, ensure_ascii=False), now),
    )
    connection.commit()


def load_autonomous_recovery_plan(connection, mission_id: str) -> dict | None:
    row = connection.execute(
        "SELECT plan_json FROM autonomous_recovery_plans WHERE mission_id = ?",
        (mission_id,),
    ).fetchone()
    if row is None:
        return None
    try:
        return json.loads(row["plan_json"])
    except ValueError:
        return None


__all__ = [
    "PLANNING_MODE",
    "PLAN_VERSION",
    "SAFETY_GUARANTEES",
    "build_autonomous_recovery_plan",
    "build_official_procedures",
    "build_recovery_objective",
    "build_recovery_tasks",
    "derive_required_documents",
    "load_autonomous_recovery_plan",
    "plan_contains_invented_procedure",
    "save_autonomous_recovery_plan",
]
