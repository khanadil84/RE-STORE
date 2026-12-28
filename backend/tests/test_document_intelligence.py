import gc
import sqlite3
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.app import main as app_main
from backend.app.core import database


class DocumentIntelligenceStatusTests(unittest.TestCase):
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
                "title": "Test flood recovery",
                "description": "Recover damaged household records after flooding.",
            },
        )
        self.assertEqual(mission_res.status_code, 201)
        self.mission_id = mission_res.json()["mission"]["id"]

        pdf_bytes = b"%PDF-1.4\n1 0 obj<<>>endobj\n%%EOF\n"
        upload_res = self.client.post(
            f"/api/missions/{self.mission_id}/evidence",
            files={"file": ("sample.pdf", pdf_bytes, "application/pdf")},
        )
        self.assertEqual(upload_res.status_code, 201)
        self.evidence_id = upload_res.json()["evidence"]["id"]

    def tearDown(self):
        self.dir_patcher.stop()
        self.conn_patcher_main.stop()
        self.conn_patcher_db.stop()
        self.db_patcher.stop()
        gc.collect()
        self.tmpdir.cleanup()

    def test_requires_explicit_consent(self):
        res = self.client.post(
            f"/api/evidence/{self.evidence_id}/process",
            json={"consent": False},
        )
        self.assertEqual(res.status_code, 403)
        self.assertIn("consent", res.json()["detail"].lower())

    def test_submit_and_cached_preserve_consent_job_and_run_ids(self):
        with patch.object(
            app_main,
            "submit_document",
            return_value={
                "job_id": "job-123",
                "run_id": "run-456",
                "status": "submitted",
            },
        ):
            submit_res = self.client.post(
                f"/api/evidence/{self.evidence_id}/process",
                json={"consent": True},
            )
            self.assertEqual(submit_res.status_code, 202)
            body = submit_res.json()
            self.assertFalse(body["cached"])
            self.assertEqual(body["job_id"], "job-123")
            self.assertEqual(body["run_id"], "run-456")
            self.assertEqual(body["status"], "submitted")
            self.assertTrue(body["consent_granted"])
            self.assertEqual(body["consent_status"], "granted")
            self.assertIsNotNone(body["consent_recorded_at"])
            original_consent_at = body["consent_recorded_at"]

            cached_res = self.client.post(
                f"/api/evidence/{self.evidence_id}/process",
                json={"consent": True},
            )
            self.assertEqual(cached_res.status_code, 202)
            cached = cached_res.json()
            self.assertTrue(cached["cached"])
            self.assertEqual(cached["job_id"], "job-123")
            self.assertEqual(cached["run_id"], "run-456")
            self.assertTrue(cached["consent_granted"])
            self.assertEqual(cached["consent_status"], "granted")
            self.assertEqual(cached["consent_recorded_at"], original_consent_at)

    def test_status_endpoint_tracks_lifecycle_and_consent_separately(self):
        with patch.object(
            app_main,
            "submit_document",
            return_value={
                "job_id": "job-life",
                "run_id": "run-life",
                "status": "pending",
            },
        ):
            submit_res = self.client.post(
                f"/api/evidence/{self.evidence_id}/process",
                json={"consent": True},
            )
            self.assertEqual(submit_res.status_code, 202)
            consent_at = submit_res.json()["consent_recorded_at"]

        cases = [
            {"status": "pending", "phase": None, "error": None},
            {"status": "processing", "phase": "ocr", "error": None},
            {
                "status": "failed",
                "phase": "ocr",
                "error": {"message": "Corrupt page stream"},
            },
            {"status": "completed", "phase": None, "error": None},
        ]

        for remote_payload in cases:
            with patch.object(
                app_main,
                "retrieve_document_status",
                return_value=remote_payload,
            ):
                status_res = self.client.get(
                    f"/api/evidence/{self.evidence_id}/process"
                )
                self.assertEqual(status_res.status_code, 200)
                data = status_res.json()
                self.assertEqual(data["status"], remote_payload["status"])
                self.assertEqual(data["phase"], remote_payload["phase"])
                self.assertEqual(data["job_id"], "job-life")
                self.assertEqual(data["run_id"], "run-life")
                self.assertTrue(data["consent_granted"])
                self.assertEqual(data["consent_status"], "granted")
                self.assertEqual(data["consent_recorded_at"], consent_at)
                self.assertEqual(data["error"], remote_payload["error"])

    def test_completed_results_remain_unverified(self):
        with patch.object(
            app_main,
            "submit_document",
            return_value={
                "job_id": "job-res",
                "run_id": "run-res",
                "status": "submitted",
            },
        ):
            self.client.post(
                f"/api/evidence/{self.evidence_id}/process",
                json={"consent": True},
            )

        mock_results = {
            "type": "json",
            "job_id": "job-res",
            "documents": [
                {
                    "pages": [
                        {
                            "page_num": 1,
                            "status": "completed",
                            "blocks": [
                                {
                                    "block_id": "b1",
                                    "text": "Sample extracted text",
                                    "reading_order": 1,
                                    "layout_tag": "paragraph",
                                }
                            ],
                        }
                    ]
                }
            ],
        }

        with (
            patch.object(
                app_main,
                "retrieve_document_status",
                return_value={"status": "completed", "phase": None},
            ),
            patch.object(
                app_main,
                "retrieve_document_results",
                return_value=mock_results,
            ),
        ):
            res = self.client.get(f"/api/evidence/{self.evidence_id}/results")
            self.assertEqual(res.status_code, 200)
            body = res.json()
            self.assertEqual(body["verification_status"], "unverified")
            self.assertEqual(
                body["results"]["pages"][0]["text_blocks"][0]["text"],
                "Sample extracted text",
            )

        # Evidence record in database must remain unverified
        ev_res = self.client.get(f"/api/missions/{self.mission_id}/evidence")
        self.assertEqual(ev_res.status_code, 200)
        self.assertEqual(
            ev_res.json()["evidence"][0]["verification_status"], "unverified"
        )


if __name__ == "__main__":
    unittest.main()
