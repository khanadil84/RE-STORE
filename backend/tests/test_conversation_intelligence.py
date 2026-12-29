import json
import sqlite3
import tempfile
import unittest
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.app import main as app_main
from backend.app.core import database
from backend.app.services import conversation_memory as memory
from backend.app.services import autonomous_recovery_planner as planner


class ConversationMemoryUnitTests(unittest.TestCase):
    def test_merge_provenance_prefers_stronger_claim(self):
        self.assertEqual(
            memory.merge_provenance(memory.PROVENANCE_AI_INFERRED, memory.PROVENANCE_USER_STATED),
            memory.PROVENANCE_USER_STATED,
        )
        self.assertEqual(
            memory.merge_provenance(memory.PROVENANCE_USER_STATED, memory.PROVENANCE_AI_INFERRED),
            memory.PROVENANCE_USER_STATED,
        )
        self.assertEqual(
            memory.merge_provenance(memory.PROVENANCE_UNKNOWN, memory.PROVENANCE_UNKNOWN),
            memory.PROVENANCE_UNKNOWN,
        )
        self.assertEqual(
            memory.merge_provenance(None, memory.PROVENANCE_UNKNOWN),
            memory.PROVENANCE_UNKNOWN,
        )

    def test_resolve_provenance_blocks_ai_self_certification(self):
        self.assertEqual(
            memory.resolve_provenance(memory.PROVENANCE_EVIDENCE_SUPPORTED),
            memory.PROVENANCE_AI_INFERRED,
        )
        self.assertEqual(
            memory.resolve_provenance(
                memory.PROVENANCE_EVIDENCE_SUPPORTED,
                source="assistant",
                evidence_ids={"ev-1"},
            ),
            memory.PROVENANCE_AI_INFERRED,
        )
        self.assertEqual(
            memory.resolve_provenance(
                memory.PROVENANCE_EVIDENCE_SUPPORTED,
                source="evidence",
                evidence_ids={"ev-1"},
            ),
            memory.PROVENANCE_EVIDENCE_SUPPORTED,
        )
        self.assertEqual(
            memory.resolve_provenance(
                memory.PROVENANCE_EVIDENCE_SUPPORTED,
                source="evidence",
                evidence_ids=set(),
            ),
            memory.PROVENANCE_AI_INFERRED,
        )

    def test_resolve_user_stated_requires_transcript_evidence(self):
        self.assertEqual(
            memory.resolve_provenance(memory.PROVENANCE_USER_STATED, transcript=""),
            memory.PROVENANCE_AI_INFERRED,
        )
        self.assertEqual(
            memory.resolve_provenance(
                memory.PROVENANCE_USER_STATED,
                transcript="mera ration card doob gaya",
            ),
            memory.PROVENANCE_USER_STATED,
        )
        self.assertEqual(
            memory.resolve_provenance("made_up_provenance"),
            memory.PROVENANCE_AI_INFERRED,
        )

    def test_detect_language_switches_between_hindi_english_hinglish(self):
        self.assertEqual(memory.detect_language("बाढ़ में घर डूब गया"), memory.LANGUAGE_HI)
        self.assertEqual(
            memory.detect_language("the flood destroyed my house"),
            memory.LANGUAGE_EN,
        )
        self.assertEqual(
            memory.detect_language("बाढ़ se ghar doob gaya"),
            memory.LANGUAGE_HINGLISH,
        )
        self.assertEqual(memory.detect_language("   "), memory.LANGUAGE_UNKNOWN)

    def test_detect_language_recognizes_romanized_hinglish(self):
        self.assertEqual(
            memory.detect_language("mera ghar doob gaya hai"), memory.LANGUAGE_HINGLISH
        )
        self.assertEqual(
            memory.detect_language("kya aapki madad kar sakte hain"),
            memory.LANGUAGE_HINGLISH,
        )
        # Plain English must stay English.
        self.assertEqual(
            memory.detect_language("my house is underwater"), memory.LANGUAGE_EN
        )
        self.assertEqual(memory.detect_language("hello there"), memory.LANGUAGE_EN)

    def test_language_matches_rules(self):
        self.assertTrue(memory.language_matches(memory.LANGUAGE_HI, memory.LANGUAGE_UNKNOWN))
        self.assertTrue(memory.language_matches(memory.LANGUAGE_UNKNOWN, memory.LANGUAGE_HI))
        self.assertTrue(
            memory.language_matches(memory.LANGUAGE_HINGLISH, memory.LANGUAGE_HI)
        )
        self.assertTrue(
            memory.language_matches(memory.LANGUAGE_HI, memory.LANGUAGE_HINGLISH)
        )
        self.assertTrue(
            memory.language_matches(memory.LANGUAGE_EN, memory.LANGUAGE_HINGLISH)
        )
        self.assertFalse(memory.language_matches(memory.LANGUAGE_EN, memory.LANGUAGE_HI))
        self.assertFalse(
            memory.language_matches(memory.LANGUAGE_HI, memory.LANGUAGE_EN)
        )
        self.assertTrue(memory.language_matches(memory.LANGUAGE_EN, memory.LANGUAGE_EN))
        self.assertTrue(memory.language_matches(memory.LANGUAGE_HI, memory.LANGUAGE_HI))

    def test_language_label_names(self):
        self.assertEqual(memory.language_label(memory.LANGUAGE_HI), "Hindi")
        self.assertEqual(memory.language_label(memory.LANGUAGE_EN), "English")
        self.assertIn("Hinglish", memory.language_label(memory.LANGUAGE_HINGLISH))

    def test_pick_tts_language_follows_reply_script(self):
        from backend.app.services import voice_service

        self.assertEqual(
            voice_service.pick_tts_language("नमस्ते, मैं आपकी मदद करूँगा।", "en-IN"),
            "hi-IN",
        )
        self.assertEqual(
            voice_service.pick_tts_language("Hello, how can I help you?", "hi-IN"),
            "en-IN",
        )
        # Devanagari-heavy mixed reply stays Hindi even on an English session.
        self.assertEqual(
            voice_service.pick_tts_language(
                "Gmail में आधार कार्ड की photo है।", "en-IN"
            ),
            "hi-IN",
        )
        # No letters at all: fall back to the session language.
        self.assertEqual(voice_service.pick_tts_language("100%", "en-IN"), "en-IN")
        self.assertEqual(voice_service.pick_tts_language("", "auto"), "hi-IN")

    def test_assess_transcript_clarity_flags_uncertain_input(self):
        self.assertEqual(
            memory.assess_transcript_clarity("")["clarity"],
            memory.CLARITY_UNCERTAIN,
        )
        self.assertEqual(
            memory.assess_transcript_clarity("ab")["clarity"],
            memory.CLARITY_UNCERTAIN,
        )
        self.assertEqual(
            memory.assess_transcript_clarity("??##$$%%")["clarity"],
            memory.CLARITY_UNCERTAIN,
        )
        self.assertEqual(
            memory.assess_transcript_clarity("ghar doob gaya")["clarity"],
            memory.CLARITY_CLEAR,
        )

    def test_assess_transcript_clarity_flags_gibberish(self):
        # Well-formed but meaningless STT output (e.g. reversed audio) must
        # not be treated as confirmed speech.
        gibberish = "ही हस द डंब्रो। आईक बूदर हगारी में ब्रब। ए समन।"
        result = memory.assess_transcript_clarity(gibberish)
        self.assertEqual(result["clarity"], memory.CLARITY_UNCERTAIN)
        self.assertEqual(result["reason"], "unrecognized_content")

    def test_assess_transcript_clarity_accepts_ordinary_speech(self):
        for text in (
            "बाढ़ में घर डूब गया",
            "my house is flooded",
            "mera aadhaar card gayab ho gaya",
        ):
            self.assertEqual(
                memory.assess_transcript_clarity(text)["clarity"],
                memory.CLARITY_CLEAR,
                text,
            )

    def test_short_acknowledgements_are_clear_confirmed_speech(self):
        # "हाँ"/"जी"/"अच्छा" carry fewer than three letters or are missing from
        # the recognition vocabulary, yet they are real answers.
        for text in ("हाँ", "जी", "अच्छा", "ठीक है", "हाँ।", "ok", "Yes"):
            result = memory.assess_transcript_clarity(text)
            self.assertEqual(result["clarity"], memory.CLARITY_CLEAR, text)
            self.assertEqual(result["reason"], "ack", text)

    def test_ack_whitelist_is_exact_match_and_does_not_mask_gibberish(self):
        self.assertEqual(
            memory.assess_transcript_clarity("ab")["clarity"],
            memory.CLARITY_UNCERTAIN,
        )
        self.assertEqual(
            memory.assess_transcript_clarity("??##$$%%")["clarity"],
            memory.CLARITY_UNCERTAIN,
        )
        gibberish = "ही हस द डंब्रो। आईक बूदर हगारी में ब्रब।"
        self.assertEqual(
            memory.assess_transcript_clarity(gibberish)["clarity"],
            memory.CLARITY_UNCERTAIN,
        )


class DuplicateQuestionGuardTests(unittest.TestCase):
    def test_question_on_answered_topic_is_removed(self):
        reply = "Which documents were damaged? Aap kahan reh rahe hain?"
        filtered, removed, dropped = memory.filter_duplicate_questions(
            reply, {"damaged_documents"}
        )
        self.assertTrue(removed)
        self.assertNotIn("Which documents", filtered)
        self.assertIn("Aap kahan reh rahe hain?", filtered)
        self.assertEqual(len(dropped), 1)

    def test_question_on_open_topic_is_kept(self):
        reply = "Are you safe right now?"
        filtered, removed, dropped = memory.filter_duplicate_questions(
            reply, {"damaged_documents"}
        )
        self.assertFalse(removed)
        self.assertEqual(filtered, reply)
        self.assertEqual(dropped, [])

    def test_everything_removed_falls_back_to_hindi_acknowledgement(self):
        reply = "Which documents were damaged?"
        filtered, removed, _ = memory.filter_duplicate_questions(
            reply, {"damaged_documents"}
        )
        self.assertTrue(removed)
        self.assertNotIn("Which documents", filtered)
        self.assertTrue(filtered.strip())

    def test_non_question_sentences_are_never_removed(self):
        reply = "Main aapki madad karunga. Which documents were damaged?"
        filtered, removed, _ = memory.filter_duplicate_questions(
            reply, {"damaged_documents"}
        )
        self.assertTrue(removed)
        self.assertIn("Main aapki madad karunga.", filtered)

    def test_no_answered_topics_means_no_change(self):
        reply = "Which documents were damaged?"
        filtered, removed, dropped = memory.filter_duplicate_questions(reply, set())
        self.assertFalse(removed)
        self.assertEqual(filtered, reply)
        self.assertEqual(dropped, [])

    def test_new_document_followup_is_kept_even_on_answered_topic(self):
        # Only the Aadhaar card was answered; a follow-up naming the ration
        # card is new information, not a duplicate question.
        reply = "Kya ration card bhi nasht hua?"
        filtered, removed, dropped = memory.filter_duplicate_questions(
            reply,
            {"damaged_documents"},
            answer_summaries={"damaged_documents": "Mera aadhaar card nasht hua"},
        )
        self.assertFalse(removed)
        self.assertEqual(filtered, reply)
        self.assertEqual(dropped, [])

    def test_same_document_reask_is_still_removed(self):
        reply = "Kya aadhaar card nasht hua?"
        filtered, removed, dropped = memory.filter_duplicate_questions(
            reply,
            {"damaged_documents"},
            answer_summaries={"damaged_documents": "Mera aadhaar card nasht hua"},
        )
        self.assertTrue(removed)
        self.assertNotIn("aadhaar", filtered)
        self.assertEqual(len(dropped), 1)

    def test_caller_supplied_fallback_is_used_when_everything_removed(self):
        reply = "Which documents were damaged?"
        filtered, removed, _ = memory.filter_duplicate_questions(
            reply, {"damaged_documents"}, fallback="Okay, noted. Next step."
        )
        self.assertTrue(removed)
        self.assertEqual(filtered, "Okay, noted. Next step.")


class ConversationPersistenceTests(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.test_db = Path(self.tmpdir.name) / "test_restore.db"

        @contextmanager
        def closing_connection():
            conn = sqlite3.connect(self.test_db, timeout=30)
            conn.row_factory = sqlite3.Row
            try:
                yield conn
            finally:
                conn.close()

        self.db_patcher = patch.object(database, "DB_PATH", self.test_db)
        self.conn_patcher = patch.object(
            database, "get_connection", closing_connection
        )
        self.db_patcher.start()
        self.conn_patcher.start()
        database.initialize_database()

        with closing_connection() as conn:
            conn.execute(
                "INSERT INTO missions (id, title, description, status, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    "mission-mem-1",
                    "Aadhaar flood mission",
                    "Flood damaged documents.",
                    "active",
                    datetime.now(timezone.utc).isoformat(),
                    datetime.now(timezone.utc).isoformat(),
                ),
            )
            conn.commit()
        self.mission_id = "mission-mem-1"

    def tearDown(self):
        self.conn_patcher.stop()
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

    def test_mark_topics_answered_and_next_missing_topics(self):
        with self.raw_db() as conn:
            answered = memory.mark_topics_answered(
                conn,
                self.mission_id,
                "Baadh se mera ration card aur aadhaar card doob gaya.",
                "turn-1",
            )
            conn.commit()
            self.assertIn("disaster_type", answered)
            self.assertIn("damaged_documents", answered)

            missing = memory.next_missing_topics(conn, self.mission_id)
            missing_names = [item["topic"] for item in missing]
            self.assertNotIn("disaster_type", missing_names)
            self.assertNotIn("damaged_documents", missing_names)
            self.assertIn("household_safety", missing_names)

    def test_record_fact_keeps_stronger_provenance(self):
        with self.raw_db() as conn:
            memory.record_fact(
                conn,
                self.mission_id,
                "disaster_type",
                "flood",
                provenance=memory.PROVENANCE_USER_STATED,
                source="user",
                source_ref="turn-1",
            )
            memory.record_fact(
                conn,
                self.mission_id,
                "disaster_type",
                "flood",
                provenance=memory.PROVENANCE_AI_INFERRED,
                source="assistant",
            )
            conn.commit()

            facts = memory.load_facts(conn, self.mission_id)
            disaster = [f for f in facts if f["fact_key"] == "disaster_type"]
            self.assertEqual(len(disaster), 1)
            self.assertEqual(disaster[0]["provenance"], memory.PROVENANCE_USER_STATED)

    def test_questions_asked_are_recorded_and_answered_later(self):
        with self.raw_db() as conn:
            asked = memory.record_questions_asked(
                conn,
                self.mission_id,
                "Are you safe right now?",
                "turn-1",
            )
            conn.commit()
            self.assertIn("household_safety", asked)

            summary = memory.summarize_memory(conn, self.mission_id)
            self.assertEqual(len(summary["open_questions"]), 1)

            memory.mark_topics_answered(
                conn,
                self.mission_id,
                "Haan hum safe hain, relief camp mein hain.",
                "turn-2",
            )
            conn.commit()

            summary = memory.summarize_memory(conn, self.mission_id)
            self.assertEqual(len(summary["answered_questions"]), 1)
            self.assertEqual(len(summary["open_questions"]), 0)

    def test_question_utterances_do_not_mark_topics_answered(self):
        with self.raw_db() as conn:
            asked_only = memory.mark_topics_answered(
                conn,
                self.mission_id,
                "क्या राशन कार्ड भी नष्ट हुआ?",
                "turn-q1",
            )
            conn.commit()
            self.assertEqual(asked_only, [])
            answered_rows = conn.execute(
                """
                SELECT COUNT(*) AS n FROM conversation_questions
                WHERE mission_id = ? AND status = 'answered'
                """,
                (self.mission_id,),
            ).fetchone()
            self.assertEqual(answered_rows["n"], 0)

            statement = memory.mark_topics_answered(
                conn,
                self.mission_id,
                "आधार कार्ड नष्ट हुआ",
                "turn-a1",
            )
            conn.commit()
            self.assertIn("damaged_documents", statement)

            # A question followed by its answer marks the topic from the
            # answer fragment only.
            mixed = memory.mark_topics_answered(
                conn,
                self.mission_id,
                "क्या घर सुरक्षित है? हाँ, हम सुरक्षित हैं",
                "turn-a2",
            )
            conn.commit()
            self.assertIn("household_safety", mixed)

    def test_answered_summaries_maps_answered_topics_only(self):
        with self.raw_db() as conn:
            memory.mark_topics_answered(
                conn,
                self.mission_id,
                "बाढ़ से आधार कार्ड नष्ट हुआ",
                "turn-s1",
            )
            memory.record_questions_asked(
                conn,
                self.mission_id,
                "Are you safe right now?",
                "turn-s2",
            )
            conn.commit()

            summaries = memory.answered_summaries(conn, self.mission_id)
            self.assertIn("disaster_type", summaries)
            self.assertIn("damaged_documents", summaries)
            self.assertIn("बाढ़", summaries["disaster_type"])
            self.assertNotIn("household_safety", summaries)


class AutonomousRecoveryPlannerTests(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.test_db = Path(self.tmpdir.name) / "test_restore.db"

        @contextmanager
        def closing_connection():
            conn = sqlite3.connect(self.test_db, timeout=30)
            conn.row_factory = sqlite3.Row
            try:
                yield conn
            finally:
                conn.close()

        self.db_patcher = patch.object(database, "DB_PATH", self.test_db)
        self.conn_patcher = patch.object(
            database, "get_connection", closing_connection
        )
        self.db_patcher.start()
        self.conn_patcher.start()
        database.initialize_database()

        now = datetime.now(timezone.utc).isoformat()
        with closing_connection() as conn:
            conn.execute(
                "INSERT INTO missions (id, title, description, status, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    "mission-plan-1",
                    "Aadhaar flood recovery",
                    "Household lost documents in flood.",
                    "active",
                    now,
                    now,
                ),
            )
            for key, value, provenance, source in [
                ("disaster_type", "flood", memory.PROVENANCE_USER_STATED, "user"),
                (
                    "household_safety",
                    "safe in relief camp",
                    memory.PROVENANCE_USER_STATED,
                    "user",
                ),
                (
                    "damaged_documents",
                    "aadhaar card, ration card",
                    memory.PROVENANCE_USER_STATED,
                    "user",
                ),
                (
                    "household_location",
                    "patna",
                    memory.PROVENANCE_AI_INFERRED,
                    "assistant",
                ),
            ]:
                memory.record_fact(
                    conn,
                    "mission-plan-1",
                    key,
                    value,
                    provenance=provenance,
                    source=source,
                )
            conn.commit()

    def tearDown(self):
        self.conn_patcher.stop()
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

    def test_plan_structure_is_conservative_and_not_executed(self):
        with self.raw_db() as conn:
            plan = planner.build_autonomous_recovery_plan(conn, "mission-plan-1")

        self.assertEqual(plan["plan_version"], planner.PLAN_VERSION)
        self.assertEqual(plan["planning_mode"], planner.PLANNING_MODE)

        self.assertTrue(plan["official_procedures_to_verify"])
        for entry in plan["official_procedures_to_verify"]:
            self.assertEqual(entry["status"], "TO_VERIFY")
            self.assertIs(entry["submitted"], False)

        self.assertFalse(planner.plan_contains_invented_procedure(plan))

        self.assertTrue(plan["recovery_tasks"])
        for task in plan["recovery_tasks"]:
            self.assertEqual(task["execution"], "NOT_EXECUTED")

        gated = [t for t in plan["recovery_tasks"] if t["approval_required"]]
        self.assertTrue(gated)
        self.assertIn("task_human_authorization", [t["id"] for t in gated])

        self.assertTrue(plan["human_approval_requirements"])
        self.assertTrue(plan["safety_guarantees"])
        self.assertTrue(plan["counts"]["tasks"] >= 7)

    def test_plan_contains_invented_procedure_detects_fabrication(self):
        self.assertTrue(
            planner.plan_contains_invented_procedure(
                {
                    "official_procedures_to_verify": [
                        {
                            "document": "aadhaar card",
                            "status": "VERIFIED",
                            "submitted": False,
                            "verification_step": "Visit uidai.gov.in",
                        }
                    ]
                }
            )
        )
        self.assertTrue(
            planner.plan_contains_invented_procedure(
                {
                    "official_procedures_to_verify": [
                        {
                            "document": "aadhaar card",
                            "status": "TO_VERIFY",
                            "submitted": False,
                            "verification_step": "See https://example.gov.in/form",
                        }
                    ]
                }
            )
        )
        self.assertTrue(
            planner.plan_contains_invented_procedure(
                {
                    "official_procedures_to_verify": [
                        {
                            "document": "aadhaar card",
                            "status": "TO_VERIFY",
                            "submitted": True,
                            "verification_step": "x",
                        }
                    ]
                }
            )
        )

    def test_save_and_load_roundtrip(self):
        with self.raw_db() as conn:
            plan = planner.build_autonomous_recovery_plan(conn, "mission-plan-1")
            planner.save_autonomous_recovery_plan(conn, "mission-plan-1", plan)
            loaded = planner.load_autonomous_recovery_plan(conn, "mission-plan-1")

        self.assertIsNotNone(loaded)
        self.assertEqual(loaded["plan_version"], plan["plan_version"])
        self.assertEqual(loaded["recovery_tasks"], plan["recovery_tasks"])

    def test_required_documents_mark_missing_evidence(self):
        facts = [
            {
                "fact_key": "damaged_documents",
                "fact_value": "aadhaar card",
                "provenance": memory.PROVENANCE_USER_STATED,
            }
        ]
        required = planner.build_required_documents(facts, [])
        self.assertTrue(required)
        self.assertEqual(required[0]["name"], "aadhaar card")
        self.assertEqual(required[0]["evidence_status"], "missing")
        self.assertEqual(required[0]["matching_evidence_ids"], [])


class ConversationIntelligenceApiTests(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmpdir.name)
        self.test_db = self.tmp_path / "test_restore.db"
        self.test_evidence_dir = self.tmp_path / "evidence"
        self.test_evidence_dir.mkdir(parents=True, exist_ok=True)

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
                "title": "Conversation intelligence mission",
                "description": "Aadhaar documents lost in flood.",
            },
        )
        self.assertEqual(mission_res.status_code, 201)
        self.mission_id = mission_res.json()["mission"]["id"]

        with closing_connection() as conn:
            for key, value, provenance, source in [
                ("disaster_type", "flood", memory.PROVENANCE_USER_STATED, "user"),
                (
                    "damaged_documents",
                    "aadhaar card",
                    memory.PROVENANCE_USER_STATED,
                    "user",
                ),
                (
                    "household_location",
                    "patna",
                    memory.PROVENANCE_AI_INFERRED,
                    "assistant",
                ),
            ]:
                memory.record_fact(
                    conn,
                    self.mission_id,
                    key,
                    value,
                    provenance=provenance,
                    source=source,
                )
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

    def test_autonomous_plan_builds_then_caches(self):
        first = self.client.post(f"/api/missions/{self.mission_id}/autonomous-plan")
        self.assertEqual(first.status_code, 200)
        body = first.json()
        self.assertFalse(body["cached"])
        plan = body["plan"]
        self.assertEqual(plan["planning_mode"], planner.PLANNING_MODE)
        self.assertFalse(planner.plan_contains_invented_procedure(plan))
        for task in plan["recovery_tasks"]:
            self.assertEqual(task["execution"], "NOT_EXECUTED")

        second = self.client.post(f"/api/missions/{self.mission_id}/autonomous-plan")
        self.assertEqual(second.status_code, 200)
        self.assertTrue(second.json()["cached"])

        fetched = self.client.get(f"/api/missions/{self.mission_id}/autonomous-plan")
        self.assertEqual(fetched.status_code, 200)
        self.assertEqual(fetched.json()["plan"]["plan_version"], planner.PLAN_VERSION)

    def test_autonomous_plan_get_is_404_without_plan(self):
        other = self.client.post(
            "/api/missions",
            json={"title": "No plan yet", "description": "Fresh mission."},
        )
        mission_id = other.json()["mission"]["id"]
        res = self.client.get(f"/api/missions/{mission_id}/autonomous-plan")
        self.assertEqual(res.status_code, 404)

    def test_recovery_tasks_endpoint_reports_empty_shape(self):
        res = self.client.get(f"/api/missions/{self.mission_id}/recovery-tasks")
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(body["count"], 0)
        self.assertEqual(body["summary"]["total"], 0)
        self.assertEqual(body["tasks"], [])

    def test_conversation_intelligence_payload(self):
        plan_res = self.client.post(f"/api/missions/{self.mission_id}/autonomous-plan")
        self.assertEqual(plan_res.status_code, 200)

        res = self.client.get(
            f"/api/missions/{self.mission_id}/conversation-intelligence"
        )
        self.assertEqual(res.status_code, 200)
        body = res.json()

        for section in (
            "memory",
            "questions",
            "recovery_tasks",
            "evidence",
            "approvals",
            "language",
            "recovery_plan",
        ):
            self.assertIn(section, body)

        self.assertEqual(body["memory"]["fact_count"], 3)
        provenances = {fact["provenance"] for fact in body["memory"]["facts"]}
        self.assertIn(memory.PROVENANCE_USER_STATED, provenances)
        self.assertIn(memory.PROVENANCE_AI_INFERRED, provenances)
        self.assertIn(memory.PROVENANCE_EVIDENCE_SUPPORTED, body["memory"]["provenance_legend"])

        self.assertTrue(body["questions"]["missing_topics"])

        self.assertTrue(body["recovery_plan"]["exists"])
        self.assertTrue(body["recovery_plan"]["tasks"])
        for task in body["recovery_plan"]["tasks"]:
            self.assertEqual(task["execution"], "NOT_EXECUTED")

        self.assertIn("Nothing in this payload has been submitted", body["notice"])

    def test_conversation_intelligence_404s_for_unknown_mission(self):
        res = self.client.get(
            "/api/missions/does-not-exist/conversation-intelligence"
        )
        self.assertEqual(res.status_code, 404)

    def test_approval_duplicate_is_detected_not_duplicated(self):
        payload = {
            "action": "Authorize document replacement request",
            "details": "Household authorizes preparing replacement paperwork.",
        }
        first = self.client.post(
            f"/api/missions/{self.mission_id}/approvals", json=payload
        )
        self.assertEqual(first.status_code, 201)
        self.assertFalse(first.json()["duplicate"])

        variant = {
            "action": "  authorize document replacement   REQUEST ",
            "details": "Household authorizes preparing replacement paperwork.",
        }
        second = self.client.post(
            f"/api/missions/{self.mission_id}/approvals", json=variant
        )
        self.assertEqual(second.status_code, 200)
        body = second.json()
        self.assertTrue(body["duplicate"])
        self.assertEqual(body["approval"]["id"], first.json()["approval"]["id"])

        with self.raw_db() as conn:
            count = conn.execute(
                "SELECT COUNT(*) AS c FROM approval_requests WHERE mission_id = ?",
                (self.mission_id,),
            ).fetchone()["c"]
        self.assertEqual(count, 1)

        different = self.client.post(
            f"/api/missions/{self.mission_id}/approvals",
            json={
                "action": "Authorize shelter transfer",
                "details": "Household asks to move to a different shelter.",
            },
        )
        self.assertEqual(different.status_code, 201)
        self.assertFalse(different.json()["duplicate"])

    def test_approval_links_to_existing_recovery_task_only(self):
        with self.raw_db() as conn:
            conn.execute(
                """
                INSERT INTO recovery_tasks
                (id, mission_id, title, detail, source, status, approval_required,
                 depends_on, order_index, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    "task-human-authorization",
                    self.mission_id,
                    "Human authorization gate",
                    "Confirm with the household before any submission.",
                    "autonomous_plan",
                    "pending",
                    1,
                    "[]",
                    6,
                    datetime.now(timezone.utc).isoformat(),
                    datetime.now(timezone.utc).isoformat(),
                ),
            )
            conn.commit()

        missing = self.client.post(
            f"/api/missions/{self.mission_id}/approvals",
            json={
                "action": "Authorize submission step",
                "details": "Household confirms the submission step.",
                "task_id": "task-does-not-exist",
            },
        )
        self.assertEqual(missing.status_code, 404)

        ok = self.client.post(
            f"/api/missions/{self.mission_id}/approvals",
            json={
                "action": "Authorize submission step",
                "details": "Household confirms the submission step.",
                "task_id": "task-human-authorization",
            },
        )
        self.assertEqual(ok.status_code, 201)
        body = ok.json()
        self.assertFalse(body["duplicate"])
        self.assertEqual(body["approval"]["task_id"], "task-human-authorization")
        self.assertEqual(body["approval"]["source"], "api")

    def test_approval_requires_existing_ai_plan(self):
        other = self.client.post(
            "/api/missions",
            json={"title": "Planless mission", "description": "No AI plan."},
        )
        mission_id = other.json()["mission"]["id"]
        res = self.client.post(
            f"/api/missions/{mission_id}/approvals",
            json={
                "action": "Authorize replacement request",
                "details": "Household authorizes preparing paperwork.",
            },
        )
        self.assertEqual(res.status_code, 409)


if __name__ == "__main__":
    unittest.main()
