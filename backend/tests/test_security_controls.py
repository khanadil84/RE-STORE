"""Security control verification for RE:STORE (validation phase 5).

These tests verify controls that must hold regardless of functionality:
no secrets in the frontend, no filesystem exposure of backend .env,
no raw-audio storage, PII redaction, sensitive-credential short-circuit,
and approval decisions that never execute actions.
"""

from __future__ import annotations

import sqlite3
import unittest
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.app import main as app_main
from backend.app.core import database
from backend.app.services import voice_service
from backend.app.services.voice_service import redact_text, scan_sensitive

REPO_ROOT = Path(__file__).resolve().parents[2]
FRONTEND_ROOT = REPO_ROOT / "frontend"

FORBIDDEN_FRONTEND_PATTERNS = (
    "SARVAM_API_KEY",
    "api-subscription-key",
    "API-SUBSCRIPTION-KEY",
    "subscription_key",
    "AKIA",          # AWS access key id prefix
    "AIza",          # Google API key prefix
)

FORBIDDEN_COLUMN_SUBSTRINGS = (
    "raw_audio",
    "audio_blob",
    "pcm",
    "wav",
    "recording",
)


def _iter_frontend_files():
    for base in (FRONTEND_ROOT / "src", FRONTEND_ROOT / "public"):
        if not base.exists():
            continue
        for path in base.rglob("*"):
            if path.is_file() and path.suffix.lower() in {
                ".ts",
                ".tsx",
                ".js",
                ".jsx",
                ".json",
                ".html",
                ".css",
                ".env",
            }:
                yield path


class FrontendSecretTests(unittest.TestCase):
    def test_frontend_contains_no_api_keys_or_secret_patterns(self):
        offenders = []
        for path in _iter_frontend_files():
            try:
                text = path.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            for pattern in FORBIDDEN_FRONTEND_PATTERNS:
                if pattern in text:
                    offenders.append(f"{path.relative_to(REPO_ROOT)}: {pattern}")
        self.assertEqual(
            offenders, [], f"Secret-like strings found in frontend: {offenders}"
        )

    def test_frontend_has_no_env_files(self):
        env_files = [
            p for p in FRONTEND_ROOT.glob(".env*") if p.is_file()
        ] if FRONTEND_ROOT.exists() else []
        self.assertEqual(
            [p.name for p in env_files], [], "Frontend must not ship .env files"
        )


class BackendExposureTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app_main.app)

    def test_no_static_file_mounts_in_app(self):
        mount_targets = [
            getattr(getattr(route, "app", None), "__class__", type(route)).__name__
            for route in app_main.app.routes
        ]
        self.assertNotIn(
            "StaticFiles",
            mount_targets,
            "App must not mount filesystem StaticFiles routes",
        )

    def test_env_files_are_not_served_over_http(self):
        for url in ("/.env", "/backend/.env", "/app/.env", "/.env.local"):
            res = self.client.get(url)
            self.assertEqual(
                res.status_code, 404, f"{url} must not be reachable (got {res.status_code})"
            )


class RawAudioStorageTests(unittest.TestCase):
    def test_no_table_stores_raw_audio(self):
        with TemporaryDirectory() as tmp:
            test_db = Path(tmp) / "security.db"

            @contextmanager
            def closing_connection():
                conn = sqlite3.connect(test_db, timeout=30)
                conn.row_factory = sqlite3.Row
                try:
                    yield conn
                finally:
                    conn.close()

            with patch.object(database, "DB_PATH", test_db), patch.object(
                database, "get_connection", closing_connection
            ):
                database.initialize_database()
                with closing_connection() as conn:
                    tables = [
                        row["name"]
                        for row in conn.execute(
                            "SELECT name FROM sqlite_master WHERE type = 'table'"
                        )
                    ]
                    self.assertTrue(tables, "schema must create tables")
                    for table in tables:
                        columns = [
                            row["name"]
                            for row in conn.execute(f"PRAGMA table_info({table})")
                        ]
                        for column in columns:
                            lowered = column.lower()
                            for forbidden in FORBIDDEN_COLUMN_SUBSTRINGS:
                                self.assertNotIn(
                                    forbidden,
                                    lowered,
                                    f"Table {table} has raw-audio column {column}",
                                )


class SensitiveCredentialTests(unittest.TestCase):
    def test_aadhaar_number_is_redacted_in_stored_text(self):
        original = "mera aadhaar number 123456789012 hai"
        redacted, flags = redact_text(original)
        self.assertNotIn("123456789012", redacted)
        self.assertIn("[REDACTED]", redacted)
        self.assertTrue(flags)

    def test_otp_is_flagged_as_secret(self):
        flags = scan_sensitive("mera OTP 482913 bata raha hoon")
        self.assertTrue(flags, "OTP text must be flagged as a secret")

    def test_sensitive_reply_constant_is_not_a_pass_through(self):
        reply = voice_service.SENSITIVE_DATA_REPLY
        self.assertIn("OTP", reply)
        self.assertIn("नहीं", reply)  # "not stored" refusal, not an echo of input


class ApprovalExecutionSeparationTests(unittest.TestCase):
    def setUp(self):
        self.tmpdir = TemporaryDirectory()
        self.test_db = Path(self.tmpdir.name) / "approval_security.db"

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
        self.db_patcher.start()
        self.conn_patcher_db.start()
        self.conn_patcher_main.start()

        database.initialize_database()
        self.client = TestClient(app_main.app)

        mission_res = self.client.post(
            "/api/missions",
            json={
                "title": "Approval security mission",
                "description": "Verify approval never executes.",
            },
        )
        self.assertEqual(mission_res.status_code, 201)
        self.mission_id = mission_res.json()["mission"]["id"]

        with closing_connection() as conn:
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
            conn.execute(
                """
                INSERT INTO recovery_tasks
                (id, mission_id, title, detail, source, status, approval_required,
                 depends_on, order_index, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    "task-sec-1",
                    self.mission_id,
                    "Submit replacement request",
                    "Prepare and submit paperwork.",
                    "autonomous_plan",
                    "pending",
                    1,
                    "[]",
                    1,
                    datetime.now(timezone.utc).isoformat(),
                    datetime.now(timezone.utc).isoformat(),
                ),
            )
            conn.commit()

    def tearDown(self):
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

    def test_approving_an_approval_still_reports_not_executed(self):
        created = self.client.post(
            f"/api/missions/{self.mission_id}/approvals",
            json={
                "action": "Submit replacement request",
                "details": "Household authorizes submission.",
                "task_id": "task-sec-1",
            },
        )
        self.assertEqual(created.status_code, 201)
        approval_id = created.json()["approval"]["id"]

        decision = self.client.post(
            f"/api/missions/{self.mission_id}/approvals/{approval_id}/decision",
            json={"decision": "approved"},
        )
        self.assertEqual(decision.status_code, 200)
        body = decision.json()
        self.assertEqual(body["decision"], "approved")
        self.assertEqual(body["execution"], "NOT_EXECUTED")
        self.assertIn("not executed", body["message"].lower())

        with self.raw_db() as conn:
            task = conn.execute(
                "SELECT status FROM recovery_tasks WHERE id = ?",
                ("task-sec-1",),
            ).fetchone()
            self.assertIsNotNone(task)
            self.assertEqual(
                task["status"],
                "pending",
                "Approving must not advance or execute the recovery task",
            )

    def test_invalid_decision_value_is_rejected(self):
        created = self.client.post(
            f"/api/missions/{self.mission_id}/approvals",
            json={
                "action": "Submit replacement request",
                "details": "Household authorizes submission.",
                "task_id": "task-sec-1",
            },
        )
        approval_id = created.json()["approval"]["id"]
        res = self.client.post(
            f"/api/missions/{self.mission_id}/approvals/{approval_id}/decision",
            json={"decision": "force_execute"},
        )
        self.assertEqual(res.status_code, 422)


if __name__ == "__main__":
    unittest.main()
