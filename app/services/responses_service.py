"""Read individual survey responses for the dashboard.

This module builds the Responses list (one row per session), the detail
view of one session, and the per-question rows for data export.

Session status is calculated, because the database has no status column.
The completed_at column alone is not enough: it is also set when a person
declines consent and when a person restarts the survey with a start word.

Privacy: only the first 12 characters of a phone hash leave this module.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Iterable, Optional

from sqlalchemy.orm import Session

from app.models.optout import OptOut
from app.models.response import SurveyResponse
from app.models.session import SurveySession
from app.schemas.dashboard import (
    ExportRow,
    ResponseColumn,
    ResponseDetail,
    ResponseEntry,
    ResponseListItem,
    ResponseListResponse,
    SessionStatus,
)
from app.schemas.survey import QuestionType, Survey
from app.services.survey_loader import SurveyNotFoundError, get_survey_loader

HASH_PREFIX_LENGTH = 12
MAX_PAGE_SIZE = 200


class SessionNotFoundError(Exception):
    """Raised when no session has the requested ID."""


def _as_utc(value: Optional[datetime]) -> Optional[datetime]:
    """Return the datetime with UTC timezone (SQLite returns naive values)."""
    if value is None or value.tzinfo is not None:
        return value
    return value.replace(tzinfo=timezone.utc)


def answer_columns(survey: Survey) -> list[ResponseColumn]:
    """Return the answer columns of a survey, in YAML step order.

    A column is a step that stores a value in the session context. The
    consent step, terminal steps and unlinked steps are not columns.
    """
    columns: list[ResponseColumn] = []
    seen: set[str] = set()
    for step in survey.steps:
        if (
            step.store_as is None
            or step.unlink_response
            or step.type == QuestionType.TERMINAL
            or step.id == survey.consent.step_id
            or step.store_as in seen
        ):
            continue
        seen.add(step.store_as)
        columns.append(
            ResponseColumn(key=step.store_as, step_id=step.id, step_type=step.type.value)
        )
    return columns


@dataclass
class _StatusContext:
    """Values needed to calculate the status of many sessions at once."""

    terminal_step_ids: set[str]
    declined_session_ids: set[int]
    opted_out_hashes: set[str]
    timeout: timedelta
    now: datetime


def _build_status_context(
    db: Session, survey: Optional[Survey], sessions: Iterable[SurveySession]
) -> _StatusContext:
    sessions = list(sessions)
    session_ids = [s.id for s in sessions]
    hashes = {s.phone_hash for s in sessions}

    declined: set[int] = set()
    if session_ids:
        consent_step_id = survey.consent.step_id if survey else "consent"
        declined = {
            row[0]
            for row in db.query(SurveyResponse.session_id)
            .filter(
                SurveyResponse.session_id.in_(session_ids),
                SurveyResponse.step_id == consent_step_id,
                SurveyResponse.stored_value == "declined",
            )
            .all()
        }

    opted_out: set[str] = set()
    if hashes:
        opted_out = {
            row[0]
            for row in db.query(OptOut.phone_hash)
            .filter(OptOut.phone_hash.in_(hashes))
            .all()
        }

    terminal = (
        {s.id for s in survey.steps if s.type == QuestionType.TERMINAL} if survey else set()
    )
    timeout_hours = survey.settings.timeout_hours if survey else 24
    return _StatusContext(
        terminal_step_ids=terminal,
        declined_session_ids=declined,
        opted_out_hashes=opted_out,
        timeout=timedelta(hours=timeout_hours),
        now=datetime.now(timezone.utc),
    )


def _session_status(session: SurveySession, ctx: _StatusContext) -> SessionStatus:
    if session.completed_at is not None:
        if session.consent_given and session.current_step in ctx.terminal_step_ids:
            return SessionStatus.COMPLETED
        if session.id in ctx.declined_session_ids:
            return SessionStatus.DECLINED
        # Closed for another reason: the person texted a start word again.
        return SessionStatus.ABANDONED
    if session.phone_hash in ctx.opted_out_hashes:
        return SessionStatus.OPTED_OUT
    last_activity = _as_utc(session.updated_at or session.started_at)
    if last_activity is not None and ctx.now - last_activity > ctx.timeout:
        return SessionStatus.ABANDONED
    return SessionStatus.IN_PROGRESS


def get_session_status(db: Session, survey: Optional[Survey], session: SurveySession) -> SessionStatus:
    """Return the calculated status of one session."""
    return _session_status(session, _build_status_context(db, survey, [session]))


def session_answers(
    session: SurveySession, columns: list[ResponseColumn]
) -> dict[str, Optional[str]]:
    """Return the stored value of each answer column, as text."""
    context = session.context or {}
    answers: dict[str, Optional[str]] = {}
    for col in columns:
        value = context.get(col.key)
        answers[col.key] = None if value is None else str(value)
    return answers


def _filtered_sessions(
    db: Session,
    survey_id: str,
    start_date: Optional[datetime],
    end_date: Optional[datetime],
) -> list[SurveySession]:
    q = db.query(SurveySession).filter(SurveySession.survey_id == survey_id)
    if start_date is not None:
        q = q.filter(SurveySession.started_at >= start_date)
    if end_date is not None:
        q = q.filter(SurveySession.started_at <= end_date)
    return q.order_by(SurveySession.started_at.desc(), SurveySession.id.desc()).all()


def list_responses(
    db: Session,
    survey_id: str,
    start_date: Optional[datetime] = None,
    end_date: Optional[datetime] = None,
    statuses: Optional[list[SessionStatus]] = None,
    page: int = 1,
    page_size: int = 50,
) -> ResponseListResponse:
    """Return one row per session of a survey, newest first.

    The status is calculated in Python, so the status filter and paging
    are applied after the date-filtered sessions are loaded. This is
    acceptable for the expected volume (thousands of sessions or fewer).

    Raises:
        SurveyNotFoundError: If survey_id does not match any YAML file
    """
    survey = get_survey_loader().load_survey(survey_id)
    columns = answer_columns(survey)

    sessions = _filtered_sessions(db, survey_id, start_date, end_date)
    ctx = _build_status_context(db, survey, sessions)
    with_status = [(s, _session_status(s, ctx)) for s in sessions]

    status_counts = {status: 0 for status in SessionStatus}
    for _, status in with_status:
        status_counts[status] += 1

    if statuses:
        wanted = set(statuses)
        with_status = [(s, st) for s, st in with_status if st in wanted]

    page = max(page, 1)
    page_size = min(max(page_size, 1), MAX_PAGE_SIZE)
    start = (page - 1) * page_size
    page_rows = with_status[start : start + page_size]

    items = []
    for session, status in page_rows:
        answers = session_answers(session, columns)
        items.append(
            ResponseListItem(
                session_id=session.id,
                respondent=session.phone_hash[:HASH_PREFIX_LENGTH],
                status=status,
                start_word=(session.context or {}).get("start_word"),
                started_at=session.started_at,
                last_activity_at=session.updated_at,
                completed_at=session.completed_at,
                answered_count=sum(1 for v in answers.values() if v is not None),
                answers=answers,
            )
        )

    return ResponseListResponse(
        survey_id=survey_id,
        columns=columns,
        status_counts=status_counts,
        total=len(with_status),
        page=page,
        page_size=page_size,
        items=items,
    )


def get_response_detail(db: Session, session_id: int) -> ResponseDetail:
    """Return one session with every message it received, in order.

    If the survey YAML no longer exists, the detail is still returned,
    without question text or display values.

    Raises:
        SessionNotFoundError: If no session has this ID
    """
    session = db.get(SurveySession, session_id)
    if session is None:
        raise SessionNotFoundError(f"Session {session_id} not found")

    try:
        survey: Optional[Survey] = get_survey_loader().load_survey(session.survey_id)
    except SurveyNotFoundError:
        survey = None

    steps = {s.id: s for s in survey.steps} if survey else {}
    columns = answer_columns(survey) if survey else []
    ctx = _build_status_context(db, survey, [session])

    responses = (
        db.query(SurveyResponse)
        .filter(SurveyResponse.session_id == session.id)
        .order_by(SurveyResponse.responded_at, SurveyResponse.id)
        .all()
    )
    entries = []
    for r in responses:
        step = steps.get(r.step_id)
        entries.append(
            ResponseEntry(
                response_id=r.id,
                step_id=r.step_id,
                store_as=step.store_as if step else None,
                question_text=step.text if step else None,
                response_text=r.response_text,
                stored_value=r.stored_value,
                is_valid=r.is_valid,
                responded_at=r.responded_at,
            )
        )

    same_survey = db.query(SurveySession.id).filter(
        SurveySession.survey_id == session.survey_id
    )
    newer = (
        same_survey.filter(
            (SurveySession.started_at > session.started_at)
            | ((SurveySession.started_at == session.started_at) & (SurveySession.id > session.id))
        )
        .order_by(SurveySession.started_at.asc(), SurveySession.id.asc())
        .first()
    )
    older = (
        same_survey.filter(
            (SurveySession.started_at < session.started_at)
            | ((SurveySession.started_at == session.started_at) & (SurveySession.id < session.id))
        )
        .order_by(SurveySession.started_at.desc(), SurveySession.id.desc())
        .first()
    )

    return ResponseDetail(
        session_id=session.id,
        survey_id=session.survey_id,
        survey_name=survey.metadata.name if survey else None,
        respondent=session.phone_hash[:HASH_PREFIX_LENGTH],
        status=_session_status(session, ctx),
        start_word=(session.context or {}).get("start_word"),
        current_step=session.current_step,
        started_at=session.started_at,
        last_activity_at=session.updated_at,
        completed_at=session.completed_at,
        consent_given=session.consent_given,
        answers=session_answers(session, columns),
        columns=columns,
        entries=entries,
        newer_session_id=newer[0] if newer else None,
        older_session_id=older[0] if older else None,
    )


def get_export_rows(
    db: Session,
    survey_id: str,
    start_date: Optional[datetime] = None,
    end_date: Optional[datetime] = None,
) -> tuple[list[ResponseColumn], list[ExportRow]]:
    """Return the answer columns and one export row per session, newest first.

    Answers are stored values (for example 'carpool_2').

    Raises:
        SurveyNotFoundError: If survey_id does not match any YAML file
    """
    survey = get_survey_loader().load_survey(survey_id)
    columns = answer_columns(survey)

    sessions = _filtered_sessions(db, survey_id, start_date, end_date)
    ctx = _build_status_context(db, survey, sessions)

    rows = [
        ExportRow(
            session_id=s.id,
            phone_hash_prefix=s.phone_hash[:HASH_PREFIX_LENGTH],
            survey_id=s.survey_id,
            status=_session_status(s, ctx),
            start_word=(s.context or {}).get("start_word"),
            started_at=s.started_at,
            completed_at=s.completed_at,
            consent_given=s.consent_given,
            answers=session_answers(s, columns),
        )
        for s in sessions
    ]
    return columns, rows
