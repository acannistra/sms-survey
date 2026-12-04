"""Tests for reading individual responses (service and routes)."""

import os
from datetime import datetime, timedelta, timezone

import pytest

os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("TWILIO_ACCOUNT_SID", "test_account_sid")
os.environ.setdefault("TWILIO_AUTH_TOKEN", "test_auth_token")
os.environ.setdefault("TWILIO_PHONE_NUMBER", "+15551234567")
os.environ.setdefault("SECRET_KEY", "test_secret_key_for_testing_only")
os.environ.setdefault("PHONE_HASH_SALT", "test_salt_for_hashing_phones")
os.environ.setdefault("ENVIRONMENT", "development")

import app.services.survey_loader as loader_mod
from app.models.optout import OptOut
from app.models.response import SurveyResponse
from app.models.session import SurveySession
from app.schemas.dashboard import SessionStatus
from app.services.dashboard_service import get_survey_funnel, get_survey_stats
from app.services.responses_service import (
    SessionNotFoundError,
    answer_columns,
    get_export_rows,
    get_response_detail,
    list_responses,
)
from app.services.survey_loader import SurveyLoader, SurveyNotFoundError

SURVEY_ID = "resp_survey"

SURVEY_YAML = f"""
metadata:
  id: {SURVEY_ID}
  name: "Responses Survey"
  description: "Survey for response tests"
  version: "1.0.0"
  start_words: ["go", "start"]

settings:
  timeout_hours: 24

consent:
  step_id: consent
  text: "Reply YES or NO."
  accept_values: ["yes"]
  decline_values: ["no"]
  decline_message: "OK, goodbye."

steps:
  - id: consent
    text: "Reply YES or NO."
    type: choice
    validation:
      choices:
        - display: "Yes"
          value: "true"
        - display: "No"
          value: "false"
    store_as: consent_given
    next: q_travel

  - id: q_travel
    text: "How did you get here? A) Drove alone B) Carpool"
    type: choice
    validation:
      choices:
        - display: "Drove alone"
          value: "drive_alone"
        - display: "Carpool"
          value: "carpool"
    store_as: travel_mode
    next: q_comment

  - id: q_comment
    text: "Any comments?"
    type: text
    store_as: comment
    next: q_email

  - id: q_email
    text: "Email for updates?"
    type: email
    unlink_response: true
    next: done

  - id: done
    text: "Thanks!"
    type: terminal
"""

NOW = datetime.now(timezone.utc)


@pytest.fixture(autouse=True)
def survey_loader(tmp_path):
    survey_dir = tmp_path / "surveys"
    survey_dir.mkdir()
    (survey_dir / f"{SURVEY_ID}.yaml").write_text(SURVEY_YAML)
    original = loader_mod._loader_instance
    loader_mod._loader_instance = SurveyLoader(surveys_dir=str(survey_dir))
    yield
    loader_mod._loader_instance = original


def _session(db, hash_char, *, step, consent=True, completed=False, context=None,
             started=None, updated=None):
    started = started or NOW - timedelta(hours=1)
    s = SurveySession(
        phone_hash=hash_char * 64,
        survey_id=SURVEY_ID,
        survey_version="abc",
        current_step=step,
        consent_given=consent,
        started_at=started,
        updated_at=updated or started,
        completed_at=(updated or started) if completed else None,
        retry_count=0,
        context=context if context is not None else {"start_word": "go"},
    )
    db.add(s)
    db.flush()
    return s


def _response(db, session, step_id, text, stored, valid=True, at=None):
    r = SurveyResponse(
        session_id=session.id,
        step_id=step_id,
        response_text=text,
        stored_value=stored,
        is_valid=valid,
        responded_at=at or NOW,
    )
    db.add(r)
    return r


@pytest.fixture
def seeded(db_session):
    """One session for each status."""
    db = db_session
    t = NOW - timedelta(hours=5)

    completed = _session(
        db, "a", step="done", completed=True, started=t, updated=t + timedelta(minutes=5),
        context={"start_word": "go", "travel_mode": "carpool", "comment": "Great trail"},
    )
    _response(db, completed, "consent", "yes", "accepted", at=t)
    _response(db, completed, "q_travel", "x", None, valid=False, at=t + timedelta(minutes=1))
    _response(db, completed, "q_travel", "b", "carpool", at=t + timedelta(minutes=2))
    _response(db, completed, "q_comment", "Great trail", "Great trail", at=t + timedelta(minutes=3))
    _response(db, completed, "q_email", "[REDACTED]", None, at=t + timedelta(minutes=4))

    in_progress = _session(
        db, "b", step="q_comment", started=t + timedelta(hours=1),
        updated=NOW - timedelta(minutes=10),
        context={"start_word": "start", "travel_mode": "drive_alone"},
    )

    declined = _session(db, "c", step="consent", consent=False, completed=True,
                        started=t + timedelta(hours=2))
    _response(db, declined, "consent", "no", "declined", at=t + timedelta(hours=2))

    restarted = _session(db, "d", step="q_travel", completed=True,
                         started=t + timedelta(hours=3))

    stale = _session(db, "e", step="q_travel", started=NOW - timedelta(days=3),
                     updated=NOW - timedelta(days=3))

    opted = _session(db, "f", step="q_travel", started=t + timedelta(hours=4))
    db.add(OptOut(phone_hash="f" * 64, opt_out_message="STOP"))

    db.commit()
    return {
        "completed": completed, "in_progress": in_progress, "declined": declined,
        "restarted": restarted, "stale": stale, "opted": opted,
    }


def test_answer_columns_skip_consent_unlinked_and_terminal():
    survey = loader_mod._loader_instance.load_survey(SURVEY_ID)
    assert [c.key for c in answer_columns(survey)] == ["travel_mode", "comment"]


def test_statuses(db_session, seeded):
    result = list_responses(db_session, SURVEY_ID)
    by_id = {item.session_id: item.status for item in result.items}
    assert by_id[seeded["completed"].id] == SessionStatus.COMPLETED
    assert by_id[seeded["in_progress"].id] == SessionStatus.IN_PROGRESS
    assert by_id[seeded["declined"].id] == SessionStatus.DECLINED
    assert by_id[seeded["restarted"].id] == SessionStatus.ABANDONED
    assert by_id[seeded["stale"].id] == SessionStatus.ABANDONED
    assert by_id[seeded["opted"].id] == SessionStatus.OPTED_OUT
    assert result.status_counts[SessionStatus.ABANDONED] == 2
    assert result.total == 6


def test_list_uses_stored_values_and_hash_prefix(db_session, seeded):
    result = list_responses(db_session, SURVEY_ID)
    item = next(i for i in result.items if i.session_id == seeded["completed"].id)
    assert item.answers == {"travel_mode": "carpool", "comment": "Great trail"}
    assert item.answered_count == 2
    assert item.respondent == "a" * 12
    assert item.start_word == "go"


def test_list_newest_first(db_session, seeded):
    result = list_responses(db_session, SURVEY_ID)
    starts = [i.started_at for i in result.items]
    assert starts == sorted(starts, reverse=True)


def test_status_filter_and_paging(db_session, seeded):
    result = list_responses(db_session, SURVEY_ID, statuses=[SessionStatus.ABANDONED])
    assert result.total == 2
    assert {i.session_id for i in result.items} == {
        seeded["restarted"].id, seeded["stale"].id
    }
    # Counts are before the status filter.
    assert result.status_counts[SessionStatus.COMPLETED] == 1

    page1 = list_responses(db_session, SURVEY_ID, page=1, page_size=4)
    page2 = list_responses(db_session, SURVEY_ID, page=2, page_size=4)
    assert len(page1.items) == 4 and len(page2.items) == 2
    assert not {i.session_id for i in page1.items} & {i.session_id for i in page2.items}


def test_list_unknown_survey(db_session):
    with pytest.raises(SurveyNotFoundError):
        list_responses(db_session, "nope")


def test_detail_entries_in_order(db_session, seeded):
    detail = get_response_detail(db_session, seeded["completed"].id)
    assert detail.status == SessionStatus.COMPLETED
    assert detail.survey_name == "Responses Survey"
    assert [e.step_id for e in detail.entries] == [
        "consent", "q_travel", "q_travel", "q_comment", "q_email"
    ]
    invalid, valid = detail.entries[1], detail.entries[2]
    assert invalid.is_valid is False and invalid.response_text == "x"
    assert valid.response_text == "b" and valid.stored_value == "carpool"
    assert valid.question_text.startswith("How did you get here?")
    assert detail.entries[4].response_text == "[REDACTED]"
    assert detail.respondent == "a" * 12


def test_detail_neighbors(db_session, seeded):
    detail = get_response_detail(db_session, seeded["in_progress"].id)
    assert detail.older_session_id == seeded["completed"].id
    assert detail.newer_session_id == seeded["declined"].id


def test_detail_not_found(db_session):
    with pytest.raises(SessionNotFoundError):
        get_response_detail(db_session, 9999)


def test_export_rows_use_stored_values(db_session, seeded):
    columns, rows = get_export_rows(db_session, SURVEY_ID)
    assert [c.key for c in columns] == ["travel_mode", "comment"]
    row = next(r for r in rows if r.session_id == seeded["completed"].id)
    assert row.answers == {"travel_mode": "carpool", "comment": "Great trail"}
    assert row.status == SessionStatus.COMPLETED


def test_stats_completed_excludes_restarted(db_session, seeded):
    stats = get_survey_stats(db_session, SURVEY_ID)
    assert stats.sessions_completed == 1


def test_funnel_start_words_from_context(db_session, seeded):
    funnel = get_survey_funnel(db_session, SURVEY_ID)
    counts = {w.word: w.count for w in funnel.start_words}
    assert counts == {"go": 5, "start": 1}


# --- Routes -----------------------------------------------------------------


def _seed_via_app_db(client_db_factory):
    db = client_db_factory()
    s = _session(db, "a", step="done", completed=True,
                 context={"start_word": "go", "travel_mode": "carpool"})
    _response(db, s, "q_travel", "b", "carpool")
    db.commit()
    sid = s.id
    db.close()
    return sid


def test_routes_list_detail_and_export(test_client):
    from app.models import database as db_module

    sid = _seed_via_app_db(db_module.SessionLocal)

    r = test_client.get(f"/api/dashboard/surveys/{SURVEY_ID}/responses")
    assert r.status_code == 200
    body = r.json()
    assert body["total"] == 1
    assert body["items"][0]["answers"]["travel_mode"] == "carpool"

    r = test_client.get(
        f"/api/dashboard/surveys/{SURVEY_ID}/responses",
        params=[("status", "declined"), ("status", "in_progress")],
    )
    assert r.status_code == 200 and r.json()["total"] == 0

    assert test_client.get(
        f"/api/dashboard/surveys/{SURVEY_ID}/responses?status=bogus"
    ).status_code == 422
    assert test_client.get("/api/dashboard/surveys/nope/responses").status_code == 404

    r = test_client.get(f"/api/dashboard/sessions/{sid}")
    assert r.status_code == 200
    assert r.json()["entries"][0]["stored_value"] == "carpool"
    assert test_client.get("/api/dashboard/sessions/9999").status_code == 404

    r = test_client.get(f"/api/dashboard/surveys/{SURVEY_ID}/export?format=csv")
    header, first = r.text.splitlines()[:2]
    assert header.endswith("travel_mode,comment")
    assert ",carpool," in first and "a" * 13 not in first

    r = test_client.get(f"/api/dashboard/surveys/{SURVEY_ID}/export?format=json")
    assert r.json()[0]["travel_mode"] == "carpool"
    assert test_client.get("/api/dashboard/surveys/nope/export").status_code == 404
