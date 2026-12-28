import os
from pathlib import Path

from dotenv import load_dotenv
from sarvamai import SarvamAI

ENV_FILE = Path(__file__).resolve().parents[2] / ".env"
load_dotenv(ENV_FILE)


class DocumentAIConfigurationError(Exception):
    pass


class DocumentAIServiceError(Exception):
    pass


def get_document_ai():
    api_key = os.getenv("SARVAM_API_KEY", "").strip()

    if not api_key:
        raise DocumentAIConfigurationError(
            "SARVAM_API_KEY is missing from backend/.env"
        )

    try:
        client = SarvamAI(api_subscription_key=api_key)
        return client.doc_ai
    except Exception as exc:
        raise DocumentAIServiceError(
            "Unable to initialize Sarvam Document AI"
        ) from exc


def submit_document(filename: str, content: bytes, mime_type: str) -> dict:
    doc_ai = get_document_ai()

    try:
        response = doc_ai.parse(
            file=[(filename, content, mime_type)],
            output_format="json",
            content_type="mixed",
            auto_orient=True,
        )
        return response.model_dump(mode="json")
    except Exception as exc:
        raise DocumentAIServiceError(
            f"Document processing submission failed: {type(exc).__name__}"
        ) from exc


def retrieve_document_status(job_id: str, run_id: str | None) -> dict:
    doc_ai = get_document_ai()

    try:
        response = doc_ai.get_status(job_id, run_id=run_id)
        return response.model_dump(mode="json")
    except Exception as exc:
        raise DocumentAIServiceError(
            f"Document status retrieval failed: {type(exc).__name__}"
        ) from exc


def retrieve_document_results(job_id: str, run_id: str | None) -> dict:
    doc_ai = get_document_ai()

    try:
        response = doc_ai.get_results(
            job_id,
            format="json",
            run_id=run_id,
        )
        return response.model_dump(mode="json")
    except Exception as exc:
        raise DocumentAIServiceError(
            f"Document result retrieval failed: {type(exc).__name__}"
        ) from exc
