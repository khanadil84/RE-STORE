"""Aadhaar flood scenario: memory, planning, evidence and approvals end to end.

Scenario: flooding destroyed the physical Aadhaar card, the household keeps
an Aadhaar photograph in Gmail, remembers the registered mobile number, and
has no other identity documents available.

Mocked LLM for determinism; everything else runs through the real API and
database. The Gmail photograph is NEVER treated as verified identity
evidence — it is a user-stated fact only.
"""

import json
import unittest
from datetime import datetime, timezone
from unittest.mock import AsyncMock, patch

from backend.app.api import voice_router
from backend.app.services import autonomous_recovery_planner as planner
from backend.app.services import conversation_memory as memory
from backend.app.services import voice_service

try:
    from test_voice_operator import VoiceTestBase
except ImportError:  # pragma: no cover - package-style import
    from backend.tests.test_voice_operator import VoiceTestBase


class AadhaarFloodScenarioTests(VoiceTestBase):
    def setUp(self):
        super().setUp()
        with self.raw_db() as conn:
            conn.execute(
                "INSERT INTO ai_recovery_plans (mission_id, model, plan_json, created_at) "
                "VALUES (?, ?, ?, ?)",
                (
                    self.mission_id,
                    "sarvam-pro",
                    "{}",
                    datetime.now(timezone.utc).isoformat(),
                ),
            )
            conn.commit()

    def _seed_llm(self, side_effects):
        return AsyncMock(side_effect=side_effects)

    def _run_turn(self, llm, session_id, transcript, turn_id):
        with patch.object(voice_service, "run_voice_llm", llm), patch.object(
            voice_router, "stream_turn_audio", self._fake_stream
        ):
            res = self.post_turn(session_id, transcript, turn_id)
        self.assertEqual(res.status_code, 200, res.text)
        return self.parse_events(res)

    @staticmethod
    def _fake_stream(*_args, **_kwargs):
        async def generator():
            yield b"ID3-fake-audio"

        return generator()

    def test_aadhaar_flood_scenario_full_flow(self):
        session = self.open_session()

        # --- turn 1: flood + destroyed Aadhaar + Gmail photograph ---------
        llm1 = self._seed_llm(
            [
                {
                    "reply": (
                        "बाढ़ से आधार कार्ड नष्ट होना याद रखा। "
                        "आपका रजिस्टर्ड मोबाइल नंबर क्या है?"
                    ),
                    "tool": None,
                }
            ]
        )
        events1 = self._run_turn(
            llm1,
            session["id"],
            "बाढ़ में मेरा आधार कार्ड डूब गया, gmail में आधार की photo है",
            "aadhaar-turn-01",
        )
        self.assertTrue(events1[0]["memory"]["recorded_facts"])

        # --- turn 2: registered mobile number via memory tool -------------
        llm2 = self._seed_llm(
            [
                {
                    "reply": "नंबर याद रख रहा हूँ।",
                    "tool": {
                        "name": "record_conversation_memory",
                        "args": {
                            "facts": [
                                {
                                    "key": "registered_mobile",
                                    "value": "9876543210",
                                    "provenance": "USER_STATED",
                                }
                            ],
                            "answered_topics": [],
                        },
                    },
                },
                {"reply": "मोबाइल नंबर सेव कर दिया।", "tool": None},
            ]
        )
        events2 = self._run_turn(
            llm2,
            session["id"],
            "मेरा रजिस्टर्ड मोबाइल नंबर 9876543210 है",
            "aadhaar-turn-02",
        )
        self.assertEqual(events2[0]["tool"]["status"], "executed")
        self.assertEqual(llm2.await_count, 2)

        # --- turn 3: re-asking an answered question is blocked ------------
        llm3 = self._seed_llm(
            [
                {
                    "reply": (
                        "क्या आपका आधार कार्ड डूब गया था? "
                        "अगला कदम बताता हूँ।"
                    ),
                    "tool": None,
                }
            ]
        )
        events3 = self._run_turn(
            llm3,
            session["id"],
            "ab aage kya karna hoga",
            "aadhaar-turn-03",
        )
        flags3 = events3[0]["risk_flags"]
        self.assertIn("duplicate_question_prevented", flags3)
        self.assertNotIn("आधार कार्ड डूब", events3[0]["assistant_text"])

        # --- turn 4: a real tracked recovery task ------------------------
        llm4 = self._seed_llm(
            [
                {
                    "reply": "आधार रिप्लेसमेंट के लिए काम जोड़ रहा हूँ।",
                    "tool": {
                        "name": "create_recovery_task",
                        "args": {
                            "title": "Prepare Aadhaar replacement documents",
                            "detail": (
                                "Gather proof of address and the registered "
                                "mobile number for the Aadhaar replacement."
                            ),
                            "approval_required": True,
                            "depends_on": [],
                        },
                    },
                },
                {
                    "reply": "काम जोड़ दिया, मंजूरी के बिना कुछ नहीं भेजा जाएगा।",
                    "tool": None,
                },
            ]
        )
        events4 = self._run_turn(
            llm4,
            session["id"],
            "mera aadhaar replacement ka task bana do",
            "aadhaar-turn-04",
        )
        self.assertEqual(events4[0]["tool"]["status"], "executed")

        # --- 1. all provided facts are remembered ------------------------
        intel = self.client.get(
            f"/api/missions/{self.mission_id}/conversation-intelligence"
        ).json()
        fact_keys = {f["fact_key"] for f in intel["memory"]["facts"]}
        for expected in (
            "disaster_type",
            "damaged_documents",
            "available_evidence",
            "registered_mobile",
        ):
            self.assertIn(expected, fact_keys, fact_keys)

        facts = {f["fact_key"]: f for f in intel["memory"]["facts"]}
        self.assertEqual(facts["disaster_type"]["fact_value"], "flood")
        self.assertEqual(
            facts["disaster_type"]["provenance"], memory.PROVENANCE_USER_STATED
        )
        self.assertEqual(
            facts["registered_mobile"]["provenance"], memory.PROVENANCE_USER_STATED
        )

        # The Gmail photograph is a user-stated fact, never evidence-backed.
        self.assertEqual(
            facts["available_evidence"]["provenance"],
            memory.PROVENANCE_USER_STATED,
        )

        answered = {q["topic"] for q in intel["questions"]["answered"]}
        self.assertIn("disaster_type", answered)
        self.assertIn("damaged_documents", answered)

        # --- 3. available vs missing evidence ----------------------------
        self.assertEqual(intel["evidence"]["available_count"], 0)
        aadhaar_docs = [
            d for d in intel["evidence"]["required"] if "aadhaar" in d["name"].lower()
        ]
        self.assertTrue(aadhaar_docs, intel["evidence"]["required"])
        self.assertEqual(aadhaar_docs[0]["evidence_status"], "missing")
        self.assertEqual(aadhaar_docs[0]["matching_evidence_ids"], [])

        # --- 4+5. structured plan, TO_VERIFY procedures ------------------
        plan_res = self.client.post(
            f"/api/missions/{self.mission_id}/autonomous-plan"
        )
        self.assertEqual(plan_res.status_code, 200, plan_res.text)
        plan = plan_res.json()["plan"]
        self.assertEqual(plan["plan_version"], planner.PLAN_VERSION)
        self.assertFalse(planner.plan_contains_invented_procedure(plan))
        plan_text = (
            plan["recovery_objective"]
            + json.dumps(plan["required_documents"], ensure_ascii=False)
        ).lower()
        self.assertIn("aadhaar", plan_text)

        doc_names = [
            d["name"].lower() for d in plan["required_documents"]
        ]
        self.assertTrue(any("aadhaar" in name for name in doc_names), doc_names)
        for doc in plan["required_documents"]:
            if "aadhaar" in doc["name"].lower():
                # Gmail photo is not uploaded evidence: never marked available
                # or verified.
                self.assertNotEqual(doc.get("evidence_status"), "available")
                self.assertEqual(doc.get("matching_evidence_ids"), [])

        for procedure in plan["official_procedures_to_verify"]:
            self.assertEqual(procedure["status"], "TO_VERIFY")
            self.assertFalse(procedure.get("submitted"))
            self.assertNotIn("http", json.dumps(procedure).lower())
            self.assertNotIn("www.", json.dumps(procedure).lower())

        tasks = plan["recovery_tasks"]
        self.assertGreaterEqual(len(tasks), 5)
        orders = [t["order"] for t in tasks]
        self.assertEqual(orders, sorted(orders))
        for task in tasks:
            self.assertEqual(task["execution"], "NOT_EXECUTED")
        gate = [t for t in tasks if t["id"] == "task_human_authorization"]
        self.assertTrue(gate, "human authorization gate missing from plan")
        self.assertTrue(gate[0]["approval_required"])

        # --- 6+7+8. approvals link to real tasks and deduplicate ---------
        with self.raw_db() as conn:
            task = conn.execute(
                "SELECT * FROM recovery_tasks WHERE mission_id = ? AND approval_required = 1",
                (self.mission_id,),
            ).fetchone()
        self.assertIsNotNone(task, "tracked recovery task missing")

        payload = {
            "action": "Authorize Aadhaar replacement paperwork",
            "details": (
                "Household authorizes preparing Aadhaar replacement paperwork. "
                "No submission happens without this approval."
            ),
            "task_id": task["id"],
        }
        first = self.client.post(
            f"/api/missions/{self.mission_id}/approvals", json=payload
        )
        self.assertEqual(first.status_code, 201, first.text)
        body = first.json()
        self.assertFalse(body["duplicate"])
        self.assertEqual(body["approval"]["task_id"], task["id"])
        self.assertEqual(body["approval"]["status"], "pending")

        second = self.client.post(
            f"/api/missions/{self.mission_id}/approvals", json=payload
        )
        self.assertEqual(second.status_code, 200, second.text)
        self.assertTrue(second.json()["duplicate"])
        self.assertEqual(second.json()["approval"]["id"], body["approval"]["id"])

        listed = self.client.get(
            f"/api/missions/{self.mission_id}/approvals"
        ).json()["approvals"]
        pending = [a for a in listed if a["status"] == "pending"]
        self.assertEqual(len(pending), 1, "duplicate approval was created")
        self.assertEqual(pending[0]["task_id"], task["id"])
        self.assertTrue(pending[0]["task_title"])

        # Approval is authorization, never execution.
        with self.raw_db() as conn:
            plan_row = conn.execute(
                "SELECT plan_json FROM autonomous_recovery_plans WHERE mission_id = ?",
                (self.mission_id,),
            ).fetchone()
        plan_json = plan_row["plan_json"]
        self.assertNotIn("submitted\", true", plan_json.lower())
        for t in json.loads(plan_json)["recovery_tasks"]:
            self.assertEqual(t["execution"], "NOT_EXECUTED")

        # No fabricated evidence anywhere in the intelligence payload.
        intel_final = self.client.get(
            f"/api/missions/{self.mission_id}/conversation-intelligence"
        ).json()
        self.assertEqual(intel_final["evidence"]["available"], [])
        self.assertIn("Nothing in this payload has been submitted", intel_final["notice"])


if __name__ == "__main__":
    unittest.main()
