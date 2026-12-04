"""Tests for Slack notifications of completed and abandoned sessions."""

import os
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("TWILIO_ACCOUNT_SID", "test_account_sid")
os.environ.setdefault("TWILIO_AUTH_TOKEN", "test_auth_token")
os.environ.setdefault("TWILIO_PHONE_NUMBER", "+15551234567")
os.environ.setdefault("SECRET_KEY", "test_secret_key_for_testing_only")
os.environ.setdefault("PHONE_HASH_SALT", "test_salt_for_hashing_phones")
os.environ.setdefault("ENVIRONMENT", "development")

import app.services.survey_loader as loader_mod
from app.config import get_settings
from app.models import database as db_module
from app.models.database import Base
from app.models.response import SurveyResponse
from app.models.session import SurveySession
from app.services import slack_notifier
from app.services.survey_loader import SurveyLoader

SURVEY_ID = "notify_survey"
SURVEY_YAML = f"""
metadata:
  id: {SURVEY_ID}
  name: "Trail <Survey>"
  description: "Survey for notification tests"
  version: "1.0.0"
  start_words: ["go"]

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
        - display: "Y"
          value: "yes"
    store_as: consent_given
    next: q_name

  - id: q_name
    text: "Trailhead?"
    type: text
    store_as: trailhead
    next: q_comment

  - id: q_comment
    text: "Comments?"
    type: text
    store_as: comment
    next: done

  - id: done
    text: "Thanks!"
    type: terminal
"""

NOW = datetime.now(timezone.utc)


@pytest.fixture
def env(tmp_path, monkeypatch):
    """Temporary database, survey and settings; Slack posts are captured."""
    engine = create_engine(
        f"sqlite:///{tmp_path / 'notify.db'}", connect_args={"check_same_thread": False}
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    monkeypatch.setattr(db_module, "SessionLocal", factory)

    survey_dir = tmp_path / "surveys"
    survey_dir.mkdir()
    (survey_dir / f"{SURVEY_ID}.yaml").write_text(SURVEY_YAML)
    monkeypatch.setattr(loader_mod, "_loader_instance", SurveyLoader(surveys_dir=str(survey_dir)))

    monkeypatch.setenv("SLACK_WEBHOOK_URL", "https://hooks.slack.test/T000/B000/xyz")
    monkeypatch.setenv("DASHBOARD_BASE_URL", "https://survey.example.com/dashboard/")
    get_settings.cache_clear()

    posts: list[str] = []
    monkeypatch.setattr(slack_notifier, "post_to_slack", posts.append)

    yield factory, posts

    get_settings.cache_clear()
    engine.dispose()


def _add_session(factory, hash_char="a", *, step, consent=True, closed=False,
                 updated=None, context=None, notified=None, declined=False):
    updated = updated or NOW - timedelta(minutes=5)
    db = factory()
    s = SurveySession(
        phone_hash=hash_char * 64,
        survey_id=SURVEY_ID,
        survey_version="abc",
        current_step=step,
        consent_given=consent,
        started_at=updated - timedelta(minutes=10),
        updated_at=updated,
        completed_at=updated if closed else None,
        retry_count=0,
        context=context if context is not None else {"start_word": "go", "trailhead": "Gold Creek"},
        slack_notified_status=notified,
    )
    db.add(s)
    db.flush()
    if declined:
        db.add(SurveyResponse(session_id=s.id, step_id="consent", response_text="no",
                              stored_value="declined", is_valid=True))
    db.commit()
    session_id = s.id
    db.close()
    return session_id


def _notified(factory, session_id):
    db = factory()
    try:
        return db.get(SurveySession, session_id).slack_notified_status
    finally:
        db.close()


def test_completed_posts_once_with_link_and_no_answers(env):
    factory, posts = env
    sid = _add_session(factory, step="done", closed=True)

    assert slack_notifier.notify_session(sid) is True
    assert slack_notifier.notify_session(sid) is False
    assert len(posts) == 1
    text = posts[0]
    assert "*Completed*" in text
    assert "1/2 answered" in text
    assert "start word `go`" in text
    assert f"<https://survey.example.com/dashboard/surveys/{SURVEY_ID}/responses/{sid}|View response>" in text
    assert "Gold Creek" not in text  # answers are never posted
    assert "Trail &lt;Survey&gt;" in text  # Slack control characters are escaped
    assert _notified(factory, sid) == "completed"


def test_abandoned_by_restart_posts_stop_step(env):
    factory, posts = env
    sid = _add_session(factory, step="q_comment", closed=True)

    assert slack_notifier.notify_session(sid) is True
    assert "*Abandoned*" in posts[0]
    assert "stopped at `q_comment`" in posts[0]


def test_declined_and_in_progress_do_not_post(env):
    factory, posts = env
    declined = _add_session(factory, "b", step="consent", consent=False, closed=True, declined=True)
    open_session = _add_session(factory, "c", step="q_name")

    assert slack_notifier.notify_session(declined) is False
    assert slack_notifier.notify_session(open_session) is False
    assert posts == []
    assert _notified(factory, open_session) is None


def test_restart_before_consent_is_skipped(env):
    factory, posts = env
    sid = _add_session(factory, step="consent", consent=False, closed=True, context={"start_word": "go"})

    assert slack_notifier.notify_session(sid) is False
    assert posts == []
    assert _notified(factory, sid) == "skipped"


def test_failed_post_releases_claim(env, monkeypatch):
    factory, posts = env
    sid = _add_session(factory, step="done", closed=True)

    def fail(text):
        raise RuntimeError("network down")

    monkeypatch.setattr(slack_notifier, "post_to_slack", fail)
    assert slack_notifier.notify_session(sid) is False
    assert _notified(factory, sid) is None

    monkeypatch.setattr(slack_notifier, "post_to_slack", posts.append)
    assert slack_notifier.notify_session(sid) is True
    assert len(posts) == 1


def test_disabled_without_webhook_url(env, monkeypatch):
    factory, posts = env
    monkeypatch.setenv("SLACK_WEBHOOK_URL", "")
    get_settings.cache_clear()
    sid = _add_session(factory, step="done", closed=True)

    assert slack_notifier.notify_session(sid) is False
    assert slack_notifier.sweep() == 0
    assert posts == []


def test_link_falls_back_to_id_without_dashboard_url(env, monkeypatch):
    factory, posts = env
    monkeypatch.setenv("DASHBOARD_BASE_URL", "")
    get_settings.cache_clear()
    sid = _add_session(factory, step="done", closed=True)

    slack_notifier.notify_session(sid)
    assert f"response #{sid}" in posts[0]
    assert "<http" not in posts[0]


def test_sweep_posts_timeouts_and_missed_events(env):
    factory, posts = env
    timed_out = _add_session(factory, "a", step="q_name", updated=NOW - timedelta(hours=30))
    recent = _add_session(factory, "b", step="q_name", updated=NOW - timedelta(hours=2))
    too_old = _add_session(factory, "c", step="q_name", updated=NOW - timedelta(days=9))
    missed_completed = _add_session(factory, "d", step="done", closed=True)
    skipped = _add_session(factory, "e", step="done", closed=True, notified="skipped")
    already = _add_session(factory, "f", step="q_name", updated=NOW - timedelta(hours=30),
                           notified="abandoned")

    assert slack_notifier.sweep() == 2
    assert _notified(factory, timed_out) == "abandoned"
    assert _notified(factory, missed_completed) == "completed"
    assert _notified(factory, recent) is None
    assert _notified(factory, too_old) is None
    assert _notified(factory, skipped) == "skipped"
    assert _notified(factory, already) == "abandoned"

    # A second sweep posts nothing new.
    assert slack_notifier.sweep() == 0
    assert len(posts) == 2


def test_abandoned_then_completed_posts_again(env):
    factory, posts = env
    sid = _add_session(factory, step="done", closed=True, notified="abandoned")

    assert slack_notifier.sweep() == 1
    assert "*Completed*" in posts[0]
    assert _notified(factory, sid) == "completed"


def test_webhook_schedules_notifications(test_client, tmp_path, monkeypatch):
    """Completion and restart-with-start-word both schedule a notification."""
    from app.routes import webhook as webhook_module

    survey_dir = tmp_path / "webhook_surveys"
    survey_dir.mkdir()
    (survey_dir / f"{SURVEY_ID}.yaml").write_text(SURVEY_YAML)
    monkeypatch.setattr(loader_mod, "_loader_instance", SurveyLoader(surveys_dir=str(survey_dir)))
    monkeypatch.setenv("DEFAULT_SURVEY_ID", SURVEY_ID)
    get_settings.cache_clear()

    scheduled: list[int] = []
    monkeypatch.setattr(webhook_module, "notify_session", scheduled.append)

    def text(body):
        data = {
            "MessageSid": "SM" + "0" * 32,
            "AccountSid": "AC" + "0" * 32,
            "From": "+15550001111",
            "To": "+15551234567",
            "Body": body,
            "NumMedia": "0",
        }
        response = test_client.post("/api/webhook/sms", data=data)
        assert response.status_code == 200
        return response.text

    try:
        assert "Reply YES" in text("go")
        text("yes")
        text("Gold Creek")
        assert scheduled == []

        # A start word closes the open session: it is abandoned.
        text("go")
        assert len(scheduled) == 1
        first_session = scheduled[0]

        text("yes")
        text("Gold Creek")
        assert "Thanks!" in text("no comment")
        assert len(scheduled) == 2
        assert scheduled[1] != first_session
    finally:
        get_settings.cache_clear()


def test_post_to_slack_sends_json(monkeypatch):
    """post_to_slack() sends {"text": ...} as JSON and fails on non-200."""
    import json
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer

    received: list[dict] = []
    status = {"code": 200}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            length = int(self.headers["Content-Length"])
            received.append(json.loads(self.rfile.read(length)))
            self.send_response(status["code"])
            self.end_headers()
            self.wfile.write(b"ok")

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    monkeypatch.setenv("SLACK_WEBHOOK_URL", f"http://127.0.0.1:{server.server_port}/hook")
    get_settings.cache_clear()
    try:
        slack_notifier.post_to_slack("hello")
        assert received == [{"text": "hello"}]

        status["code"] = 500
        with pytest.raises(Exception):
            slack_notifier.post_to_slack("fails")
    finally:
        server.shutdown()
        server.server_close()
        get_settings.cache_clear()
