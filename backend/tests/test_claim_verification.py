import gc
import json
import sqlite3
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.app import main as app_main
from backend.app.core import database


class HumanClaimVerificationTests(unittest.TestCase):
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
                "title": "Verification test mission",
                "description": "Verify extracted claims from uploaded flood records.",
            },
        )
        self.assertEqual(mission_res.status_code, 201)
        self.mission_id = mission_res.json()["mission"]["id"]

        pdf_bytes = b"%PDF-1.4\n1 0 obj<<>>endobj\n%%EOF\n"
        upload_res = self.client.post(
            f"/api/missions/{self.mission_id}/evidence",
            files={"file": ("ration_card.pdf", pdf_bytes, "application/pdf")},
        )
        self.assertEqual(upload_res.status_code, 201)
        self.evidence = upload_res.json()["evidence"]
        self.evidence_id = self.evidence["id"]
        self.sha256 = self.evidence["sha256"]

        # Seed a completed Sarvam job with two extracted text blocks
        self.original_results = {
            "type": "json",
            "job_id": "job-claim-1",
            "documents": [],
            "pages": [
                {
                    "page_num": 1,
                    "status": "completed",
                    "text_blocks": [
                        {
                            "block_id": "p1-b1",
                            "text": "Holder Name: Sample Household",
                            "reading_order": 1,
                            "layout_tag": "paragraph",
                        },
                        {
                            "block_id": "p1-b2",
                            "text": "Issued Date: 2024-06-15",
                            "reading_order": 2,
                            "layout_tag": "paragraph",
                        },
                    ],
                }
            ],
        }
        with closing_connection() as conn:
            conn.execute(
                """
                INSERT INTO document_processing_jobs (
                    id, evidence_id, mission_id, job_id, run_id, status,
                    consent_at, result_json, error_message, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    "proc-1",
                    self.evidence_id,
                    self.mission_id,
                    "job-claim-1",
                    "run-claim-1",
                    "completed",
                    "2026-12-25T10:00:00+00:00",
                    json.dumps(self.original_results),
                    None,
                    "2026-12-25T10:00:00+00:00",
                    "2026-12-25T10:01:00+00:00",
                ),
            )
            conn.commit()

    def tearDown(self):
        self.dir_patcher.stop()
        self.conn_patcher_main.stop()
        self.conn_patcher_db.stop()
        self.db_patcher.stop()
        gc.collect()
        self.tmpdir.cleanup()

    def test_claims_initialize_unreviewed_and_preserve_fingerprint(self):
        res = self.client.get(f"/api/evidence/{self.evidence_id}/claims")
        self.assertEqual(res.status_code, 200)
        body = res.json()

        self.assertEqual(body["source_document"], "ration_card.pdf")
        self.assertEqual(body["document_sha256"], self.sha256)
        self.assertEqual(body["document_verification_status"], "unverified")
        self.assertEqual(body["summary"], {
            "total": 2,
            "unreviewed": 2,
            "confirmed": 0,
            "rejected": 0,
        })
        self.assertEqual(body["audit_trail"], [])
        self.assertIn("local_session (unauthenticated)", body["reviewer_identity_notice"])
        self.assertNotIn("stored_filename", json.dumps(body))

        # Idempotent repeat call keeps exact same count
        res2 = self.client.get(f"/api/evidence/{self.evidence_id}/claims")
        self.assertEqual(res2.json()["summary"]["total"], 2)

    def test_confirm_and_reject_record_audit_without_verifying_document(self):
        claims = self.client.get(f"/api/evidence/{self.evidence_id}/claims").json()["claims"]
        first, second = claims[0], claims[1]

        confirm_res = self.client.post(
            f"/api/evidence/{self.evidence_id}/claims/{first['id']}/review",
            json={"decision": "CONFIRMED", "note": "Matches scan text."},
        )
        self.assertEqual(confirm_res.status_code, 200)
        c_body = confirm_res.json()
        self.assertEqual(c_body["claim"]["verification_status"], "CONFIRMED")
        self.assertEqual(c_body["claim"]["reviewer_decision"], "CONFIRMED")
        self.assertEqual(c_body["claim"]["reviewer_identity"], "local_session (unauthenticated)")
        self.assertEqual(c_body["claim"]["reviewer_note"], "Matches scan text.")
        self.assertIsNotNone(c_body["claim"]["reviewed_at"])
        self.assertEqual(c_body["claim"]["extracted_value"], first["extracted_value"])
        self.assertEqual(c_body["claim"]["source_sha256"], self.sha256)
        self.assertEqual(c_body["document_verification_status"], "unverified")
        self.assertEqual(c_body["execution"], "NOT_EXECUTED")
        self.assertEqual(c_body["audit_entry"]["previous_status"], "UNREVIEWED")
        self.assertEqual(c_body["audit_entry"]["new_status"], "CONFIRMED")

        reject_res = self.client.post(
            f"/api/evidence/{self.evidence_id}/claims/{second['id']}/review",
            json={"decision": "REJECTED", "note": "OCR misread year."},
        )
        self.assertEqual(reject_res.status_code, 200)
        self.assertEqual(reject_res.json()["claim"]["verification_status"], "REJECTED")

        # Document itself MUST remain unverified, and original result_json must be intact
        ev_res = self.client.get(f"/api/missions/{self.mission_id}/evidence")
        self.assertEqual(
            ev_res.json()["evidence"][0]["verification_status"], "unverified"
        )
        results_res = self.client.get(f"/api/evidence/{self.evidence_id}/results")
        self.assertEqual(results_res.json()["verification_status"], "unverified")
        self.assertEqual(
            results_res.json()["results"]["pages"][0]["text_blocks"][0]["text"],
            "Holder Name: Sample Household",
        )

        # Audit trail holds both entries
        bundle = self.client.get(f"/api/evidence/{self.evidence_id}/claims").json()
        self.assertEqual(bundle["summary"], {
            "total": 2,
            "unreviewed": 0,
            "confirmed": 1,
            "rejected": 1,
        })
        self.assertEqual(len(bundle["audit_trail"]), 2)

    def test_silent_overwrite_is_blocked_and_explicit_revision_is_audited(self):
        claim = self.client.get(f"/api/evidence/{self.evidence_id}/claims").json()["claims"][0]

        first = self.client.post(
            f"/api/evidence/{self.evidence_id}/claims/{claim['id']}/review",
            json={"decision": "CONFIRMED"},
        )
        self.assertEqual(first.status_code, 200)

        # Silent overwrite blocked with 409 Conflict
        silent = self.client.post(
            f"/api/evidence/{self.evidence_id}/claims/{claim['id']}/review",
            json={"decision": "REJECTED", "note": "Oops"},
        )
        self.assertEqual(silent.status_code, 409)

        # Override without reason note blocked with 422
        no_note = self.client.post(
            f"/api/evidence/{self.evidence_id}/claims/{claim['id']}/review",
            json={"decision": "REJECTED", "override_previous": True, "note": "   "},
        )
        self.assertEqual(no_note.status_code, 422)

        # Explicit revision with reason succeeds and appends audit entry
        revised = self.client.post(
            f"/api/evidence/{self.evidence_id}/claims/{claim['id']}/review",
            json={
                "decision": "REJECTED",
                "override_previous": True,
                "note": "Re-checked original copy; character mismatch.",
            },
        )
        self.assertEqual(revised.status_code, 200)
        self.assertEqual(revised.json()["claim"]["verification_status"], "REJECTED")
        self.assertEqual(revised.json()["audit_entry"]["previous_status"], "CONFIRMED")
        self.assertEqual(revised.json()["audit_entry"]["new_status"], "REJECTED")

        bundle = self.client.get(f"/api/evidence/{self.evidence_id}/claims").json()
        self.assertEqual(len(bundle["audit_trail"]), 2)

    def test_invalid_decision_rejected(self):
        claim = self.client.get(f"/api/evidence/{self.evidence_id}/claims").json()["claims"][0]
        res = self.client.post(
            f"/api/evidence/{self.evidence_id}/claims/{claim['id']}/review",
            json={"decision": "UNREVIEWED"},
        )
        self.assertEqual(res.status_code, 422)


if __name__ == "__main__":
    unittest.main()
