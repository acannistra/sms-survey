"""Unit tests for unlinked email opt-in (model, schema, validation, and engine flow)."""

from datetime import date
import pytest
from pydantic import ValidationError

from app.models.email_subscriber import EmailSubscriber
from app.models.response import SurveyResponse
from app.models.session import SurveySession
from app.schemas.survey import QuestionType, SurveyStep, ValidationRules
from app.services.survey_engine import SurveyEngine
from app.services.survey_loader import get_survey_loader
from app.services.survey_validator import SurveyValidator
from app.services.validation import InputValidator


class TestEmailSubscriberModel:
    """Tests for the unlinked EmailSubscriber SQLAlchemy model."""

    def test_has_no_session_or_phone_linkage_columns(self):
        """Verify email_subscribers table has no session_id, phone_hash, or foreign keys."""
        columns = set(EmailSubscriber.__table__.columns.keys())
        assert columns == {"id", "email", "survey_id", "subscribed_date"}
        assert len(EmailSubscriber.__table__.foreign_keys) == 0

    def test_add_subscriber_normalizes_and_stores_date_only(self, db_session):
        """Emails are normalized to stripped lowercase with a UTC date."""
        sub = EmailSubscriber.add_subscriber(
            db_session, "  Skier.Jane@Example.COM  ", "cba-snoq-25-26"
        )
        db_session.commit()

        assert sub.id is not None
        assert sub.email == "skier.jane@example.com"
        assert sub.survey_id == "cba-snoq-25-26"
        assert isinstance(sub.subscribed_date, date)

    def test_add_subscriber_is_idempotent(self, db_session):
        """Re-submitting the same email (any case) returns the existing record without error."""
        first = EmailSubscriber.add_subscriber(
            db_session, "rider@example.com", "cba-snoq-25-26"
        )
        db_session.commit()

        second = EmailSubscriber.add_subscriber(
            db_session, "RIDER@EXAMPLE.COM", "cba-snoq-25-26"
        )
        db_session.commit()

        assert first.id == second.id
        assert db_session.query(EmailSubscriber).count() == 1

    def test_repr_does_not_leak_email(self, db_session):
        """__repr__ must not expose the subscriber's email address."""
        sub = EmailSubscriber.add_subscriber(
            db_session, "private@example.com", "cba-snoq-25-26"
        )
        assert "private@example.com" not in repr(sub)


class TestEmailStepSchemaAndValidation:
    """Tests for QuestionType.EMAIL schema rules and InputValidator."""

    def test_unlink_response_cannot_set_store_as(self):
        """Schema rejects unlink_response=True combined with store_as."""
        with pytest.raises(ValidationError, match="cannot set 'store_as'"):
            SurveyStep(
                id="q_email",
                text="Enter email",
                type=QuestionType.EMAIL,
                unlink_response=True,
                store_as="email",
                next="end",
            )

    def test_skip_values_lowercased(self):
        """skip_values are normalized to stripped lowercase."""
        rules = ValidationRules(skip_values=[" SKIP ", "No", "N"])
        assert rules.skip_values == ["skip", "no", "n"]

    @pytest.mark.parametrize(
        "raw_email,expected",
        [
            ("user@example.com", "user@example.com"),
            ("  User.Name+cba@Sub.Example.ORG ", "user.name+cba@sub.example.org"),
            ("a@b.co", "a@b.co"),
        ],
    )
    def test_valid_emails(self, raw_email, expected):
        step = SurveyStep(
            id="q_email",
            text="Email?",
            type=QuestionType.EMAIL,
            validation=ValidationRules(skip_values=["skip", "no"]),
            next="end",
        )
        result = InputValidator.validate(step, raw_email)
        assert result.is_valid is True
        assert result.normalized_value == expected
        assert result.error_message is None

    @pytest.mark.parametrize("skip_input", ["skip", "SKIP", " No ", "n", "none", "PASS"])
    def test_skip_values_succeed_with_none_value(self, skip_input):
        step = SurveyStep(
            id="q_email",
            text="Email?",
            type=QuestionType.EMAIL,
            validation=ValidationRules(skip_values=["skip", "no", "n", "none", "pass"]),
            next="end",
        )
        result = InputValidator.validate(step, skip_input)
        assert result.is_valid is True
        assert result.normalized_value is None
        assert result.error_message is None

    @pytest.mark.parametrize(
        "bad_input",
        [
            "",
            "   ",
            "yes",
            "notanemail",
            "missing@tld",
            "bad..dots@example.com",
            "spaces in@example.com",
            "@example.com",
            "user@.com",
            "user@example.c",
            "user@example.123",
            "a" * 250 + "@example.com",
        ],
    )
    def test_invalid_emails_rejected(self, bad_input):
        step = SurveyStep(
            id="q_email",
            text="Email?",
            type=QuestionType.EMAIL,
            validation=ValidationRules(skip_values=["skip", "no"]),
            error_message="Custom email error",
            next="end",
        )
        result = InputValidator.validate(step, bad_input)
        assert result.is_valid is False
        assert result.normalized_value is None
        assert result.error_message == "Custom email error"


class TestCbaEmailUpdatesFlow:
    """End-to-end engine tests for the unlinked email step in cba-snoq-25-26."""

    def test_cba_survey_loads_and_validates(self):
        """cba-snoq-25-26.yaml loads cleanly and passes graph validation."""
        loader = get_survey_loader()
        loader.clear_cache()
        survey = loader.load_survey("cba-snoq-25-26")
        SurveyValidator.validate(survey)

        email_step = survey.get_step("q_email_updates")
        assert email_step is not None
        assert email_step.type == QuestionType.EMAIL
        assert email_step.unlink_response is True
        assert email_step.store_as is None
        assert "not be linked" in email_step.text.lower()

    def test_short_path_reaches_email_and_stores_unlinked(self, db_session, test_phone_hash):
        """Declining optional questions leads to q_email_updates; email is stored unlinked."""
        session = SurveySession(
            phone_hash=test_phone_hash,
            survey_id="cba-snoq-25-26",
            survey_version="test",
            current_step="msg_optional",
            consent_given=True,
            context={"start_word": "alpy"},
        )
        db_session.add(session)
        db_session.commit()
        db_session.refresh(session)

        engine = SurveyEngine(db_session)

        # User declines optional survey questions -> reaches q_email_updates
        prompt, completed = engine.process_message(session, "N")
        assert completed is False
        assert session.current_step == "q_email_updates"
        assert "not be linked" in prompt.lower()

        # User submits email -> stored in email_subscribers, redacted in survey_responses & context
        final_text, completed = engine.process_message(session, "Backcountry.Fan@Example.com")
        assert completed is True
        assert session.current_step == "end_short"
        assert session.completed_at is not None
        assert "thank you" in final_text.lower()

        # Verify email is stored in unlinked email_subscribers table
        subscribers = db_session.query(EmailSubscriber).all()
        assert len(subscribers) == 1
        assert subscribers[0].email == "backcountry.fan@example.com"
        assert subscribers[0].survey_id == "cba-snoq-25-26"

        # Verify email is NOT in session.context
        assert "backcountry.fan@example.com" not in str(session.context).lower()

        # Verify email is NOT in survey_responses (redacted)
        email_responses = (
            db_session.query(SurveyResponse)
            .filter(
                SurveyResponse.session_id == session.id,
                SurveyResponse.step_id == "q_email_updates",
            )
            .all()
        )
        assert len(email_responses) == 1
        assert email_responses[0].response_text == "[REDACTED]"
        assert email_responses[0].stored_value is None
        assert email_responses[0].is_valid is True

    def test_full_path_skip_does_not_create_subscriber(self, db_session, test_phone_hash):
        """Skipping q_email_updates on the full path ends at end_full with no subscriber row."""
        session = SurveySession(
            phone_hash=test_phone_hash,
            survey_id="cba-snoq-25-26",
            survey_version="test",
            current_step="q12_pass_program",
            consent_given=True,
            context={"start_word": "survey", "wants_optional": "yes"},
        )
        db_session.add(session)
        db_session.commit()
        db_session.refresh(session)

        engine = SurveyEngine(db_session)

        # Answer Q12 -> moves to q_email_updates
        prompt, completed = engine.process_message(session, "1")
        assert completed is False
        assert session.current_step == "q_email_updates"

        # Reply SKIP -> completes at end_full without adding a subscriber
        final_text, completed = engine.process_message(session, "SKIP")
        assert completed is True
        assert session.current_step == "end_full"
        assert "full survey" in final_text.lower()
        assert db_session.query(EmailSubscriber).count() == 0

    def test_invalid_email_retries_and_redacts_typo_in_responses(
        self, db_session, test_phone_hash
    ):
        """Invalid email attempt prompts retry and is also redacted from survey_responses."""
        session = SurveySession(
            phone_hash=test_phone_hash,
            survey_id="cba-snoq-25-26",
            survey_version="test",
            current_step="q_email_updates",
            consent_given=True,
            context={"start_word": "survey", "wants_optional": "no"},
        )
        db_session.add(session)
        db_session.commit()
        db_session.refresh(session)

        engine = SurveyEngine(db_session)

        # Typo email fails validation
        err_text, completed = engine.process_message(session, "mytypo@gmial")
        assert completed is False
        assert session.current_step == "q_email_updates"
        assert session.retry_count == 1
        assert "valid email" in err_text.lower()

        # Typo must NOT be saved in survey_responses
        responses = (
            db_session.query(SurveyResponse)
            .filter(SurveyResponse.session_id == session.id)
            .all()
        )
        assert len(responses) == 1
        assert responses[0].response_text == "[REDACTED]"
        assert responses[0].is_valid is False
        assert db_session.query(EmailSubscriber).count() == 0
