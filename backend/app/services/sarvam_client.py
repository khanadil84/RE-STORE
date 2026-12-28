import json
import os
from pathlib import Path

import httpx
from dotenv import load_dotenv

ENV_FILE = Path(__file__).resolve().parents[2] / ".env"
load_dotenv(ENV_FILE)

API_KEY = os.getenv("SARVAM_API_KEY", "").strip()
BASE_URL = os.getenv("SARVAM_BASE_URL", "https://api.sarvam.ai").rstrip("/")
MODEL = os.getenv("SARVAM_MODEL", "sarvam-105b")


class SarvamConfigurationError(Exception):
    pass


class SarvamServiceError(Exception):
    pass


SYSTEM_PROMPT = """
You are RE:STORE, an AI-powered household disaster recovery system.

Analyze the household recovery request and return ONE complete JSON object.
Every field listed below is mandatory. Never omit a field.
Use empty arrays when information is unavailable.
Do not return Markdown or explanatory text outside the JSON.

Required JSON structure:
{
  "summary": "A concise summary of the household recovery situation",
  "affected_domains": [],
  "evidence_categories": [
    {
      "name": "Identity documents",
      "reason": "Why this evidence matters",
      "priority": "high"
    }
  ],
  "missing_information": [],
  "risk_flags": [],
  "steps": [
    {
      "title": "Identify available documents",
      "action": "Ask the household which records are available",
      "requires_user_input": true,
      "approval_required": false
    }
  ],
  "verification_requirements": []
}

Rules:
- Every evidence category must contain name, reason, priority.
- Priority must be high, medium, or low.
- Every step must contain title, action, requires_user_input, approval_required.
- Use true or false for boolean fields.
- Never invent documents, evidence, eligibility, schemes, submissions,
  approvals, or benefits.
- Separate known information from missing information.
- Require human approval before sensitive actions.
- Never request passwords, OTPs, or banking PINs.
- If information is unknown, state that it needs verification.
"""


def generate_ai_recovery_plan(description: str) -> dict:
    if not API_KEY:
        raise SarvamConfigurationError(
            "SARVAM_API_KEY is missing from backend/.env"
        )

    endpoint = f"{BASE_URL}/v2/chat/completions"

    payload = {
        "model": MODEL,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": (
                    "Analyze this household recovery request:\n\n"
                    + description[:5000]
                ),
            },
        ],
        "temperature": 0.1,
        "max_tokens": 5000,
        "response_format": {"type": "json_object"},
    }

    try:
        response = httpx.post(
            endpoint,
            headers={
                "api-subscription-key": API_KEY,
                "Content-Type": "application/json",
            },
            json=payload,
            timeout=60.0,
        )
        response.raise_for_status()

        result = response.json()
        content = result["choices"][0]["message"]["content"]
        plan = json.loads(content)

    except httpx.HTTPStatusError as exc:
        raise SarvamServiceError(
            f"Sarvam returned HTTP {exc.response.status_code}"
        ) from exc

    except (httpx.HTTPError, KeyError, IndexError, ValueError) as exc:
        raise SarvamServiceError(
            f"Sarvam response parsing failed: "
            f"{type(exc).__name__}: {str(exc)[:500]}"
        ) from exc

    required = [
        "summary",
        "affected_domains",
        "evidence_categories",
        "missing_information",
        "risk_flags",
        "steps",
        "verification_requirements",
    ]

    if not isinstance(plan, dict):
        raise SarvamServiceError(
            f"Expected JSON object, received {type(plan).__name__}"
        )

    missing = [key for key in required if key not in plan]

    if missing:
        raise SarvamServiceError(
            f"Missing fields: {missing}. "
            f"Fields received: {list(plan.keys())}"
        )

    if not isinstance(plan["steps"], list) or not plan["steps"]:
        raise SarvamServiceError("Recovery plan contains no steps")

    for index, step in enumerate(plan["steps"], start=1):
        if not isinstance(step, dict):
            raise SarvamServiceError("Invalid recovery step")

        required_step_fields = (
            "title",
            "action",
            "requires_user_input",
            "approval_required",
        )

        if not all(key in step for key in required_step_fields):
            raise SarvamServiceError(
                "Recovery step is missing required fields"
            )

        step["step"] = index
        step["status"] = "pending"

    plan["planning_mode"] = "sarvam_ai"
    plan["model"] = MODEL
    plan["human_approval_required"] = True

    return plan
