"""Pydantic schemas for dashboard API endpoints.

This module defines request/response schemas for the dashboard API,
which provides survey statistics, funnel analysis, and data export.
"""

from datetime import datetime
from enum import Enum
from typing import Optional

from pydantic import BaseModel


class SurveyListItem(BaseModel):
    survey_id: str
    name: str
    description: str
    version: str
    start_words: list[str]


class SurveyListResponse(BaseModel):
    surveys: list[SurveyListItem]


class SurveyStatsResponse(BaseModel):
    survey_id: str
    sessions_started: int
    consents_given: int
    sessions_completed: int
    unique_participants: int
    active_last_48h: int
    opt_outs: int
    avg_completion_pct: float


class StepFunnelItem(BaseModel):
    step_id: str
    step_index: int
    step_type: str
    response_count: int
    drop_off_count: int


class StartWordItem(BaseModel):
    word: str
    count: int


class SurveyFunnelResponse(BaseModel):
    survey_id: str
    funnel: list[StepFunnelItem]
    start_words: list[StartWordItem]


class SessionStatus(str, Enum):
    """Status of a survey session, calculated from its stored state."""

    COMPLETED = "completed"
    IN_PROGRESS = "in_progress"
    ABANDONED = "abandoned"
    DECLINED = "declined"
    OPTED_OUT = "opted_out"


class ResponseColumn(BaseModel):
    """One answer column: a survey step that stores a value."""

    key: str  # store_as name, used as the column header
    step_id: str
    step_type: str


class ResponseListItem(BaseModel):
    session_id: int
    respondent: str  # first 12 chars of the phone hash only
    status: SessionStatus
    start_word: Optional[str]
    started_at: datetime
    last_activity_at: Optional[datetime]
    completed_at: Optional[datetime]
    answered_count: int
    answers: dict[str, Optional[str]]  # column key -> stored value


class ResponseListResponse(BaseModel):
    survey_id: str
    columns: list[ResponseColumn]
    status_counts: dict[SessionStatus, int]  # counts before the status filter
    total: int  # count after the status filter
    page: int
    page_size: int
    items: list[ResponseListItem]


class ResponseEntry(BaseModel):
    """One inbound message of a session, with the question it answered."""

    response_id: int
    step_id: str
    store_as: Optional[str]
    question_text: Optional[str]
    response_text: str  # raw SMS text ("[REDACTED]" for unlinked steps)
    stored_value: Optional[str]
    is_valid: bool
    responded_at: datetime


class ResponseDetail(BaseModel):
    session_id: int
    survey_id: str
    survey_name: Optional[str]
    respondent: str  # first 12 chars of the phone hash only
    status: SessionStatus
    start_word: Optional[str]
    current_step: str
    started_at: datetime
    last_activity_at: Optional[datetime]
    completed_at: Optional[datetime]
    consent_given: bool
    answers: dict[str, Optional[str]]
    columns: list[ResponseColumn]
    entries: list[ResponseEntry]
    newer_session_id: Optional[int]
    older_session_id: Optional[int]


class ExportRow(BaseModel):
    session_id: int
    phone_hash_prefix: str  # first 12 chars only — NEVER the full hash
    survey_id: str
    status: SessionStatus
    start_word: Optional[str]
    started_at: datetime
    completed_at: Optional[datetime]
    consent_given: bool
    answers: dict[str, Optional[str]]  # column key -> stored value
