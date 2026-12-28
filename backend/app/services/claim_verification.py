import json
from datetime import datetime, timezone
from uuid import uuid4

CLAIM_STATUS_UNREVIEWED = "UNREVIEWED"
CLAIM_STATUS_CONFIRMED = "CONFIRMED"
CLAIM_STATUS_REJECTED = "REJECTED"

ALLOWED_CLAIM_DECISIONS = {
    CLAIM_STATUS_CONFIRMED,
    CLAIM_STATUS_REJECTED,
}

# Until authentication is implemented, reviews are explicitly recorded as an
# unauthenticated local session rather than a spoofable client header.
LOCAL_SESSION_REVIEWER = "local_session (unauthenticated)"

AUTHENTICITY_NOTICE = (
    "A human-confirmed extracted claim reflects reviewer agreement with the "
    "extracted text only. It is NOT independent proof of document authenticity. "
    "Reviewer identity reflects an unauthenticated local session."
)


def materialize_claims_for_evidence(connection, evidence_row, job_row) -> int:
    """Create UNREVIEWED claim rows from cached Document AI results.

    Idempotent: existing claims and reviewer decisions are never overwritten.
    Never modifies result_json or evidence_files.verification_status.
    """
    result_raw = job_row["result_json"] if job_row else None
    if not result_raw:
        return 0

    try:
        parsed = json.loads(result_raw)
    except (TypeError, ValueError):
        return 0

    pages = parsed.get("pages") or []
    now = datetime.now(timezone.utc).isoformat()
    inserted = 0

    for page_idx, page in enumerate(pages, start=1):
        page_num = page.get("page_num")
        if page_num is None:
            page_num = page_idx

        blocks = page.get("text_blocks") or []
        for block_idx, block in enumerate(blocks, start=1):
            raw_text = block.get("text")
            if not isinstance(raw_text, str) or not raw_text.strip():
                continue

            reading_order = block.get("reading_order")
            block_id = (
                str(block.get("block_id")).strip()
                if block.get("block_id") is not None and str(block.get("block_id")).strip()
                else f"p{page_num}-b{reading_order if reading_order is not None else block_idx}"
            )
            layout_tag = block.get("layout_tag")

            cursor = connection.execute(
                """
                INSERT OR IGNORE INTO extracted_claims (
                    id, evidence_id, mission_id, source_document,
                    source_sha256, page_num, block_id, reading_order,
                    layout_tag, extracted_value, verification_status,
                    reviewer_decision, reviewer_identity, reviewer_note,
                    reviewed_at, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    str(uuid4()),
                    evidence_row["id"],
                    evidence_row["mission_id"],
                    evidence_row["original_filename"],
                    evidence_row["sha256"],
                    int(page_num),
                    block_id,
                    reading_order,
                    layout_tag,
                    raw_text,
                    CLAIM_STATUS_UNREVIEWED,
                    None,
                    None,
                    None,
                    None,
                    now,
                    now,
                ),
            )
            inserted += cursor.rowcount

    if inserted:
        connection.commit()

    return inserted


def get_claims_bundle(connection, evidence_row) -> dict:
    evidence_id = evidence_row["id"]

    claim_rows = connection.execute(
        """
        SELECT id, evidence_id, mission_id, source_document, source_sha256,
               page_num, block_id, reading_order, layout_tag, extracted_value,
               verification_status, reviewer_decision, reviewer_identity,
               reviewer_note, reviewed_at, created_at, updated_at
        FROM extracted_claims
        WHERE evidence_id = ?
        ORDER BY COALESCE(page_num, 999999), COALESCE(reading_order, 999999), created_at
        """,
        (evidence_id,),
    ).fetchall()

    claims = [dict(row) for row in claim_rows]

    audit_rows = connection.execute(
        """
        SELECT id, claim_id, evidence_id, mission_id, previous_status,
               new_status, decision, reviewer_identity, reviewer_note,
               document_sha256, decided_at
        FROM claim_review_audit
        WHERE evidence_id = ?
        ORDER BY decided_at DESC, id DESC
        """,
        (evidence_id,),
    ).fetchall()

    audit_trail = [dict(row) for row in audit_rows]

    summary = {
        "total": len(claims),
        "unreviewed": sum(1 for c in claims if c["verification_status"] == CLAIM_STATUS_UNREVIEWED),
        "confirmed": sum(1 for c in claims if c["verification_status"] == CLAIM_STATUS_CONFIRMED),
        "rejected": sum(1 for c in claims if c["verification_status"] == CLAIM_STATUS_REJECTED),
    }

    return {
        "success": True,
        "evidence_id": evidence_id,
        "source_document": evidence_row["original_filename"],
        "document_sha256": evidence_row["sha256"],
        "document_verification_status": evidence_row["verification_status"],
        "reviewer_identity_notice": LOCAL_SESSION_REVIEWER,
        "authenticity_notice": AUTHENTICITY_NOTICE,
        "summary": summary,
        "claims": claims,
        "audit_trail": audit_trail,
    }
