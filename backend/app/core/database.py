import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).resolve().parents[2] / "restore.db"


def get_connection():
    connection = sqlite3.connect(DB_PATH, timeout=30)
    connection.row_factory = sqlite3.Row
    return connection


def _ensure_column(connection, table: str, column: str, definition: str):
    columns = [
        row[1]
        for row in connection.execute(f"PRAGMA table_info({table})")
    ]
    if column not in columns:
        connection.execute(
            f"ALTER TABLE {table} ADD COLUMN {column} {definition}"
        )


def initialize_database():
    with get_connection() as connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS missions (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                description TEXT NOT NULL,
                status TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)

        connection.execute("""
            CREATE TABLE IF NOT EXISTS recovery_plans (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                mission_id TEXT NOT NULL UNIQUE,
                plan_json TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (mission_id) REFERENCES missions(id)
            )
        """)

        connection.execute("""
            CREATE TABLE IF NOT EXISTS ai_recovery_plans (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                mission_id TEXT NOT NULL UNIQUE,
                model TEXT NOT NULL,
                plan_json TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (mission_id) REFERENCES missions(id)
            )
        """)


        connection.execute("""
            CREATE TABLE IF NOT EXISTS approval_requests (
                id TEXT PRIMARY KEY,
                mission_id TEXT NOT NULL,
                action TEXT NOT NULL,
                details TEXT NOT NULL,
                status TEXT NOT NULL,
                requested_at TEXT NOT NULL,
                decided_at TEXT,
                FOREIGN KEY (mission_id) REFERENCES missions(id)
            )
        """)


        connection.execute("""
            CREATE TABLE IF NOT EXISTS evidence_files (
                id TEXT PRIMARY KEY,
                mission_id TEXT NOT NULL,
                original_filename TEXT NOT NULL,
                stored_filename TEXT NOT NULL,
                content_type TEXT NOT NULL,
                file_size INTEGER NOT NULL,
                sha256 TEXT NOT NULL,
                verification_status TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (mission_id) REFERENCES missions(id)
            )
        """)


        connection.execute("""
            CREATE TABLE IF NOT EXISTS document_processing_jobs (
                id TEXT PRIMARY KEY,
                evidence_id TEXT NOT NULL UNIQUE,
                mission_id TEXT NOT NULL,
                job_id TEXT NOT NULL,
                run_id TEXT,
                status TEXT NOT NULL,
                consent_at TEXT NOT NULL,
                result_json TEXT,
                error_message TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (evidence_id) REFERENCES evidence_files(id),
                FOREIGN KEY (mission_id) REFERENCES missions(id)
            )
        """)

        _ensure_column(
            connection, "evidence_files", "verification_note", "TEXT"
        )
        _ensure_column(
            connection,
            "evidence_files",
            "verification_decided_at",
            "TEXT",
        )

        connection.execute("""
            CREATE TABLE IF NOT EXISTS extracted_claims (
                id TEXT PRIMARY KEY,
                evidence_id TEXT NOT NULL,
                mission_id TEXT NOT NULL,
                source_document TEXT NOT NULL,
                source_sha256 TEXT NOT NULL,
                page_num INTEGER,
                block_id TEXT,
                reading_order INTEGER,
                layout_tag TEXT,
                extracted_value TEXT NOT NULL,
                verification_status TEXT NOT NULL,
                reviewer_decision TEXT,
                reviewer_identity TEXT,
                reviewer_note TEXT,
                reviewed_at TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                UNIQUE(evidence_id, page_num, block_id),
                FOREIGN KEY (evidence_id) REFERENCES evidence_files(id),
                FOREIGN KEY (mission_id) REFERENCES missions(id)
            )
        """)

        connection.execute("""
            CREATE TABLE IF NOT EXISTS claim_review_audit (
                id TEXT PRIMARY KEY,
                claim_id TEXT NOT NULL,
                evidence_id TEXT NOT NULL,
                mission_id TEXT NOT NULL,
                previous_status TEXT NOT NULL,
                new_status TEXT NOT NULL,
                decision TEXT NOT NULL,
                reviewer_identity TEXT NOT NULL,
                reviewer_note TEXT,
                document_sha256 TEXT NOT NULL,
                decided_at TEXT NOT NULL,
                FOREIGN KEY (claim_id) REFERENCES extracted_claims(id),
                FOREIGN KEY (evidence_id) REFERENCES evidence_files(id),
                FOREIGN KEY (mission_id) REFERENCES missions(id)
            )
        """)

        connection.execute("""
            CREATE TABLE IF NOT EXISTS voice_sessions (
                id TEXT PRIMARY KEY,
                mission_id TEXT NOT NULL,
                status TEXT NOT NULL,
                consent_at TEXT NOT NULL,
                language_code TEXT NOT NULL,
                household_context TEXT,
                created_at TEXT NOT NULL,
                ended_at TEXT,
                last_activity_at TEXT NOT NULL,
                turn_count INTEGER NOT NULL DEFAULT 0,
                FOREIGN KEY (mission_id) REFERENCES missions(id)
            )
        """)

        connection.execute("""
            CREATE TABLE IF NOT EXISTS voice_turns (
                id TEXT PRIMARY KEY,
                session_id TEXT NOT NULL,
                mission_id TEXT NOT NULL,
                client_turn_id TEXT NOT NULL,
                turn_index INTEGER NOT NULL,
                user_transcript TEXT NOT NULL,
                assistant_reply TEXT,
                tool_name TEXT,
                tool_args TEXT,
                tool_result TEXT,
                tool_status TEXT NOT NULL DEFAULT 'none',
                risk_flags TEXT,
                execution TEXT NOT NULL DEFAULT 'NOT_EXECUTED',
                status TEXT NOT NULL,
                error TEXT,
                created_at TEXT NOT NULL,
                UNIQUE(session_id, client_turn_id),
                FOREIGN KEY (session_id) REFERENCES voice_sessions(id),
                FOREIGN KEY (mission_id) REFERENCES missions(id)
            )
        """)

        connection.execute("""
            CREATE TABLE IF NOT EXISTS recovery_tasks (
                id TEXT PRIMARY KEY,
                mission_id TEXT NOT NULL,
                title TEXT NOT NULL,
                detail TEXT,
                source TEXT NOT NULL,
                status TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (mission_id) REFERENCES missions(id)
            )
        """)

        connection.execute("""
            CREATE TABLE IF NOT EXISTS household_facts (
                id TEXT PRIMARY KEY,
                mission_id TEXT NOT NULL,
                session_id TEXT NOT NULL,
                turn_id TEXT NOT NULL,
                fact_key TEXT NOT NULL,
                fact_value TEXT NOT NULL,
                consent_at TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (mission_id) REFERENCES missions(id),
                FOREIGN KEY (session_id) REFERENCES voice_sessions(id),
                FOREIGN KEY (turn_id) REFERENCES voice_turns(id)
            )
        """)

        connection.execute("""
            CREATE TABLE IF NOT EXISTS conversation_memory (
                id TEXT PRIMARY KEY,
                mission_id TEXT NOT NULL,
                fact_key TEXT NOT NULL,
                fact_value TEXT NOT NULL,
                provenance TEXT NOT NULL,
                source TEXT NOT NULL,
                source_ref TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                UNIQUE(mission_id, fact_key),
                FOREIGN KEY (mission_id) REFERENCES missions(id)
            )
        """)

        connection.execute("""
            CREATE TABLE IF NOT EXISTS conversation_questions (
                id TEXT PRIMARY KEY,
                mission_id TEXT NOT NULL,
                topic TEXT NOT NULL,
                status TEXT NOT NULL,
                answer_summary TEXT,
                source_turn_id TEXT,
                asked_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                UNIQUE(mission_id, topic),
                FOREIGN KEY (mission_id) REFERENCES missions(id)
            )
        """)

        connection.execute("""
            CREATE TABLE IF NOT EXISTS autonomous_recovery_plans (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                mission_id TEXT NOT NULL UNIQUE,
                plan_json TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (mission_id) REFERENCES missions(id)
            )
        """)

        _ensure_column(connection, "voice_turns", "detected_language", "TEXT")
        _ensure_column(connection, "approval_requests", "task_id", "TEXT")
        _ensure_column(connection, "approval_requests", "source", "TEXT")
        _ensure_column(connection, "recovery_tasks", "approval_required", "INTEGER")
        _ensure_column(connection, "recovery_tasks", "depends_on", "TEXT")
        _ensure_column(connection, "recovery_tasks", "order_index", "INTEGER")
        _ensure_column(connection, "recovery_tasks", "updated_at", "TEXT")
        _ensure_column(
            connection,
            "missions",
            "lifecycle_stage",
            "TEXT NOT NULL DEFAULT 'DISASTER_REPORTED'",
        )

        connection.execute("""
            CREATE TABLE IF NOT EXISTS mission_events (
                id TEXT PRIMARY KEY,
                mission_id TEXT NOT NULL,
                event_type TEXT NOT NULL,
                source TEXT NOT NULL,
                payload_json TEXT NOT NULL,
                dedupe_key TEXT,
                created_at TEXT NOT NULL,
                FOREIGN KEY (mission_id) REFERENCES missions(id)
            )
        """)

        connection.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS idx_mission_events_dedupe
            ON mission_events(mission_id, event_type, dedupe_key)
            WHERE dedupe_key IS NOT NULL
        """)

        # Audit history is append-only: no UPDATE/DELETE is ever allowed.
        connection.execute("""
            CREATE TRIGGER IF NOT EXISTS mission_events_block_update
            BEFORE UPDATE ON mission_events
            BEGIN
                SELECT RAISE(ABORT, 'mission_events is append-only');
            END
        """)
        connection.execute("""
            CREATE TRIGGER IF NOT EXISTS mission_events_block_delete
            BEFORE DELETE ON mission_events
            BEGIN
                SELECT RAISE(ABORT, 'mission_events is append-only');
            END
        """)

        connection.commit()
