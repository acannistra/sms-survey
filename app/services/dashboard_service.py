"""Dashboard service providing survey statistics and export.

This module implements the business logic for the dashboard API endpoints.
All phone hash references are truncated to 12 characters (never the full hash).
"""

from datetime import datetime, timezone, timedelta
from io import BytesIO
from typing import Optional

from sqlalchemy import func, distinct
from sqlalchemy.orm import Session

from app.models.session import SurveySession
from app.models.optout import OptOut
from app.schemas.dashboard import (
    SurveyListItem,
    SurveyListResponse,
    SurveyStatsResponse,
    ExportRow,
    ResponseColumn,
)
from app.schemas.survey import QuestionType
from app.services.survey_loader import get_survey_loader, SurveyNotFoundError
from app.logging_config import get_logger

logger = get_logger(__name__)

EXPORT_BASE_HEADERS = [
    "session_id",
    "phone_hash_prefix",
    "survey_id",
    "status",
    "start_word",
    "started_at",
    "completed_at",
    "consent_given",
]


def get_survey_list() -> SurveyListResponse:
    """Return list of all available surveys with metadata.

    Loads survey definitions from YAML files via the survey loader.

    Returns:
        SurveyListResponse with a list of SurveyListItem
    """
    loader = get_survey_loader()
    survey_ids = loader.list_surveys()

    items: list[SurveyListItem] = []
    for survey_id in survey_ids:
        try:
            survey = loader.load_survey(survey_id)
            items.append(
                SurveyListItem(
                    survey_id=survey.metadata.id,
                    name=survey.metadata.name,
                    description=survey.metadata.description,
                    version=survey.metadata.version,
                    start_words=survey.metadata.start_words,
                )
            )
        except Exception as exc:
            logger.warning(f"Skipping survey '{survey_id}' due to load error: {exc}")

    return SurveyListResponse(surveys=items)


def get_survey_stats(
    db: Session,
    survey_id: str,
    start_date: Optional[datetime] = None,
    end_date: Optional[datetime] = None,
) -> SurveyStatsResponse:
    """Return aggregate statistics for a single survey.

    Args:
        db: Database session
        survey_id: Survey identifier (must match a YAML file)
        start_date: Optional filter — include sessions started on or after this date
        end_date: Optional filter — include sessions started on or before this date

    Returns:
        SurveyStatsResponse with counts and percentages

    Raises:
        SurveyNotFoundError: If survey_id does not match any YAML file
    """
    # Validate survey exists — raises SurveyNotFoundError if not
    loader = get_survey_loader()
    survey = loader.load_survey(survey_id)
    terminal_step_ids = [
        step.id for step in survey.steps if step.type == QuestionType.TERMINAL
    ]

    # Base query filtered by survey_id and optional date range
    base_q = db.query(SurveySession).filter(SurveySession.survey_id == survey_id)

    if start_date is not None:
        base_q = base_q.filter(SurveySession.started_at >= start_date)
    if end_date is not None:
        base_q = base_q.filter(SurveySession.started_at <= end_date)

    sessions_started = base_q.count()

    consents_given = base_q.filter(SurveySession.consent_given.is_(True)).count()

    # completed_at alone is not enough: declining consent and restarting with
    # a start word also set it. A completed session ends on a terminal step.
    sessions_completed = base_q.filter(
        SurveySession.consent_given.is_(True),
        SurveySession.completed_at.isnot(None),
        SurveySession.current_step.in_(terminal_step_ids),
    ).count()

    unique_participants = (
        base_q.with_entities(func.count(distinct(SurveySession.phone_hash))).scalar()
        or 0
    )

    cutoff_48h = datetime.now(timezone.utc) - timedelta(hours=48)
    active_last_48h = base_q.filter(
        SurveySession.updated_at >= cutoff_48h
    ).count()

    # Opt-outs are global (no survey_id column on OptOut)
    opt_outs = db.query(OptOut).count()

    avg_completion_pct = (
        round(sessions_completed / consents_given * 100, 2)
        if consents_given > 0
        else 0.0
    )

    return SurveyStatsResponse(
        survey_id=survey_id,
        sessions_started=sessions_started,
        consents_given=consents_given,
        sessions_completed=sessions_completed,
        unique_participants=unique_participants,
        active_last_48h=active_last_48h,
        opt_outs=opt_outs,
        avg_completion_pct=avg_completion_pct,
    )


def export_headers(columns: list[ResponseColumn]) -> list[str]:
    """Return the export header row: fixed session fields, then one per answer."""
    return EXPORT_BASE_HEADERS + [col.key for col in columns]


def export_record(row: ExportRow, columns: list[ResponseColumn]) -> dict:
    """Return one export row as a flat dict with ISO-format timestamps."""
    record = {
        "session_id": row.session_id,
        "phone_hash_prefix": row.phone_hash_prefix,  # NEVER the full hash
        "survey_id": row.survey_id,
        "status": row.status.value,
        "start_word": row.start_word,
        "started_at": row.started_at.isoformat() if row.started_at else None,
        "completed_at": row.completed_at.isoformat() if row.completed_at else None,
        "consent_given": row.consent_given,
    }
    for col in columns:
        record[col.key] = row.answers.get(col.key)
    return record


def generate_xlsx(columns: list[ResponseColumn], rows: list[ExportRow]) -> bytes:
    """Generate an XLSX workbook from export rows.

    Args:
        columns: Answer columns of the survey
        rows: List of ExportRow objects

    Returns:
        Raw bytes of the XLSX file
    """
    import openpyxl

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Survey Export"

    headers = export_headers(columns)
    ws.append(headers)
    for row in rows:
        record = export_record(row, columns)
        ws.append([record[h] if record[h] is not None else "" for h in headers])

    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()
