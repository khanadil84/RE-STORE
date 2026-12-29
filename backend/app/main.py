import json
import hashlib
import re
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from uuid import uuid4
from pathlib import Path

from fastapi import FastAPI, HTTPException, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from pydantic import BaseModel, Field

from backend.app.core.database import (
    get_connection,
    initialize_database,
)
from backend.app.services.recovery_planner import (
    generate_recovery_plan,
)
from backend.app.services import recovery_orchestrator as orchestrator


@asynccontextmanager
async def lifespan(app: FastAPI):
    initialize_database()
    yield


app = FastAPI(
    title="RE:STORE API",
    description="Autonomous Household Recovery Intelligence",
    version="0.2.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:4173",
        "http://127.0.0.1:4173",
        "https://restore-frontend.onrender.com",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class MissionCreate(BaseModel):
    title: str = Field(min_length=3, max_length=150)
    description: str = Field(min_length=5, max_length=5000)


class MissionStatusUpdate(BaseModel):
    status: str


ALLOWED_STATUSES = {
    "received",
    "planning",
    "awaiting_approval",
    "in_progress",
    "verification",
    "completed",
    "blocked",
}


@app.get("/")
def root():
    return {
        "project": "RE:STORE",
        "version": "0.2.0",
        "message": "Household Recovery Intelligence API",
    }


@app.get("/health")
def health():
    return {
        "status": "healthy",
        "service": "restore-backend",
    }


@app.post("/api/missions", status_code=201)
def create_mission(payload: MissionCreate):
    now = datetime.now(timezone.utc).isoformat()
    mission_id = str(uuid4())

    with get_connection() as connection:
        connection.execute(
            """
            INSERT INTO missions
            (id, title, description, status, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                mission_id,
                payload.title,
                payload.description,
                "received",
                now,
                now,
            ),
        )
        orchestrator.note_event(
            connection,
            mission_id,
            "mission_created",
            "api",
            {"title": payload.title, "status": "received"},
        )
        connection.commit()

    return {
        "success": True,
        "mission": {
            "id": mission_id,
            "title": payload.title,
            "description": payload.description,
            "status": "received",
            "created_at": now,
        },
    }


@app.get("/api/missions")
def list_missions():
    with get_connection() as connection:
        rows = connection.execute(
            "SELECT * FROM missions ORDER BY created_at DESC"
        ).fetchall()

    return {
        "count": len(rows),
        "missions": [dict(row) for row in rows],
    }


@app.get("/api/missions/{mission_id}")
def get_mission(mission_id: str):
    with get_connection() as connection:
        row = connection.execute(
            "SELECT * FROM missions WHERE id = ?",
            (mission_id,),
        ).fetchone()

    if row is None:
        raise HTTPException(status_code=404, detail="Mission not found")

    return {"mission": dict(row)}


@app.patch("/api/missions/{mission_id}/status")
def update_mission_status(
    mission_id: str,
    payload: MissionStatusUpdate,
):
    if payload.status not in ALLOWED_STATUSES:
        raise HTTPException(status_code=422, detail="Invalid mission status")

    now = datetime.now(timezone.utc).isoformat()

    with get_connection() as connection:
        cursor = connection.execute(
            """
            UPDATE missions
            SET status = ?, updated_at = ?
            WHERE id = ?
            """,
            (payload.status, now, mission_id),
        )
        connection.commit()

        if cursor.rowcount == 0:
            raise HTTPException(status_code=404, detail="Mission not found")

        row = connection.execute(
            "SELECT * FROM missions WHERE id = ?",
            (mission_id,),
        ).fetchone()

    return {"success": True, "mission": dict(row)}


@app.post("/api/missions/{mission_id}/plan")
def create_recovery_plan(mission_id: str):
    with get_connection() as connection:
        mission = connection.execute(
            "SELECT * FROM missions WHERE id = ?",
            (mission_id,),
        ).fetchone()

        if mission is None:
            raise HTTPException(status_code=404, detail="Mission not found")

        existing = connection.execute(
            "SELECT * FROM recovery_plans WHERE mission_id = ?",
            (mission_id,),
        ).fetchone()

        if existing:
            return {
                "success": True,
                "plan": json.loads(existing["plan_json"]),
            }

        plan = generate_recovery_plan(mission["description"])

        connection.execute(
            """
            INSERT INTO recovery_plans
            (mission_id, plan_json, created_at)
            VALUES (?, ?, ?)
            """,
            (mission_id, json.dumps(plan), plan["created_at"]),
        )

        connection.execute(
            """
            UPDATE missions
            SET status = ?, updated_at = ?
            WHERE id = ?
            """,
            ("planning", plan["created_at"], mission_id),
        )

        orchestrator.note_event(
            connection,
            mission_id,
            "recovery_plan_generated",
            "api",
            {"plan_kind": "rule"},
            dedupe_key="rule",
        )
        connection.commit()

    return {
        "success": True,
        "mission_id": mission_id,
        "plan": plan,
    }


@app.get("/api/missions/{mission_id}/plan")
def get_recovery_plan(mission_id: str):
    with get_connection() as connection:
        row = connection.execute(
            """
            SELECT plan_json FROM recovery_plans
            WHERE mission_id = ?
            """,
            (mission_id,),
        ).fetchone()

    if row is None:
        raise HTTPException(status_code=404, detail="Recovery plan not found")

    return {
        "success": True,
        "plan": json.loads(row["plan_json"]),
    }
from backend.app.services.sarvam_client import (
    generate_ai_recovery_plan,
    SarvamConfigurationError,
    SarvamServiceError,
)


@app.post("/api/missions/{mission_id}/ai-plan")
def create_ai_plan(mission_id: str):
    with get_connection() as connection:
        mission = connection.execute(
            "SELECT * FROM missions WHERE id = ?",
            (mission_id,),
        ).fetchone()

        if mission is None:
            raise HTTPException(status_code=404, detail="Mission not found")

        existing = connection.execute(
            "SELECT * FROM ai_recovery_plans WHERE mission_id = ?",
            (mission_id,),
        ).fetchone()

        if existing:
            return {
                "success": True,
                "cached": True,
                "plan": json.loads(existing["plan_json"]),
            }

        description = mission["description"]

    try:
        plan = generate_ai_recovery_plan(description)

    except SarvamConfigurationError as exc:
        raise HTTPException(status_code=503, detail=str(exc))

    except SarvamServiceError as exc:
        raise HTTPException(status_code=502, detail=str(exc))

    now = datetime.now(timezone.utc).isoformat()

    with get_connection() as connection:
        connection.execute(
            """
            INSERT INTO ai_recovery_plans
            (mission_id, model, plan_json, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (
                mission_id,
                plan["model"],
                json.dumps(plan, ensure_ascii=False),
                now,
            ),
        )
        orchestrator.note_event(
            connection,
            mission_id,
            "recovery_plan_generated",
            "api",
            {"plan_kind": "ai"},
            dedupe_key="ai",
        )
        connection.commit()

    return {
        "success": True,
        "cached": False,
        "mission_id": mission_id,
        "plan": plan,
    }


@app.get("/api/missions/{mission_id}/ai-plan")
def get_ai_plan(mission_id: str):
    with get_connection() as connection:
        row = connection.execute(
            """
            SELECT * FROM ai_recovery_plans
            WHERE mission_id = ?
            """,
            (mission_id,),
        ).fetchone()

    if row is None:
        raise HTTPException(
            status_code=404,
            detail="AI recovery plan not found",
        )

    return {
        "success": True,
        "plan": json.loads(row["plan_json"]),
    }


# RE:STORE HUMAN APPROVAL WORKFLOW

from fastapi import Response as FastAPIResponse

from backend.app.services import conversation_memory as conversation_memory_service
from backend.app.services.autonomous_recovery_planner import (
    build_autonomous_recovery_plan,
    load_autonomous_recovery_plan,
    save_autonomous_recovery_plan,
)


class ApprovalRequest(BaseModel):
    action: str = Field(min_length=3, max_length=200)
    details: str = Field(min_length=5, max_length=3000)
    task_id: str | None = Field(default=None, max_length=64)


class ApprovalDecision(BaseModel):
    decision: str


def _normalize_action(action: str) -> str:
    return " ".join(action.strip().lower().split())


@app.post("/api/missions/{mission_id}/approvals", status_code=201)
def create_approval_request(
    mission_id: str,
    payload: ApprovalRequest,
    response: FastAPIResponse,
):
    now = datetime.now(timezone.utc).isoformat()
    approval_id = str(uuid4())

    with get_connection() as connection:
        mission = connection.execute(
            "SELECT id FROM missions WHERE id = ?",
            (mission_id,),
        ).fetchone()

        if mission is None:
            raise HTTPException(status_code=404, detail="Mission not found")

        ai_plan = connection.execute(
            "SELECT id FROM ai_recovery_plans WHERE mission_id = ?",
            (mission_id,),
        ).fetchone()

        if ai_plan is None:
            raise HTTPException(
                status_code=409,
                detail="Generate an AI recovery plan before requesting approval",
            )

        task_id = None
        if payload.task_id:
            task = connection.execute(
                "SELECT id FROM recovery_tasks WHERE id = ? AND mission_id = ?",
                (payload.task_id, mission_id),
            ).fetchone()
            if task is None:
                raise HTTPException(
                    status_code=404,
                    detail="Linked recovery task not found for this mission.",
                )
            task_id = task["id"]

        normalized = _normalize_action(payload.action)
        pending_rows = connection.execute(
            """
            SELECT * FROM approval_requests
            WHERE mission_id = ? AND status = 'pending'
            ORDER BY requested_at DESC
            """,
            (mission_id,),
        ).fetchall()

        for row in pending_rows:
            if _normalize_action(row["action"]) == normalized:
                response.status_code = 200
                return {
                    "success": True,
                    "duplicate": True,
                    "message": (
                        "An identical approval request is already pending. "
                        "No new request was created. No external action has been executed."
                    ),
                    "approval": dict(row),
                }

        connection.execute(
            """
            INSERT INTO approval_requests
            (id, mission_id, action, details, status, requested_at, task_id, source)
            VALUES (?, ?, ?, ?, ?, ?, ?, 'api')
            """,
            (
                approval_id,
                mission_id,
                payload.action,
                payload.details,
                "pending",
                now,
                task_id,
            ),
        )

        connection.execute(
            """
            UPDATE missions
            SET status = ?, updated_at = ?
            WHERE id = ?
            """,
            ("awaiting_approval", now, mission_id),
        )

        orchestrator.note_event(
            connection,
            mission_id,
            "approval_requested",
            "api",
            {
                "approval_id": approval_id,
                "action": payload.action,
                "task_id": task_id,
            },
            dedupe_key=approval_id,
        )

        connection.commit()
        row = connection.execute(
            "SELECT * FROM approval_requests WHERE id = ?",
            (approval_id,),
        ).fetchone()
        created_approval = dict(row)

    return {
        "success": True,
        "duplicate": False,
        "message": "Approval requested. No external action has been executed.",
        "approval": created_approval,
    }


@app.get("/api/missions/{mission_id}/approvals")
def list_approval_requests(mission_id: str):
    with get_connection() as connection:
        mission = connection.execute(
            "SELECT id FROM missions WHERE id = ?",
            (mission_id,),
        ).fetchone()

        if mission is None:
            raise HTTPException(status_code=404, detail="Mission not found")

        rows = connection.execute(
            """
            SELECT a.*, t.title AS task_title
            FROM approval_requests a
            LEFT JOIN recovery_tasks t
              ON t.id = a.task_id AND t.mission_id = a.mission_id
            WHERE a.mission_id = ?
            ORDER BY a.requested_at DESC
            """,
            (mission_id,),
        ).fetchall()

    return {
        "count": len(rows),
        "approvals": [dict(row) for row in rows],
    }


@app.post("/api/missions/{mission_id}/approvals/{approval_id}/decision")
def decide_approval(
    mission_id: str,
    approval_id: str,
    payload: ApprovalDecision,
):
    if payload.decision not in {"approved", "rejected"}:
        raise HTTPException(
            status_code=422,
            detail="Decision must be approved or rejected",
        )

    now = datetime.now(timezone.utc).isoformat()

    with get_connection() as connection:
        row = connection.execute(
            """
            SELECT * FROM approval_requests
            WHERE id = ? AND mission_id = ?
            """,
            (approval_id, mission_id),
        ).fetchone()

        if row is None:
            raise HTTPException(
                status_code=404,
                detail="Approval request not found",
            )

        if row["status"] != "pending":
            raise HTTPException(
                status_code=409,
                detail=f"Approval already decided: {row['status']}",
            )

        connection.execute(
            """
            UPDATE approval_requests
            SET status = ?, decided_at = ?
            WHERE id = ? AND status = 'pending'
            """,
            (payload.decision, now, approval_id),
        )

        orchestrator.note_event(
            connection,
            mission_id,
            "approval_granted" if payload.decision == "approved" else "approval_rejected",
            "api",
            {"approval_id": approval_id, "decision": payload.decision},
            dedupe_key=approval_id,
        )
        connection.commit()

    return {
        "success": True,
        "approval_id": approval_id,
        "decision": payload.decision,
        "decided_at": now,
        "execution": "NOT_EXECUTED",
        "message": (
            "Action authorized but not executed."
            if payload.decision == "approved"
            else "Action rejected. Nothing was executed."
        ),
    }



# RE:STORE EVIDENCE INTAKE

EVIDENCE_DIRECTORY = Path(__file__).resolve().parents[2] / "storage" / "evidence"
MAX_UPLOAD_BYTES = 10 * 1024 * 1024

ALLOWED_DOCUMENTS = {
    ".pdf": ("application/pdf",),
    ".jpg": ("image/jpeg",),
    ".jpeg": ("image/jpeg",),
    ".png": ("image/png",),
}


def validate_document(filename, content_type, content):
    extension = Path(filename).suffix.lower()

    if extension not in ALLOWED_DOCUMENTS:
        raise HTTPException(
            status_code=415,
            detail="Only PDF, JPG, JPEG, and PNG files are accepted.",
        )

    if content_type not in ALLOWED_DOCUMENTS[extension]:
        raise HTTPException(
            status_code=415,
            detail="File extension and content type do not match.",
        )

    if extension == ".pdf" and not content.startswith(b"%PDF-"):
        raise HTTPException(status_code=415, detail="Invalid PDF file.")

    if extension in {".jpg", ".jpeg"} and not content.startswith(b"\xff\xd8\xff"):
        raise HTTPException(status_code=415, detail="Invalid JPEG file.")

    if extension == ".png" and not content.startswith(b"\x89PNG\r\n\x1a\n"):
        raise HTTPException(status_code=415, detail="Invalid PNG file.")


@app.post("/api/missions/{mission_id}/evidence", status_code=201)
async def upload_evidence(
    mission_id: str,
    file: UploadFile = File(...),
):
    original_filename = Path(file.filename or "").name.strip()

    if not original_filename:
        raise HTTPException(status_code=400, detail="Filename is required.")

    if len(original_filename) > 255:
        raise HTTPException(status_code=400, detail="Filename is too long.")

    extension = Path(original_filename).suffix.lower()

    if extension not in ALLOWED_DOCUMENTS:
        raise HTTPException(
            status_code=415,
            detail="Only PDF, JPG, JPEG, and PNG files are accepted.",
        )

    content = await file.read(MAX_UPLOAD_BYTES + 1)
    await file.close()

    if not content:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")

    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=413,
            detail="Maximum upload size is 10 MB.",
        )

    validate_document(original_filename, file.content_type, content)

    with get_connection() as connection:
        mission = connection.execute(
            "SELECT id FROM missions WHERE id = ?",
            (mission_id,),
        ).fetchone()

    if mission is None:
        raise HTTPException(status_code=404, detail="Mission not found.")

    evidence_id = str(uuid4())
    stored_filename = evidence_id + extension
    file_path = EVIDENCE_DIRECTORY / stored_filename
    digest = hashlib.sha256(content).hexdigest()
    now = datetime.now(timezone.utc).isoformat()

    EVIDENCE_DIRECTORY.mkdir(parents=True, exist_ok=True)
    file_path.write_bytes(content)

    try:
        with get_connection() as connection:
            connection.execute(
                """
                INSERT INTO evidence_files (
                    id, mission_id, original_filename,
                    stored_filename, content_type, file_size,
                    sha256, verification_status, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    evidence_id,
                    mission_id,
                    original_filename,
                    stored_filename,
                    file.content_type,
                    len(content),
                    digest,
                    "unverified",
                    now,
                ),
            )
            orchestrator.note_event(
                connection,
                mission_id,
                "evidence_uploaded",
                "api",
                {
                    "evidence_id": evidence_id,
                    "filename": original_filename,
                    "sha256": digest,
                },
                dedupe_key=evidence_id,
            )
            connection.commit()
    except Exception:
        file_path.unlink(missing_ok=True)
        raise

    return {
        "success": True,
        "message": "Evidence stored privately. No AI processing has occurred.",
        "evidence": {
            "id": evidence_id,
            "mission_id": mission_id,
            "filename": original_filename,
            "content_type": file.content_type,
            "size_bytes": len(content),
            "sha256": digest,
            "verification_status": "unverified",
            "created_at": now,
        },
    }


@app.get("/api/missions/{mission_id}/evidence")
def list_evidence(mission_id: str):
    with get_connection() as connection:
        mission = connection.execute(
            "SELECT id FROM missions WHERE id = ?",
            (mission_id,),
        ).fetchone()

        if mission is None:
            raise HTTPException(status_code=404, detail="Mission not found.")

        rows = connection.execute(
            """
            SELECT id, mission_id, original_filename,
                   content_type, file_size, sha256,
                   verification_status, created_at
            FROM evidence_files
            WHERE mission_id = ?
            ORDER BY created_at DESC
            """,
            (mission_id,),
        ).fetchall()

    return {
        "count": len(rows),
        "evidence": [dict(row) for row in rows],
    }


from backend.app.services.document_ai import (
    submit_document,
    retrieve_document_status,
    retrieve_document_results,
    DocumentAIConfigurationError,
    DocumentAIServiceError,
)



# RE:STORE SARVAM DOCUMENT AI

class DocumentProcessingConsent(BaseModel):
    consent: bool


@app.post("/api/evidence/{evidence_id}/process", status_code=202)
def process_evidence(
    evidence_id: str,
    payload: DocumentProcessingConsent,
):
    if payload.consent is not True:
        raise HTTPException(
            status_code=403,
            detail="Explicit consent is required before sending a document to Sarvam.",
        )

    with get_connection() as connection:
        evidence = connection.execute(
            "SELECT * FROM evidence_files WHERE id = ?",
            (evidence_id,),
        ).fetchone()

        if evidence is None:
            raise HTTPException(status_code=404, detail="Evidence not found.")

        existing = connection.execute(
            "SELECT * FROM document_processing_jobs WHERE evidence_id = ?",
            (evidence_id,),
        ).fetchone()

        if existing is not None:
            consent_at = existing["consent_at"]
            return {
                "success": True,
                "cached": True,
                "processing_id": existing["id"],
                "evidence_id": existing["evidence_id"],
                "job_id": existing["job_id"],
                "run_id": existing["run_id"],
                "status": existing["status"],
                "consent_granted": bool(consent_at),
                "consent_status": "granted" if consent_at else "awaiting_consent",
                "consent_recorded_at": consent_at,
                "error": (
                    {"message": existing["error_message"]}
                    if existing["error_message"]
                    else None
                ),
                "message": "A processing job already exists for this evidence.",
            }

        stored_filename = evidence["stored_filename"]
        mime_type = evidence["content_type"]
        original_filename = evidence["original_filename"]
        mission_id = evidence["mission_id"]

    file_path = EVIDENCE_DIRECTORY / stored_filename

    if not file_path.is_file():
        raise HTTPException(status_code=404, detail="Stored evidence file not found.")

    content = file_path.read_bytes()
    now = datetime.now(timezone.utc).isoformat()

    try:
        response = submit_document(
            original_filename,
            content,
            mime_type,
        )
    except DocumentAIConfigurationError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    except DocumentAIServiceError as exc:
        raise HTTPException(status_code=502, detail=str(exc))

    job_id = response.get("job_id")
    run_id = response.get("run_id")
    status = response.get("status", "submitted")

    if not job_id:
        raise HTTPException(
            status_code=502,
            detail="Sarvam did not return a document job ID.",
        )

    processing_id = str(uuid4())

    with get_connection() as connection:
        connection.execute(
            """
            INSERT INTO document_processing_jobs (
                id, evidence_id, mission_id, job_id, run_id,
                status, consent_at, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                processing_id,
                evidence_id,
                mission_id,
                job_id,
                run_id,
                status,
                now,
                now,
                now,
            ),
        )
        connection.commit()

    return {
        "success": True,
        "cached": False,
        "processing_id": processing_id,
        "evidence_id": evidence_id,
        "job_id": job_id,
        "run_id": run_id,
        "status": status,
        "consent_granted": True,
        "consent_status": "granted",
        "consent_recorded_at": now,
        "message": "Document submitted to Sarvam with recorded user consent.",
    }


@app.get("/api/evidence/{evidence_id}/process")
def get_evidence_processing_status(evidence_id: str):
    with get_connection() as connection:
        row = connection.execute(
            """
            SELECT * FROM document_processing_jobs
            WHERE evidence_id = ?
            """,
            (evidence_id,),
        ).fetchone()

    if row is None:
        raise HTTPException(status_code=404, detail="Processing job not found.")

    try:
        remote = retrieve_document_status(row["job_id"], row["run_id"])
    except DocumentAIConfigurationError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    except DocumentAIServiceError as exc:
        raise HTTPException(status_code=502, detail=str(exc))

    now = datetime.now(timezone.utc).isoformat()
    status = remote.get("status", row["status"])
    remote_error = remote.get("error")
    error_message = (
        remote_error.get("message")
        if isinstance(remote_error, dict)
        else str(remote_error)
        if remote_error
        else None
    )
    consent_at = row["consent_at"]

    with get_connection() as connection:
        connection.execute(
            """
            UPDATE document_processing_jobs
            SET status = ?, error_message = ?, updated_at = ?
            WHERE evidence_id = ?
            """,
            (status, error_message, now, evidence_id),
        )
        connection.commit()

    return {
        "success": True,
        "processing_id": row["id"],
        "evidence_id": evidence_id,
        "job_id": row["job_id"],
        "run_id": row["run_id"],
        "status": status,
        "phase": remote.get("phase"),
        "consent_granted": bool(consent_at),
        "consent_status": "granted" if consent_at else "awaiting_consent",
        "consent_recorded_at": consent_at,
        "progress": remote.get("progress"),
        "documents": remote.get("documents"),
        "error": remote_error,
        "updated_at": now,
    }


@app.get("/api/evidence/{evidence_id}/results")
def get_evidence_processing_results(evidence_id: str):
    with get_connection() as connection:
        row = connection.execute(
            """
            SELECT * FROM document_processing_jobs
            WHERE evidence_id = ?
            """,
            (evidence_id,),
        ).fetchone()

    if row is None:
        raise HTTPException(status_code=404, detail="Processing job not found.")

    if row["result_json"]:
        return {
            "success": True,
            "cached": True,
            "evidence_id": evidence_id,
            "verification_status": "unverified",
            "results": json.loads(row["result_json"]),
        }

    try:
        remote_status = retrieve_document_status(
            row["job_id"],
            row["run_id"],
        )
    except DocumentAIConfigurationError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    except DocumentAIServiceError as exc:
        raise HTTPException(status_code=502, detail=str(exc))

    if remote_status.get("status", "").lower() not in {
        "completed", "complete", "succeeded", "success"
    }:
        raise HTTPException(
            status_code=409,
            detail={
                "message": "Document processing is not complete.",
                "status": remote_status.get("status"),
            },
        )

    try:
        results = retrieve_document_results(
            row["job_id"],
            row["run_id"],
        )
    except DocumentAIConfigurationError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    except DocumentAIServiceError as exc:
        raise HTTPException(status_code=502, detail=str(exc))

    pages = []

    for document in results.get("documents", []):
        for page in document.get("pages", []) or []:
            blocks = page.get("blocks", []) or []
            ordered_blocks = sorted(
                blocks,
                key=lambda block: block.get("reading_order")
                if block.get("reading_order") is not None
                else 999999,
            )

            pages.append({
                "page_num": page.get("page_num"),
                "status": page.get("status"),
                "text_blocks": [
                    {
                        "block_id": block.get("block_id"),
                        "text": block.get("text"),
                        "reading_order": block.get("reading_order"),
                        "layout_tag": block.get("layout_tag"),
                    }
                    for block in ordered_blocks
                ],
            })

    stored_results = {
        "type": results.get("type"),
        "job_id": results.get("job_id"),
        "documents": results.get("documents", []),
        "pages": pages,
    }

    now = datetime.now(timezone.utc).isoformat()
    first_result_store = not row["result_json"]

    with get_connection() as connection:
        connection.execute(
            """
            UPDATE document_processing_jobs
            SET status = ?, result_json = ?, updated_at = ?
            WHERE evidence_id = ?
            """,
            (
                remote_status.get("status", "completed"),
                json.dumps(stored_results, ensure_ascii=False),
                now,
                evidence_id,
            ),
        )
        if first_result_store:
            orchestrator.note_event(
                connection,
                row["mission_id"],
                "document_processing_completed",
                "document_ai",
                {"evidence_id": evidence_id, "job_id": row["job_id"]},
                dedupe_key=evidence_id,
            )
        connection.commit()

    return {
        "success": True,
        "cached": False,
        "evidence_id": evidence_id,
        "verification_status": "unverified",
        "results": stored_results,
        "message": "Parsed text is available for human review. It is not verified evidence.",
    }


# RE:STORE HUMAN VERIFICATION WORKFLOW (EXTRACTED CLAIMS)

from backend.app.services.claim_verification import (
    ALLOWED_CLAIM_DECISIONS,
    AUTHENTICITY_NOTICE,
    CLAIM_STATUS_UNREVIEWED,
    LOCAL_SESSION_REVIEWER,
    get_claims_bundle,
    materialize_claims_for_evidence,
)


class ClaimReviewDecision(BaseModel):
    decision: str
    note: str | None = Field(default=None, max_length=1000)
    override_previous: bool = False


@app.get("/api/evidence/{evidence_id}/claims")
def list_evidence_claims(evidence_id: str):
    with get_connection() as connection:
        evidence = connection.execute(
            """
            SELECT id, mission_id, original_filename, content_type,
                   file_size, sha256, verification_status, created_at
            FROM evidence_files
            WHERE id = ?
            """,
            (evidence_id,),
        ).fetchone()

        if evidence is None:
            raise HTTPException(status_code=404, detail="Evidence not found.")

        job = connection.execute(
            """
            SELECT * FROM document_processing_jobs
            WHERE evidence_id = ?
            """,
            (evidence_id,),
        ).fetchone()

        if job is not None and job["result_json"]:
            materialize_claims_for_evidence(connection, evidence, job)

        return get_claims_bundle(connection, evidence)


@app.post("/api/evidence/{evidence_id}/claims/{claim_id}/review")
def review_evidence_claim(
    evidence_id: str,
    claim_id: str,
    payload: ClaimReviewDecision,
):
    decision = payload.decision.strip().upper()

    if decision not in ALLOWED_CLAIM_DECISIONS:
        raise HTTPException(
            status_code=422,
            detail="Decision must be CONFIRMED or REJECTED.",
        )

    clean_note = (payload.note or "").strip() or None
    now = datetime.now(timezone.utc).isoformat()

    with get_connection() as connection:
        evidence = connection.execute(
            """
            SELECT id, mission_id, original_filename, sha256, verification_status
            FROM evidence_files
            WHERE id = ?
            """,
            (evidence_id,),
        ).fetchone()

        if evidence is None:
            raise HTTPException(status_code=404, detail="Evidence not found.")

        claim = connection.execute(
            """
            SELECT * FROM extracted_claims
            WHERE id = ? AND evidence_id = ?
            """,
            (claim_id, evidence_id),
        ).fetchone()

        if claim is None:
            raise HTTPException(status_code=404, detail="Extracted claim not found.")

        previous_status = claim["verification_status"]

        if previous_status != CLAIM_STATUS_UNREVIEWED:
            if not payload.override_previous:
                raise HTTPException(
                    status_code=409,
                    detail=(
                        f"Claim already reviewed as {previous_status}. "
                        "Existing decisions cannot be silently overwritten. "
                        "Set override_previous=true and provide a reason note to record a revised decision."
                    ),
                )
            if not clean_note:
                raise HTTPException(
                    status_code=422,
                    detail="A reviewer note explaining the reason is required when revising a previous decision.",
                )

        audit_id = str(uuid4())

        # Record decision without altering extracted_value, source_sha256,
        # result_json, or evidence_files.verification_status.
        connection.execute(
            """
            UPDATE extracted_claims
            SET verification_status = ?,
                reviewer_decision = ?,
                reviewer_identity = ?,
                reviewer_note = ?,
                reviewed_at = ?,
                updated_at = ?
            WHERE id = ? AND evidence_id = ?
            """,
            (
                decision,
                decision,
                LOCAL_SESSION_REVIEWER,
                clean_note,
                now,
                now,
                claim_id,
                evidence_id,
            ),
        )

        connection.execute(
            """
            INSERT INTO claim_review_audit (
                id, claim_id, evidence_id, mission_id,
                previous_status, new_status, decision,
                reviewer_identity, reviewer_note, document_sha256, decided_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                audit_id,
                claim_id,
                evidence_id,
                evidence["mission_id"],
                previous_status,
                decision,
                decision,
                LOCAL_SESSION_REVIEWER,
                clean_note,
                evidence["sha256"],
                now,
            ),
        )

        if decision == "CONFIRMED":
            orchestrator.note_event(
                connection,
                evidence["mission_id"],
                "outcome_verified",
                "claim_review",
                {
                    "claim_id": claim_id,
                    "evidence_id": evidence_id,
                    "decision": decision,
                },
                dedupe_key=None if payload.override_previous else claim_id,
            )
        else:
            orchestrator.note_event(
                connection,
                evidence["mission_id"],
                "claim_reviewed",
                "claim_review",
                {
                    "claim_id": claim_id,
                    "evidence_id": evidence_id,
                    "decision": decision,
                },
                dedupe_key=None if payload.override_previous else claim_id,
            )

        connection.commit()

        updated_claim = connection.execute(
            "SELECT * FROM extracted_claims WHERE id = ?",
            (claim_id,),
        ).fetchone()
        audit_entry = connection.execute(
            "SELECT * FROM claim_review_audit WHERE id = ?",
            (audit_id,),
        ).fetchone()

    return {
        "success": True,
        "claim": dict(updated_claim),
        "audit_entry": dict(audit_entry),
        "document_verification_status": evidence["verification_status"],
        "execution": "NOT_EXECUTED",
        "message": (
            f"Claim review recorded as {decision} by {LOCAL_SESSION_REVIEWER}. "
            f"{AUTHENTICITY_NOTICE} No external action was executed."
        ),
    }


# RE:STORE CONVERSATION INTELLIGENCE & AUTONOMOUS RECOVERY PLANNING


def _load_mission_or_404(connection, mission_id: str):
    mission = connection.execute(
        "SELECT * FROM missions WHERE id = ?",
        (mission_id,),
    ).fetchone()
    if mission is None:
        raise HTTPException(status_code=404, detail="Mission not found")
    return mission


def _derive_evidence_gaps(connection, mission_id: str, facts: list[dict]) -> dict:
    evidence_rows = connection.execute(
        """
        SELECT id, original_filename, content_type, file_size, sha256,
               verification_status, created_at
        FROM evidence_files WHERE mission_id = ? ORDER BY created_at DESC
        """,
        (mission_id,),
    ).fetchall()
    evidence = [dict(row) for row in evidence_rows]

    plan = load_autonomous_recovery_plan(connection, mission_id)
    required: list[dict] = []
    if plan:
        required = plan.get("required_documents", [])

    if not required:
        for fact in facts:
            if fact.get("fact_key") not in {"damaged_documents", "documents_mentioned"}:
                continue
            for name in str(fact.get("fact_value", "")).split(","):
                name = name.strip()
                if not name:
                    continue
                required.append(
                    {
                        "name": name,
                        "status": "damaged_or_lost"
                        if fact.get("fact_key") == "damaged_documents"
                        else "status_unknown",
                        "provenance": fact.get("provenance"),
                        "matching_evidence_ids": [],
                        "evidence_status": "missing",
                    }
                )

    for item in required:
        if item.get("matching_evidence_ids") is None:
            item["matching_evidence_ids"] = []
        if not item.get("evidence_status"):
            needle = str(item.get("name", "")).lower()[:6]
            matches = [
                ev["id"]
                for ev in evidence
                if needle and needle in (ev.get("original_filename") or "").lower()
            ]
            item["matching_evidence_ids"] = matches
            item["evidence_status"] = "available" if matches else "missing"

    missing = [item for item in required if item.get("evidence_status") != "available"]
    return {"available": evidence, "required": required, "missing": missing}


@app.get("/api/missions/{mission_id}/recovery-tasks")
def list_recovery_tasks(mission_id: str):
    with get_connection() as connection:
        _load_mission_or_404(connection, mission_id)
        rows = connection.execute(
            """
            SELECT id, mission_id, title, detail, source, status,
                   approval_required, depends_on, order_index,
                   created_at, updated_at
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

    by_status: dict[str, int] = {}
    for task in tasks:
        by_status[task["status"]] = by_status.get(task["status"], 0) + 1

    return {
        "success": True,
        "mission_id": mission_id,
        "count": len(tasks),
        "summary": {
            "total": len(tasks),
            "by_status": by_status,
            "approval_required": sum(1 for t in tasks if t["approval_required"]),
        },
        "tasks": tasks,
    }


ALLOWED_TASK_STATUSES = {"pending", "in_progress", "completed", "blocked"}


class RecoveryTaskUpdate(BaseModel):
    status: str = Field(min_length=1, max_length=32)


@app.patch("/api/missions/{mission_id}/tasks/{task_id}")
def update_recovery_task(
    mission_id: str,
    task_id: str,
    payload: RecoveryTaskUpdate,
):
    if payload.status not in ALLOWED_TASK_STATUSES:
        raise HTTPException(status_code=422, detail="Invalid task status")

    now = datetime.now(timezone.utc).isoformat()

    with get_connection() as connection:
        _load_mission_or_404(connection, mission_id)
        task = connection.execute(
            "SELECT * FROM recovery_tasks WHERE id = ? AND mission_id = ?",
            (task_id, mission_id),
        ).fetchone()
        if task is None:
            raise HTTPException(status_code=404, detail="Recovery task not found")

        previous_status = task["status"]
        approved = False
        if payload.status == "completed" and task["approval_required"]:
            row = connection.execute(
                """
                SELECT COUNT(*) AS c FROM approval_requests
                WHERE mission_id = ? AND task_id = ? AND status = 'approved'
                """,
                (mission_id, task_id),
            ).fetchone()
            approved = bool(row and row["c"])
            if not approved:
                raise HTTPException(
                    status_code=409,
                    detail=(
                        "Human approval is required before completing this "
                        "task. Nothing was executed."
                    ),
                )

        connection.execute(
            """
            UPDATE recovery_tasks
            SET status = ?, updated_at = ?
            WHERE id = ? AND mission_id = ?
            """,
            (payload.status, now, task_id, mission_id),
        )

        orchestrator.note_event(
            connection,
            mission_id,
            "task_updated",
            "api",
            {
                "task_id": task_id,
                "title": task["title"],
                "from_status": previous_status,
                "to_status": payload.status,
            },
        )

        if payload.status == "completed" and approved:
            orchestrator.note_event(
                connection,
                mission_id,
                "authorized_action_performed",
                "api",
                {"task_id": task_id, "title": task["title"]},
                dedupe_key=task_id,
            )

        connection.commit()

        updated = connection.execute(
            "SELECT * FROM recovery_tasks WHERE id = ?", (task_id,)
        ).fetchone()

    return {
        "success": True,
        "execution": "NOT_EXECUTED" if payload.status != "completed" else "RECORDED",
        "task": dict(updated),
        "message": (
            "Task status recorded. This only updates mission bookkeeping; "
            "no external action was executed."
        ),
    }


@app.post("/api/missions/{mission_id}/autonomous-plan")
def create_autonomous_plan(mission_id: str):
    with get_connection() as connection:
        _load_mission_or_404(connection, mission_id)
        existing = load_autonomous_recovery_plan(connection, mission_id)
        if existing is not None:
            return {
                "success": True,
                "cached": True,
                "mission_id": mission_id,
                "plan": existing,
            }

        plan = build_autonomous_recovery_plan(connection, mission_id)
        save_autonomous_recovery_plan(connection, mission_id, plan)
        orchestrator.note_event(
            connection,
            mission_id,
            "recovery_plan_generated",
            "orchestrator",
            {"plan_kind": "autonomous"},
            dedupe_key="autonomous",
        )
        connection.commit()

    return {
        "success": True,
        "cached": False,
        "mission_id": mission_id,
        "plan": plan,
        "message": (
            "Structured recovery plan built from recorded conversation memory "
            "and evidence. Official procedures are marked TO_VERIFY; nothing "
            "has been submitted."
        ),
    }


@app.get("/api/missions/{mission_id}/autonomous-plan")
def get_autonomous_plan(mission_id: str):
    with get_connection() as connection:
        _load_mission_or_404(connection, mission_id)
        plan = load_autonomous_recovery_plan(connection, mission_id)

    if plan is None:
        raise HTTPException(status_code=404, detail="Autonomous recovery plan not found")

    return {"success": True, "mission_id": mission_id, "plan": plan}


@app.get("/api/missions/{mission_id}/conversation-intelligence")
def conversation_intelligence(mission_id: str):
    with get_connection() as connection:
        mission = _load_mission_or_404(connection, mission_id)

        memory_summary = conversation_memory_service.summarize_memory(
            connection, mission_id
        )
        facts = memory_summary["facts"]
        evidence_gaps = _derive_evidence_gaps(connection, mission_id, facts)

        task_rows = connection.execute(
            """
            SELECT id, title, detail, source, status, approval_required,
                   depends_on, order_index, created_at
            FROM recovery_tasks
            WHERE mission_id = ?
            ORDER BY COALESCE(order_index, 9999), created_at ASC
            """,
            (mission_id,),
        ).fetchall()
        tasks = [dict(row) for row in task_rows]
        by_status: dict[str, int] = {}
        for task in tasks:
            task["approval_required"] = bool(task.get("approval_required"))
            by_status[task["status"]] = by_status.get(task["status"], 0) + 1

        approval_rows = connection.execute(
            """
            SELECT * FROM approval_requests
            WHERE mission_id = ? ORDER BY requested_at DESC
            """,
            (mission_id,),
        ).fetchall()
        approvals = [dict(row) for row in approval_rows]
        pending_approvals = [a for a in approvals if a["status"] == "pending"]
        decided_approvals = [a for a in approvals if a["status"] != "pending"]

        task_titles = {task["id"]: task["title"] for task in tasks}
        for approval in approvals:
            linked = approval.get("task_id")
            approval["task_title"] = task_titles.get(linked) if linked else None

        session_rows = connection.execute(
            """
            SELECT id, language_code, status, created_at, last_activity_at, turn_count
            FROM voice_sessions
            WHERE mission_id = ?
            ORDER BY created_at DESC
            LIMIT 5
            """,
            (mission_id,),
        ).fetchall()
        sessions = [dict(row) for row in session_rows]

        detected_rows = connection.execute(
            """
            SELECT detected_language, created_at
            FROM voice_turns
            WHERE mission_id = ? AND detected_language IS NOT NULL
            ORDER BY created_at DESC
            LIMIT 1
            """,
            (mission_id,),
        ).fetchall()

        autonomous_plan = load_autonomous_recovery_plan(connection, mission_id)

    plan_summary = None
    if autonomous_plan:
        plan_summary = {
            "exists": True,
            "plan_version": autonomous_plan.get("plan_version"),
            "planning_mode": autonomous_plan.get("planning_mode"),
            "created_at": autonomous_plan.get("created_at"),
            "recovery_objective": autonomous_plan.get("recovery_objective"),
            "counts": autonomous_plan.get("counts", {}),
            "tasks": [
                {
                    "id": task.get("id"),
                    "order": task.get("order"),
                    "title": task.get("title"),
                    "detail": task.get("detail"),
                    "status": task.get("status"),
                    "approval_required": bool(task.get("approval_required")),
                    "depends_on": task.get("depends_on", []),
                    "execution": task.get("execution", "NOT_EXECUTED"),
                }
                for task in autonomous_plan.get("recovery_tasks", [])
            ],
            "official_procedures_to_verify": autonomous_plan.get(
                "official_procedures_to_verify", []
            ),
            "safety_guarantees": autonomous_plan.get("safety_guarantees", []),
        }
    else:
        plan_summary = {"exists": False, "tasks": []}

    provenance_counts = memory_summary["by_provenance"]
    fact_count = memory_summary["fact_count"]
    summary_parts = [
        f"{count} {provenance}"
        for provenance, count in sorted(provenance_counts.items())
        if count
    ]

    detected_language = (
        detected_rows[0]["detected_language"] if detected_rows else None
    )

    return {
        "success": True,
        "mission_id": mission_id,
        "mission_title": mission["title"],
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "memory": {
            "summary": (
                f"{fact_count} fact(s) recorded"
                + (": " + ", ".join(summary_parts) if summary_parts else "")
            ),
            "fact_count": fact_count,
            "by_provenance": provenance_counts,
            "facts": facts,
            "provenance_legend": memory_summary["provenance_legend"],
        },
        "questions": {
            "answered": memory_summary["answered_questions"],
            "open": memory_summary["open_questions"],
            "missing_topics": memory_summary["missing_topics"],
        },
        "recovery_tasks": {
            "total": len(tasks),
            "by_status": by_status,
            "approval_required": sum(1 for t in tasks if t["approval_required"]),
            "tasks": tasks,
        },
        "evidence": {
            "available": evidence_gaps["available"],
            "required": evidence_gaps["required"],
            "missing": evidence_gaps["missing"],
            "available_count": len(evidence_gaps["available"]),
            "missing_count": len(evidence_gaps["missing"]),
        },
        "approvals": {
            "pending": pending_approvals,
            "decided": decided_approvals,
            "pending_count": len(pending_approvals),
            "decided_count": len(decided_approvals),
        },
        "language": {
            "session_language": sessions[0]["language_code"] if sessions else None,
            "detected_language": detected_language,
            "recent_sessions": sessions,
        },
        "recovery_plan": plan_summary,
        "notice": (
            "AI-inferred facts are not verified. Nothing in this payload has "
            "been submitted, applied for or approved."
        ),
    }


# RE:STORE VOICE RECOVERY OPERATOR

from backend.app.api.voice_router import router as voice_router

app.include_router(voice_router)

# RE:STORE RECOVERY ORCHESTRATION

from backend.app.api.orchestrator_router import router as orchestrator_router

app.include_router(orchestrator_router)


