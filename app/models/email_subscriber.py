"""EmailSubscriber model for storing unlinked mailing-list opt-ins.

This module defines the EmailSubscriber model which stores email addresses
for CBA updates completely separate from survey sessions and responses.
By design, this table has NO foreign keys, NO session_id, NO phone_hash,
and stores only a UTC date (not a timestamp) so email addresses cannot be
linked to individual survey responses.
"""

from datetime import date, datetime, timezone

from sqlalchemy import Date, String
from sqlalchemy.orm import Mapped, mapped_column, Session

from app.models.database import Base


class EmailSubscriber(Base):
    """Unlinked email subscriber record for CBA updates.

    Attributes:
        id: Primary key
        email: Normalized (lowercase) email address (unique)
        survey_id: Survey identifier where the user opted in
        subscribed_date: UTC date of subscription (date-only to avoid
            timestamp correlation with survey sessions)
    """

    __tablename__ = "email_subscribers"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)

    email: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        unique=True,
        index=True,
        comment="Normalized lowercase email address (unlinked from survey responses)",
    )

    survey_id: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        comment="Survey identifier where subscriber opted in",
    )

    subscribed_date: Mapped[date] = mapped_column(
        Date,
        nullable=False,
        comment="UTC date of opt-in (date-only to prevent session timing correlation)",
    )

    @classmethod
    def add_subscriber(
        cls,
        db: Session,
        email: str,
        survey_id: str,
    ) -> "EmailSubscriber":
        """Add an email subscriber idempotently.

        Normalizes the email address to stripped lowercase. If the email is
        already present, returns the existing record without raising an error.

        Args:
            db: SQLAlchemy database session
            email: Validated email address
            survey_id: Survey identifier where the user opted in

        Returns:
            Existing or newly created EmailSubscriber instance
        """
        normalized_email = email.strip().lower()
        existing = db.query(cls).filter(cls.email == normalized_email).first()
        if existing is not None:
            return existing

        subscriber = cls(
            email=normalized_email,
            survey_id=survey_id,
            subscribed_date=datetime.now(timezone.utc).date(),
        )
        db.add(subscriber)
        db.flush()
        return subscriber

    def __repr__(self) -> str:
        """String representation (avoids exposing email address in logs)."""
        return (
            f"<EmailSubscriber(id={self.id}, "
            f"survey_id={self.survey_id}, "
            f"subscribed_date={self.subscribed_date})>"
        )
