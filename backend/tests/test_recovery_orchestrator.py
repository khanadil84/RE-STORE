"""Recovery orchestration tests: lifecycle, events, decisions, priorities.

Covers Phase 8 of Autonomous Recovery Orchestration 3.0:
mission lifecycle transitions, central orchestration, duplicate event
prevention, task dependencies, recovery prioritization, approval
enforcement, audit integrity, evidence provenance, voice integration
and mission isolation.
"""

import json
import sqlite3
import tempfile
import unittest
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from backend.app import main as app_main
from backend.app.api import voice_router
from backend.app.core import database
from backend.app.services import conversation_memory as memory
from backend.app.services import recovery_orchestrator as orchestrator
from backend.app.services import voice_service

try:
    from test_voice_operator import VoiceTestBase
except ImportError:  # pragma: no cover - package-style import
    from backend.tests.test_voice_operator import VoiceTestBase


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class OrchestratorTestBase(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.test_db = Path(self.tmpdir.name) / "orchestrator_test.db"
        self.test_evidence_dir = Path(self.tmpdir.name) / "evidence"

        @contextmanager
        def closing_connection():
            conn = sqlite3.connect(self.test_db, timeout=30)
            conn.row_factory = sqlite3.Row
            try:
                yield conn
            finally:
                conn.close()

        self.db_patcher = patch.object(database, "DB_PATH", self.test_db)
        self.conn_patcher_db = patch.object(
            database, "get_connection", closing_connection
        )
        self.conn_patcher_main = patch.object(
            app_main, "get_connection", closing_connection
        )
        self.dir_patcher = patch.object(
            app_main, "EVIDENCE_DIRECTORY", self.test_evidence_dir
        )
        self.db_patcher.start()
        self.conn_patcher_db.start()
        self.conn_patcher_main.start()
        self.dir_patcher.start()

        database.initialize_database()
        self.client = TestClient(app_main.app)

        mission_res = self.client.post(
            "/api/missions",
            json={
                "title": "Orchestrator test mission",
                "description": "Flood damaged household documents.",
            },
        )
        self.assertEqual(mission_res.status_code, 201)
        self.mission_id = mission_res.json()["mission"]["id"]

    def tearDown(self):
        self.dir_patcher.stop()
        self.conn_patcher_main.stop()
        self.conn_patcher_db.stop()
        self.db_patcher.stop()
        self.tmpdir.cleanup()

    @contextmanager
    def raw_db(self):
        conn = sqlite3.connect(self.test_db, timeout=30)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
        finally:
            conn.close()

    # --- seeding helpers ---------------------------------------------------

    def seed_fact(self, key, value, provenance="USER_STATED", source="user"):
        with self.raw_db() as conn:
            memory.record_fact(
                conn,
                self.mission_id,
                key,
                value,
                provenance=provenance,
                source=source,
            )
            conn.commit()

    def seed_task(
        self,
        task_id,
        title,
        *,
        status="pending",
        approval_required=0,
        depends_on=None,
        detail="",
    ):
        now = _utc_now()
        with self.raw_db() as conn:
            conn.execute(
                """
                INSERT INTO recovery_tasks
                (id, mission_id, title, detail, source, status, created_at,
                 approval_required, depends_on, order_index, updated_at)
                VALUES (?, ?, ?, ?, 'test', ?, ?, ?, ?, 1, ?)
                """,
                (
                    task_id,
                    self.mission_id,
                    title,
                    detail,
                    status,
                    now,
                    approval_required,
                    json.dumps(depends_on or []),
                    now,
                ),
            )
            conn.commit()

    def seed_approval(
        self, approval_id, action, *, status="pending", task_id=None
    ):
        now = _utc_now()
        with self.raw_db() as conn:
            conn.execute(
                """
                INSERT INTO approval_requests
                (id, mission_id, action, details, status, requested_at,
                 decided_at, task_id, source)
                VALUES (?, ?, ?, 'details', ?, ?, ?, ?, 'test')
                """,
                (
                    approval_id,
                    self.mission_id,
                    action,
                    status,
                    now,
                    now if status != "pending" else None,
                    task_id,
                ),
            )
            conn.commit()

    def seed_rule_plan(self):
        with self.raw_db() as conn:
            conn.execute(
                """
                INSERT INTO recovery_plans (mission_id, plan_json, created_at)
                VALUES (?, ?, ?)
                """,
                (self.mission_id, json.dumps({"steps": []}), _utc_now()),
            )
            conn.commit()

    def seed_evidence(self, evidence_id="ev-seed-1", filename="aadhaar.jpg"):
        now = _utc_now()
        with self.raw_db() as conn:
            conn.execute(
                """
                INSERT INTO evidence_files
                (id, mission_id, original_filename, stored_filename,
                 content_type, file_size, sha256, verification_status, created_at)
                VALUES (?, ?, ?, ?, 'image/jpeg', 10, 'sha', 'unverified', ?)
                """,
                (evidence_id, self.mission_id, filename, evidence_id + ".jpg", now),
            )
            conn.commit()

    def seed_confirmed_claim(self, claim_id="claim-1", evidence_id="ev-seed-1"):
        now = _utc_now()
        with self.raw_db() as conn:
            conn.execute(
                """
                INSERT INTO extracted_claims
                (id, evidence_id, mission_id, source_document, source_sha256,
                 page_num, block_id, reading_order, layout_tag, extracted_value,
                 verification_status, reviewer_decision, reviewer_identity,
                 reviewer_note, reviewed_at, created_at, updated_at)
                VALUES (?, ?, ?, 'aadhaar.jpg', 'sha', 1, 'b1', 1, 'TEXT',
                        '123456789012', 'CONFIRMED', 'CONFIRMED', 'reviewer',
                        'matches scan', ?, ?, ?)
                """,
                (claim_id, evidence_id, self.mission_id, now, now, now),
            )
            conn.commit()

    def lifecycle_stage(self):
        with self.raw_db() as conn:
            row = conn.execute(
                "SELECT lifecycle_stage FROM missions WHERE id = ?",
                (self.mission_id,),
            ).fetchone()
        return row["lifecycle_stage"]

    def event_types(self):
        res = self.client.get(f"/api/missions/{self.mission_id}/events")
        self.assertEqual(res.status_code, 200)
        return [event["event_type"] for event in res.json()["events"]]


class LifecycleTransitionTests(OrchestratorTestBase):
    def test_new_mission_starts_at_disaster_reported(self):
        self.assertEqual(self.lifecycle_stage(), "DISASTER_REPORTED")
        res = self.client.get(f"/api/missions/{self.mission_id}/lifecycle")
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(body["current_stage"], "DISASTER_REPORTED")
        self.assertEqual(len(body["stages"]), 10)
        self.assertIn("HOUSEHOLD_ASSESSMENT", body["allowed_next"])

    def test_valid_forward_transition_records_event(self):
        res = self.client.post(
            f"/api/missions/{self.mission_id}/lifecycle",
            json={"target_stage": "HOUSEHOLD_ASSESSMENT", "reason": "assessment started"},
        )
        self.assertEqual(res.status_code, 200, res.text)
        body = res.json()
        self.assertTrue(body["changed"])
        self.assertEqual(body["to_stage"], "HOUSEHOLD_ASSESSMENT")
        self.assertEqual(self.lifecycle_stage(), "HOUSEHOLD_ASSESSMENT")
        self.assertIn("lifecycle_advanced", self.event_types())

    def test_backward_transition_rejected(self):
        self.client.post(
            f"/api/missions/{self.mission_id}/lifecycle",
            json={"target_stage": "HOUSEHOLD_ASSESSMENT"},
        )
        res = self.client.post(
            f"/api/missions/{self.mission_id}/lifecycle",
            json={"target_stage": "DISASTER_REPORTED"},
        )
        self.assertEqual(res.status_code, 409)
        self.assertIn("forward", res.json()["detail"])
        self.assertEqual(self.lifecycle_stage(), "HOUSEHOLD_ASSESSMENT")

    def test_unknown_stage_rejected(self):
        res = self.client.post(
            f"/api/missions/{self.mission_id}/lifecycle",
            json={"target_stage": "TIME_TRAVEL"},
        )
        self.assertEqual(res.status_code, 409)
        self.assertEqual(self.lifecycle_stage(), "DISASTER_REPORTED")

    def test_same_stage_transition_is_noop(self):
        res = self.client.post(
            f"/api/missions/{self.mission_id}/lifecycle",
            json={"target_stage": "DISASTER_REPORTED"},
        )
        self.assertEqual(res.status_code, 200)
        self.assertFalse(res.json()["changed"])

    def test_reconcile_auto_advances_from_recorded_facts(self):
        self.seed_fact("disaster_type", "flood")
        res = self.client.get(f"/api/missions/{self.mission_id}/orchestrator")
        self.assertEqual(res.status_code, 200)
        # disaster + assessment recorded: stops at EVIDENCE_COLLECTION because
        # no damaged-document fact or evidence exists yet.
        self.assertEqual(self.lifecycle_stage(), "EVIDENCE_COLLECTION")

    def test_completed_tasks_alone_never_complete_recovery(self):
        # Full seed EXCEPT verified outcomes: facts, plan, tasks, approvals.
        self.seed_fact("disaster_type", "flood")
        self.seed_fact("damaged_documents", "aadhaar card")
        self.seed_rule_plan()
        self.seed_task("t1", "Prepare Aadhaar replacement", status="completed")
        self.seed_approval("a1", "Submit replacement request", status="approved")

        res = self.client.get(f"/api/missions/{self.mission_id}/orchestrator")
        self.assertEqual(res.status_code, 200)
        stage = self.lifecycle_stage()
        self.assertEqual(
            stage,
            "OUTCOME_VERIFICATION",
            "tasks completed must not skip to RECOVERY_COMPLETED",
        )

        res = self.client.post(
            f"/api/missions/{self.mission_id}/lifecycle",
            json={"target_stage": "RECOVERY_COMPLETED"},
        )
        self.assertEqual(res.status_code, 409)
        self.assertIn("no verified outcomes", res.json()["detail"])
        self.assertEqual(self.lifecycle_stage(), "OUTCOME_VERIFICATION")

        # With a human-confirmed claim the gate opens.
        self.seed_evidence()
        self.seed_confirmed_claim()
        res = self.client.post(
            f"/api/missions/{self.mission_id}/lifecycle",
            json={"target_stage": "RECOVERY_COMPLETED", "reason": "verified"},
        )
        self.assertEqual(res.status_code, 200, res.text)
        self.assertEqual(self.lifecycle_stage(), "RECOVERY_COMPLETED")

    def test_pending_approval_blocks_completion(self):
        self.seed_fact("disaster_type", "flood")
        self.seed_fact("damaged_documents", "aadhaar card")
        self.seed_rule_plan()
        self.seed_task("t1", "Prepare Aadhaar replacement", status="completed")
        self.seed_approval("a1", "Submit replacement request", status="pending")
        self.seed_evidence()
        self.seed_confirmed_claim()

        self.client.get(f"/api/missions/{self.mission_id}/orchestrator")
        res = self.client.post(
            f"/api/missions/{self.mission_id}/lifecycle",
            json={"target_stage": "RECOVERY_COMPLETED"},
        )
        self.assertEqual(res.status_code, 409)
        self.assertIn("pending", res.json()["detail"])


class EventAuditTests(OrchestratorTestBase):
    def test_mission_created_event_recorded(self):
        events = self.event_types()
        self.assertIn("mission_created", events)

    def test_duplicate_events_are_deduped(self):
        with self.raw_db() as conn:
            first = orchestrator.record_event(
                conn,
                self.mission_id,
                "evidence_uploaded",
                "api",
                {"evidence_id": "ev-1"},
                dedupe_key="ev-1",
            )
            second = orchestrator.record_event(
                conn,
                self.mission_id,
                "evidence_uploaded",
                "api",
                {"evidence_id": "ev-1"},
                dedupe_key="ev-1",
            )
            conn.commit()
            count = conn.execute(
                """
                SELECT COUNT(*) AS c FROM mission_events
                WHERE mission_id = ? AND event_type = 'evidence_uploaded'
                """,
                (self.mission_id,),
            ).fetchone()["c"]

        self.assertTrue(first["created"])
        self.assertFalse(second["created"])
        self.assertEqual(count, 1)

    def test_event_update_is_blocked_by_trigger(self):
        with self.raw_db() as conn:
            row = conn.execute(
                "SELECT id FROM mission_events LIMIT 1"
            ).fetchone()
            self.assertIsNotNone(row)
            with self.assertRaises(sqlite3.Error):
                conn.execute(
                    "UPDATE mission_events SET source = 'tampered' WHERE id = ?",
                    (row["id"],),
                )

    def test_event_delete_is_blocked_by_trigger(self):
        with self.raw_db() as conn:
            row = conn.execute(
                "SELECT id FROM mission_events LIMIT 1"
            ).fetchone()
            self.assertIsNotNone(row)
            with self.assertRaises(sqlite3.Error):
                conn.execute(
                    "DELETE FROM mission_events WHERE id = ?", (row["id"],)
                )

    def test_event_payload_is_redacted(self):
        with self.raw_db() as conn:
            orchestrator.record_event(
                conn,
                self.mission_id,
                "household_information_updated",
                "voice_operator",
                {"aadhaar": "123456789012", "note": "stated by household"},
            )
            conn.commit()
            row = conn.execute(
                """
                SELECT payload_json FROM mission_events
                WHERE event_type = 'household_information_updated'
                """
            ).fetchone()

        payload = row["payload_json"]
        self.assertNotIn("123456789012", payload)
        self.assertIn("[REDACTED]", payload)

    def test_events_are_mission_scoped(self):
        other = self.client.post(
            "/api/missions",
            json={"title": "Other mission", "description": "Second household."},
        )
        other_id = other.json()["mission"]["id"]

        res = self.client.get(f"/api/missions/{other_id}/events")
        types = [event["event_type"] for event in res.json()["events"]]
        self.assertEqual(types, ["mission_created"])

        res = self.client.get(f"/api/missions/{self.mission_id}/events")
        for event in res.json()["events"]:
            self.assertEqual(event["mission_id"], self.mission_id)


class CentralOrchestrationTests(OrchestratorTestBase):
    def test_overview_returns_unified_context(self):
        self.seed_fact("disaster_type", "flood")
        self.seed_task("t1", "Upload insurance policy", approval_required=1)
        self.seed_approval("a1", "File insurance claim")

        res = self.client.get(f"/api/missions/{self.mission_id}/orchestrator")
        self.assertEqual(res.status_code, 200)
        body = res.json()

        self.assertEqual(body["mission"]["id"], self.mission_id)
        self.assertIn("lifecycle", body)
        self.assertIn("decision", body)
        self.assertIn("priorities", body)
        self.assertIn("recent_events", body)
        self.assertEqual(len(body["lifecycle"]["stages"]), 10)
        self.assertEqual(body["pending_approvals"][0]["id"], "a1")
        self.assertEqual(body["priorities"]["tasks"][0]["id"], "t1")

    def test_decision_never_fabricates_facts(self):
        res = self.client.get(f"/api/missions/{self.mission_id}/next-action")
        self.assertEqual(res.status_code, 200)
        decision = res.json()

        # Nothing recorded yet: no facts, no evidence may be invented.
        self.assertEqual(decision["supporting_facts"], [])
        self.assertEqual(decision["evidence_references"], [])
        self.assertEqual(decision["verified_outcomes_count"], 0)
        self.assertTrue(decision["recommended_action"])
        self.assertIn(
            decision["recommended_action"]["type"],
            {
                "safety_guidance",
                "review_approval",
                "unblock_task",
                "request_approval",
                "work_task",
                "collect_evidence",
                "ask_household",
                "generate_plan",
                "verify_outcomes",
                "gather_information",
            },
        )
        self.assertTrue(decision["missing_information"])
        self.assertIn("notice", decision)

    def test_decision_reports_pending_approval(self):
        self.seed_task("t1", "Submit replacement request", approval_required=1)
        self.seed_approval("a1", "Submit replacement request")

        res = self.client.get(f"/api/missions/{self.mission_id}/next-action")
        decision = res.json()
        self.assertEqual(decision["recommended_action"]["type"], "review_approval")
        self.assertTrue(decision["requires_human_approval"])
        self.assertEqual(decision["confidence"], "high")
        self.assertEqual(decision["pending_approvals"][0]["id"], "a1")

    def test_decision_safety_outranks_pending_approval(self):
        self.seed_fact("household_safety", "unsafe — water still rising")
        self.seed_approval("a1", "Submit replacement request")

        res = self.client.get(f"/api/missions/{self.mission_id}/next-action")
        decision = res.json()
        self.assertTrue(decision["emergency_mode"])
        self.assertEqual(decision["recommended_action"]["type"], "safety_guidance")
        self.assertEqual(decision["confidence"], "high")
        # The safety fact itself is the supporting evidence, from the DB only.
        self.assertEqual(decision["supporting_facts"][0]["key"], "household_safety")

    def test_decision_detects_blocked_tasks(self):
        self.seed_task("t1", "Gather proof of address")
        self.seed_task(
            "t2",
            "Submit Aadhaar replacement form",
            depends_on=["t1"],
            approval_required=1,
        )

        res = self.client.get(f"/api/missions/{self.mission_id}/next-action")
        decision = res.json()
        blocked_ids = [item["id"] for item in decision["blocked_tasks"]]
        self.assertIn("t2", blocked_ids)

        res = self.client.get(
            f"/api/missions/{self.mission_id}/task-priorities"
        )
        body = res.json()
        by_id = {task["id"]: task for task in body["tasks"]}
        self.assertTrue(by_id["t2"]["blocked"])
        self.assertFalse(by_id["t1"]["blocked"])

    def test_decision_requests_approval_for_ready_task(self):
        self.seed_task("t1", "Submit Aadhaar replacement form", approval_required=1)

        res = self.client.get(f"/api/missions/{self.mission_id}/next-action")
        decision = res.json()
        self.assertEqual(decision["recommended_action"]["type"], "request_approval")
        self.assertTrue(decision["requires_human_approval"])

    def test_decision_includes_evidence_references_from_db(self):
        self.seed_fact("damaged_documents", "aadhaar card")
        self.seed_evidence(filename="aadhaar.jpg")

        res = self.client.get(f"/api/missions/{self.mission_id}/next-action")
        decision = res.json()
        refs = decision["evidence_references"]
        self.assertTrue(refs)
        self.assertEqual(refs[0]["evidence_id"], "ev-seed-1")
        self.assertEqual(refs[0]["verification_status"], "unverified")


class PriorityEngineTests(OrchestratorTestBase):
    def test_safety_task_outranks_identity_task(self):
        tasks = [
            {"id": "a", "title": "Upload insurance policy", "status": "pending",
             "depends_on": [], "order_index": 1, "created_at": "2"},
            {"id": "b", "title": "Arrange safe shelter for the family",
             "status": "pending", "depends_on": [], "order_index": 2,
             "created_at": "1"},
        ]
        ranked = orchestrator.prioritize_tasks(tasks)
        self.assertEqual(ranked[0]["task"]["id"], "b")
        self.assertEqual(ranked[0]["category"], "safety")
        self.assertEqual(ranked[1]["category"], "insurance_documentation")

    def test_emergency_mode_bumps_safety_score(self):
        task = [{"id": "a", "title": "Ensure safe shelter", "status": "pending",
                 "depends_on": [], "order_index": 1, "created_at": "1"}]
        normal = orchestrator.prioritize_tasks(task, emergency_mode=False)[0]
        emergency = orchestrator.prioritize_tasks(task, emergency_mode=True)[0]
        self.assertGreater(emergency["score"], normal["score"])
        self.assertTrue(emergency["emergency"])

    def test_blocked_task_ranks_below_ready_task(self):
        tasks = [
            {"id": "a", "title": "Submit Aadhaar replacement form",
             "status": "pending", "depends_on": ["b"], "order_index": 1,
             "created_at": "1"},
            {"id": "b", "title": "Collect Aadhaar card photocopy",
             "status": "pending", "depends_on": [], "order_index": 2,
             "created_at": "2"},
        ]
        ranked = orchestrator.prioritize_tasks(tasks)
        self.assertFalse(ranked[0]["blocked"])
        self.assertTrue(ranked[1]["blocked"])

    def test_completed_tasks_sink_to_bottom(self):
        tasks = [
            {"id": "a", "title": "Arrange safe shelter", "status": "completed",
             "depends_on": [], "order_index": 1, "created_at": "1"},
            {"id": "b", "title": "Administrative follow-up", "status": "pending",
             "depends_on": [], "order_index": 2, "created_at": "2"},
        ]
        ranked = orchestrator.prioritize_tasks(tasks)
        self.assertEqual(ranked[0]["task"]["id"], "b")
        self.assertTrue(ranked[1]["completed"])

    def test_categories_stay_within_known_set(self):
        known = {category for category, _k, _s in orchestrator.CATEGORY_RULES}
        known.add(orchestrator.DEFAULT_CATEGORY)
        for title in (
            "random unrelated task",
            "File insurance claim",
            "Apply for government relief scheme",
            "Repair the house roof",
            "Bank account reactivation",
        ):
            category, score = orchestrator.categorize_task(title)
            self.assertIn(category, known)
            self.assertIsInstance(score, int)

    def test_emergency_detection_from_facts(self):
        emergency, fact = orchestrator.detect_emergency(
            [{"fact_key": "household_safety", "fact_value": "unsafe"}]
        )
        self.assertTrue(emergency)
        self.assertEqual(fact["fact_key"], "household_safety")

        emergency, fact = orchestrator.detect_emergency(
            [{"fact_key": "household_safety", "fact_value": "safe"}]
        )
        self.assertFalse(emergency)
        self.assertIsNone(fact)


class ApprovalEnforcementTests(OrchestratorTestBase):
    def test_completing_approval_task_without_approval_is_rejected(self):
        self.seed_task("t1", "Submit replacement request", approval_required=1)
        res = self.client.patch(
            f"/api/missions/{self.mission_id}/tasks/t1",
            json={"status": "completed"},
        )
        self.assertEqual(res.status_code, 409)
        self.assertIn("approval", res.json()["detail"].lower())

        with self.raw_db() as conn:
            row = conn.execute(
                "SELECT status FROM recovery_tasks WHERE id = 't1'"
            ).fetchone()
        self.assertEqual(row["status"], "pending")

    def test_completing_with_granted_approval_records_authorized_action(self):
        self.seed_task("t1", "Submit replacement request", approval_required=1)
        self.seed_approval(
            "a1", "Submit replacement request", status="approved", task_id="t1"
        )
        res = self.client.patch(
            f"/api/missions/{self.mission_id}/tasks/t1",
            json={"status": "completed"},
        )
        self.assertEqual(res.status_code, 200, res.text)
        self.assertEqual(res.json()["task"]["status"], "completed")

        events = self.event_types()
        self.assertIn("task_updated", events)
        self.assertIn("authorized_action_performed", events)

    def test_completing_plain_task_records_task_updated(self):
        self.seed_task("t1", "Gather proof of address")
        res = self.client.patch(
            f"/api/missions/{self.mission_id}/tasks/t1",
            json={"status": "completed"},
        )
        self.assertEqual(res.status_code, 200)
        events = self.event_types()
        self.assertIn("task_updated", events)
        self.assertNotIn("authorized_action_performed", events)

    def test_invalid_task_status_rejected(self):
        self.seed_task("t1", "Gather proof of address")
        res = self.client.patch(
            f"/api/missions/{self.mission_id}/tasks/t1",
            json={"status": "obliterated"},
        )
        self.assertEqual(res.status_code, 422)

    def test_task_from_other_mission_is_rejected(self):
        other = self.client.post(
            "/api/missions",
            json={"title": "Other mission", "description": "Second household."},
        )
        other_id = other.json()["mission"]["id"]
        res = self.client.patch(
            f"/api/missions/{other_id}/tasks/t1",
            json={"status": "completed"},
        )
        self.assertEqual(res.status_code, 404)


class EvidenceLifecycleHookTests(OrchestratorTestBase):
    def test_evidence_upload_records_event_and_advances_lifecycle(self):
        self.seed_fact("disaster_type", "flood")

        png = b"\x89PNG\r\n\x1a\n" + b"0" * 16
        res = self.client.post(
            f"/api/missions/{self.mission_id}/evidence",
            files={"file": ("photo.png", png, "image/png")},
        )
        self.assertEqual(res.status_code, 201, res.text)

        events = self.event_types()
        self.assertIn("evidence_uploaded", events)
        # flood fact + upload: assessment and collection recorded, no plan yet.
        self.assertEqual(self.lifecycle_stage(), "DOCUMENT_IDENTIFICATION")

    def test_plan_generation_records_event_once(self):
        res = self.client.post(f"/api/missions/{self.mission_id}/plan")
        self.assertEqual(res.status_code, 200)
        res = self.client.post(f"/api/missions/{self.mission_id}/plan")
        self.assertEqual(res.status_code, 200)

        with self.raw_db() as conn:
            count = conn.execute(
                """
                SELECT COUNT(*) AS c FROM mission_events
                WHERE mission_id = ? AND event_type = 'recovery_plan_generated'
                """,
                (self.mission_id,),
            ).fetchone()["c"]
        self.assertEqual(count, 1)

    def test_approval_events_recorded(self):
        with self.raw_db() as conn:
            conn.execute(
                "INSERT INTO ai_recovery_plans (mission_id, model, plan_json, created_at) "
                "VALUES (?, ?, ?, ?)",
                (self.mission_id, "sarvam-pro", "{}", _utc_now()),
            )
            conn.commit()

        res = self.client.post(
            f"/api/missions/{self.mission_id}/approvals",
            json={
                "action": "Submit replacement request",
                "details": "documents ready",
            },
        )
        self.assertEqual(res.status_code, 201)
        approval_id = res.json()["approval"]["id"]

        res = self.client.post(
            f"/api/missions/{self.mission_id}/approvals/{approval_id}/decision",
            json={"decision": "approved"},
        )
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["execution"], "NOT_EXECUTED")

        events = self.event_types()
        self.assertIn("approval_requested", events)
        self.assertIn("approval_granted", events)


class MissionIsolationTests(OrchestratorTestBase):
    def test_context_and_events_do_not_cross_missions(self):
        other = self.client.post(
            "/api/missions",
            json={"title": "Other mission", "description": "Second household."},
        )
        other_id = other.json()["mission"]["id"]

        self.seed_task("t1", "Mission one unique task")
        with self.raw_db() as conn:
            conn.execute(
                """
                INSERT INTO recovery_tasks
                (id, mission_id, title, detail, source, status, created_at,
                 approval_required, depends_on, order_index, updated_at)
                VALUES (?, ?, ?, '', 'test', 'pending', ?, 0, '[]', 1, ?)
                """,
                ("t2", other_id, "Mission two unique task", _utc_now(), _utc_now()),
            )
            conn.commit()

        res = self.client.get(f"/api/missions/{self.mission_id}/orchestrator")
        body = res.json()
        titles = [task["title"] for task in body["priorities"]["tasks"]]
        self.assertIn("Mission one unique task", titles)
        self.assertNotIn("Mission two unique task", titles)
        self.assertEqual(body["mission"]["id"], self.mission_id)

        events = self.client.get(
            f"/api/missions/{self.mission_id}/events"
        ).json()["events"]
        for event in events:
            self.assertEqual(event["mission_id"], self.mission_id)


class VoiceOrchestrationIntegrationTests(VoiceTestBase):
    def event_types(self):
        res = self.client.get(f"/api/missions/{self.mission_id}/events")
        self.assertEqual(res.status_code, 200)
        return [event["event_type"] for event in res.json()["events"]]

    def lifecycle_stage(self):
        with self.raw_db() as conn:
            row = conn.execute(
                "SELECT lifecycle_stage FROM missions WHERE id = ?",
                (self.mission_id,),
            ).fetchone()
        return row["lifecycle_stage"]

    @staticmethod
    def _seed_llm(side_effects):
        return AsyncMock(side_effect=side_effects)

    @staticmethod
    def _fake_stream(*_args, **_kwargs):
        async def generator():
            yield b"ID3-fake-audio"

        return generator()

    def _run_turns(self, llm, session_id, turns):
        """Run a sequence of (transcript, client_turn_id) turns with mocks."""
        with patch.object(
            voice_service, "run_voice_llm", llm
        ), patch.object(voice_router, "stream_turn_audio", self._fake_stream):
            parsed = []
            for transcript, turn_id in turns:
                res = self.post_turn(session_id, transcript, turn_id)
                self.assertEqual(res.status_code, 200, res.text)
                parsed.append(self.parse_events(res))
        return parsed

    def _tool_result(self, turn_id):
        with self.raw_db() as conn:
            row = conn.execute(
                "SELECT tool_name, tool_result, tool_status FROM voice_turns "
                "WHERE client_turn_id = ?",
                (turn_id,),
            ).fetchone()
        return row

    def test_voice_reads_recovery_status(self):
        session = self.open_session()
        llm = self._seed_llm(
            [
                {
                    "reply": "मिशन की स्थिति बता रहा हूँ।",
                    "tool": {"name": "read_recovery_status", "args": {}},
                },
                {"reply": "अभी आपदा रिपोर्ट चरण में है।", "tool": None},
            ]
        )
        events = self._run_turns(
            llm, session["id"], [("mission ki sthiti batao", "orch-voice-01")]
        )
        self.assertEqual(events[0][0]["tool"]["status"], "executed")

        row = self._tool_result("orch-voice-01")
        result = json.loads(row["tool_result"])
        self.assertEqual(result["lifecycle_stage"], "DISASTER_REPORTED")
        self.assertIn("progress", result)
        self.assertIn("notice", result)

    def test_voice_recommends_next_action(self):
        session = self.open_session()
        llm = self._seed_llm(
            [
                {
                    "reply": "अगला कदम बता रहा हूँ।",
                    "tool": {"name": "recommend_next_action", "args": {}},
                },
                {"reply": "पहले घर की जानकारी पूरी करनी होगी।", "tool": None},
            ]
        )
        events = self._run_turns(
            llm, session["id"], [("agla kya karna hoga", "orch-voice-02")]
        )
        self.assertEqual(events[0][0]["tool"]["status"], "executed")

        row = self._tool_result("orch-voice-02")
        result = json.loads(row["tool_result"])
        self.assertIn("recommended_action", result)
        self.assertIn("reason", result)
        self.assertIn("requires_human_approval", result)

    def test_voice_lists_pending_tasks_and_missing_evidence(self):
        session = self.open_session()
        llm = self._seed_llm(
            [
                {
                    "reply": "लंबित काम बता रहा हूँ।",
                    "tool": {"name": "list_pending_tasks", "args": {}},
                },
                {"reply": "एक काम लंबित है।", "tool": None},
                {
                    "reply": "कागज़ात बता रहा हूँ।",
                    "tool": {"name": "explain_missing_evidence", "args": {}},
                },
                {"reply": "आधार कार्ड का सबूत अभी नहीं मिला।", "tool": None},
            ]
        )
        self._run_turns(
            llm,
            session["id"],
            [
                ("pending kaam batao", "orch-voice-03"),
                ("kya kya documents missing hain", "orch-voice-04"),
            ],
        )

        row3 = self._tool_result("orch-voice-03")
        self.assertEqual(row3["tool_name"], "list_pending_tasks")
        result3 = json.loads(row3["tool_result"])
        self.assertIn("tasks", result3)
        self.assertIn("emergency_mode", result3)

        row4 = self._tool_result("orch-voice-04")
        self.assertEqual(row4["tool_name"], "explain_missing_evidence")
        result4 = json.loads(row4["tool_result"])
        self.assertIn("missing", result4)
        self.assertIn("missing_count", result4)

    def test_voice_duplicate_task_is_not_recreated(self):
        session = self.open_session()
        tool_call = {
            "name": "create_recovery_task",
            "args": {
                "title": "Prepare Aadhaar replacement documents",
                "detail": "Gather proof of address.",
                "approval_required": False,
                "depends_on": [],
            },
        }
        llm = self._seed_llm(
            [
                {"reply": "काम जोड़ रहा हूँ।", "tool": tool_call},
                {"reply": "काम जोड़ दिया।", "tool": None},
                {"reply": "फिर से जोड़ रहा हूँ।", "tool": tool_call},
                {"reply": "पहले से मौजूद है।", "tool": None},
            ]
        )
        self._run_turns(
            llm,
            session["id"],
            [
                ("aadhaar task bana do", "orch-voice-05"),
                ("phir se wahi task bana do", "orch-voice-06"),
            ],
        )

        with self.raw_db() as conn:
            count = conn.execute(
                "SELECT COUNT(*) AS c FROM recovery_tasks WHERE mission_id = ?",
                (self.mission_id,),
            ).fetchone()["c"]
        self.assertEqual(count, 1)

        events = self.event_types()
        self.assertIn("task_created", events)
        with self.raw_db() as conn:
            task_events = conn.execute(
                """
                SELECT COUNT(*) AS c FROM mission_events
                WHERE mission_id = ? AND event_type = 'task_created'
                """,
                (self.mission_id,),
            ).fetchone()["c"]
        self.assertEqual(task_events, 1)

    def test_voice_turn_records_household_information_event(self):
        session = self.open_session()
        llm = self._seed_llm(
            [
                {
                    "reply": "बाढ़ की जानकारी याद रख रहा हूँ।",
                    "tool": None,
                }
            ]
        )
        events = self._run_turns(
            llm,
            session["id"],
            [("baadh se mera aadhaar card doob gaya", "orch-voice-07")],
        )
        self.assertTrue(events[0][0]["memory"]["recorded_facts"])

        with self.raw_db() as conn:
            count = conn.execute(
                """
                SELECT COUNT(*) AS c FROM mission_events
                WHERE mission_id = ? AND event_type = 'household_information_updated'
                """,
                (self.mission_id,),
            ).fetchone()["c"]
        self.assertGreaterEqual(count, 1)

        # Lifecycle moved forward automatically from the recorded facts:
        # flood + damaged document recorded, but no plan yet.
        stage = self.lifecycle_stage()
        self.assertIn(
            stage,
            {
                "HOUSEHOLD_ASSESSMENT",
                "EVIDENCE_COLLECTION",
                "DOCUMENT_IDENTIFICATION",
            },
        )
        self.assertNotEqual(stage, "DISASTER_REPORTED")


if __name__ == "__main__":
    unittest.main()
