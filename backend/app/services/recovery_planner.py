import json
from datetime import datetime, timezone

def generate_recovery_plan(description: str) -> dict:
    text = description.lower()

    evidence_categories = [
        "Available identity records",
        "Available household records",
        "Photographs or copies of missing documents",
    ]

    if any(word in text for word in ["education", "school", "college", "student"]):
        evidence_categories.append("Education certificates and academic records")

    if any(word in text for word in ["house", "property", "home", "land"]):
        evidence_categories.append("Property ownership or residence evidence")

    if any(word in text for word in ["bank", "money", "insurance"]):
        evidence_categories.append("Financial or insurance records")

    if any(word in text for word in ["flood", "fire", "disaster"]):
        evidence_categories.append("Available disaster-related evidence")

    steps = [
        {
            "step": 1,
            "title": "Understand household situation",
            "action": "Collect the affected household's recovery requirements.",
            "status": "pending",
            "approval_required": False,
        },
        {
            "step": 2,
            "title": "Collect available evidence",
            "action": "Identify existing documents, copies and photographs.",
            "status": "pending",
            "approval_required": False,
        },
        {
            "step": 3,
            "title": "Identify missing records",
            "action": "Compare available evidence with the records needed.",
            "status": "pending",
            "approval_required": False,
        },
        {
            "step": 4,
            "title": "Research official recovery procedures",
            "action": "Identify authoritative replacement-document procedures.",
            "status": "pending",
            "approval_required": False,
        },
        {
            "step": 5,
            "title": "Prepare recovery applications",
            "action": "Prepare application drafts and supporting evidence.",
            "status": "pending",
            "approval_required": False,
        },
        {
            "step": 6,
            "title": "Obtain user authorization",
            "action": "Request approval before sharing personal information or submitting applications.",
            "status": "awaiting_approval",
            "approval_required": True,
        },
        {
            "step": 7,
            "title": "Verify recovery outcomes",
            "action": "Check acknowledgements and record independently verifiable results.",
            "status": "pending",
            "approval_required": False,
        },
    ]

    return {
        "planner_version": "0.1.0",
        "planning_mode": "initial_rule_based",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "household_description": description,
        "evidence_categories": evidence_categories,
        "steps": steps,
        "safety_rules": [
            "Never fabricate missing documents.",
            "Never claim an application was submitted without evidence.",
            "Never submit sensitive applications without user approval.",
            "Distinguish verified facts from unverified information.",
        ],
        "mission_status": "planning",
    }
