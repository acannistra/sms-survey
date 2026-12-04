"""Slack notifications for completed and abandoned survey sessions.

A short message goes to one Slack channel (through an incoming webhook)
when a session becomes "completed" or "abandoned". The message contains
no answers, only counts and a link to the response in the dashboard.

Triggers:
    - The webhook route calls notify_session() after a session reaches a
      terminal step, or after a start word closes an open session.
    - run_sweep_loop() calls sweep() at a fixed interval. The sweep finds
      sessions that timed out (no event marks them abandoned) and retries
      posts that failed.

Duplicates: survey_sessions.slack_notified_status holds the last status
posted. A session is claimed with an atomic UPDATE before the post, so two
machines cannot post the same status. Sessions that end before consent are
marked 'skipped' and not posted.
"""

import asyncio
import json
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import and_, or_, update
from starlette.concurrency import run_in_threadpool

from app.config import get_settings
from app.logging_config import get_logger
from app.models import database as db_module
from app.models.session import SurveySession
from app.schemas.dashboard import SessionStatus
from app.schemas.survey import Survey
from app.services.responses_service import (
    answer_columns,
    get_session_status,
    session_answers,
)
from app.services.survey_loader import SurveyNotFoundError, get_survey_loader

logger = get_logger(__name__)

NOTIFY_STATUSES = {SessionStatus.COMPLETED, SessionStatus.ABANDONED}
SKIPPED = "skipped"
# The sweep looks at sessions with activity in this window only.
SWEEP_LOOKBACK = timedelta(days=7)
POST_TIMEOUT_SECONDS = 10


def is_enabled() -> bool:
    """Return True when a Slack webhook URL is configured."""
    return bool(get_settings().slack_webhook_url)


def _escape(text: str) -> str:
    """Escape the characters that Slack mrkdwn treats as control characters."""
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def build_message(
    session: SurveySession, survey: Optional[Survey], status: SessionStatus
) -> str:
    """Return the Slack message text for a session. It contains no answers."""
    survey_name = _escape(survey.metadata.name if survey else session.survey_id)
    columns = answer_columns(survey) if survey else []
    answered = sum(1 for v in session_answers(session, columns).values() if v is not None)

    if status == SessionStatus.COMPLETED:
        parts = [f":white_check_mark: *Completed* · {survey_name}"]
        parts.append(f"{answered}/{len(columns)} answered")
    else:
        parts = [f":warning: *Abandoned* · {survey_name}"]
        parts.append(
            f"{answered}/{len(columns)} answered, stopped at `{_escape(session.current_step)}`"
        )

    start_word = (session.context or {}).get("start_word")
    if start_word:
        parts.append(f"start word `{_escape(str(start_word))}`")

    base_url = get_settings().dashboard_base_url.rstrip("/")
    if base_url:
        url = f"{base_url}/surveys/{session.survey_id}/responses/{session.id}"
        parts.append(f"<{url}|View response>")
    else:
        parts.append(f"response #{session.id}")

    return " · ".join(parts)


def post_to_slack(text: str) -> None:
    """Post a message to the configured incoming webhook.

    Raises:
        Exception: If the request fails or Slack does not return 200
    """
    request = urllib.request.Request(
        get_settings().slack_webhook_url,
        data=json.dumps({"text": text}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=POST_TIMEOUT_SECONDS) as response:
            if response.status != 200:
                raise RuntimeError(f"Slack returned HTTP {response.status}")
    except urllib.error.HTTPError as exc:
        # The error holds the open response; close it before raising.
        exc.close()
        raise RuntimeError(f"Slack returned HTTP {exc.code}") from None


def _load_survey(survey_id: str) -> Optional[Survey]:
    try:
        return get_survey_loader().load_survey(survey_id)
    except SurveyNotFoundError:
        return None


def _set_status(db, session_id: int, expected: Optional[str], new: Optional[str]) -> bool:
    """Change slack_notified_status from expected to new in one UPDATE.

    Returns:
        False if the value was not `expected` (another process changed it)
    """
    current = (
        SurveySession.slack_notified_status.is_(None)
        if expected is None
        else SurveySession.slack_notified_status == expected
    )
    result = db.execute(
        update(SurveySession)
        .where(SurveySession.id == session_id, current)
        .values(slack_notified_status=new)
        .execution_options(synchronize_session=False)
    )
    db.commit()
    return result.rowcount == 1


def notify_session(session_id: int) -> bool:
    """Post the session's status to Slack if it is new and needs a post.

    Uses its own database session, so it can run after the HTTP response
    is sent. Errors are logged and not raised.

    Returns:
        True if a message was posted
    """
    if not is_enabled():
        return False

    db = db_module.SessionLocal()
    try:
        session = db.get(SurveySession, session_id)
        if session is None:
            return False
        previous = session.slack_notified_status
        if previous == SKIPPED:
            return False

        survey = _load_survey(session.survey_id)
        status = get_session_status(db, survey, session)
        if status not in NOTIFY_STATUSES or previous == status.value:
            return False

        if not session.consent_given:
            # Ended before consent: there are no answers to report.
            _set_status(db, session.id, expected=previous, new=SKIPPED)
            return False

        text = build_message(session, survey, status)
        if not _set_status(db, session.id, expected=previous, new=status.value):
            return False

        try:
            post_to_slack(text)
        except Exception as exc:
            logger.error(f"Slack post failed for session {session.id}: {exc}")
            # Release the claim so the next sweep tries again.
            _set_status(db, session.id, expected=status.value, new=previous)
            return False

        logger.info(f"Posted {status.value} notification for session {session.id}")
        return True
    except Exception as exc:
        logger.error(f"Slack notification error for session {session_id}: {exc}")
        db.rollback()
        return False
    finally:
        db.close()


def sweep(now: Optional[datetime] = None) -> int:
    """Post notifications that events did not trigger.

    Candidates are sessions with activity in the last SWEEP_LOOKBACK that
    have no post yet and are closed or idle for one hour or more, plus
    sessions posted as abandoned that later closed. notify_session() then
    checks the real status (the survey's timeout_hours applies there).

    Returns:
        Number of messages posted
    """
    if not is_enabled():
        return 0

    now = now or datetime.now(timezone.utc)
    db = db_module.SessionLocal()
    try:
        ids = [
            row[0]
            for row in db.query(SurveySession.id)
            .filter(
                SurveySession.updated_at >= now - SWEEP_LOOKBACK,
                or_(
                    and_(
                        SurveySession.slack_notified_status.is_(None),
                        or_(
                            SurveySession.completed_at.isnot(None),
                            SurveySession.updated_at <= now - timedelta(hours=1),
                        ),
                    ),
                    and_(
                        SurveySession.slack_notified_status
                        == SessionStatus.ABANDONED.value,
                        SurveySession.completed_at.isnot(None),
                    ),
                ),
            )
            .order_by(SurveySession.id)
            .all()
        ]
    finally:
        db.close()

    return sum(1 for session_id in ids if notify_session(session_id))


async def run_sweep_loop() -> None:
    """Run sweep() at the configured interval until the task is cancelled."""
    interval = get_settings().notify_sweep_interval_minutes * 60
    logger.info(f"Slack sweep loop started (every {interval // 60} minutes)")
    while True:
        try:
            posted = await run_in_threadpool(sweep)
            if posted:
                logger.info(f"Slack sweep posted {posted} notification(s)")
        except Exception as exc:
            logger.error(f"Slack sweep failed: {exc}")
        await asyncio.sleep(interval)
