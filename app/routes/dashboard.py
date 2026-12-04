"""Dashboard API routes for survey monitoring and data export.

Provides endpoints for:
- Listing available surveys
- Per-survey statistics
- Step-level funnel analysis
- Individual responses (list and detail)
- Data export in CSV, JSON, and XLSX formats

Access control: Cloudflare Access at the edge, plus JWT verification in
app/middleware/cloudflare_access.py.
"""

import csv
import io
import json
from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse, Response
from sqlalchemy.orm import Session

from app.models.database import get_db
from app.schemas.dashboard import (
    ResponseDetail,
    ResponseListResponse,
    SessionStatus,
    SurveyListResponse,
    SurveyStatsResponse,
    SurveyFunnelResponse,
)
from app.services.dashboard_service import (
    get_survey_list,
    get_survey_stats,
    get_survey_funnel,
    export_headers,
    export_record,
    generate_xlsx,
)
from app.services.responses_service import (
    MAX_PAGE_SIZE,
    SessionNotFoundError,
    get_export_rows,
    get_response_detail,
    list_responses,
)
from app.services.survey_loader import SurveyNotFoundError
from app.logging_config import get_logger

logger = get_logger(__name__)

router = APIRouter(prefix="/api/dashboard", tags=["Dashboard"])


@router.get("/surveys", response_model=SurveyListResponse)
def list_surveys() -> SurveyListResponse:
    """List all available surveys with metadata."""
    return get_survey_list()


@router.get("/surveys/{survey_id}/stats", response_model=SurveyStatsResponse)
def survey_stats(
    survey_id: str,
    start_date: Optional[datetime] = Query(None),
    end_date: Optional[datetime] = Query(None),
    db: Session = Depends(get_db),
) -> SurveyStatsResponse:
    """Return aggregate statistics for a survey.

    Args:
        survey_id: Survey identifier
        start_date: Optional ISO datetime — filter sessions started on or after
        end_date: Optional ISO datetime — filter sessions started on or before
        db: Database session (injected)

    Returns:
        SurveyStatsResponse with counts and completion percentage

    Raises:
        HTTPException 404: If survey_id not found
    """
    try:
        return get_survey_stats(db, survey_id, start_date, end_date)
    except SurveyNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.get("/surveys/{survey_id}/funnel", response_model=SurveyFunnelResponse)
def survey_funnel(
    survey_id: str,
    start_date: Optional[datetime] = Query(None),
    end_date: Optional[datetime] = Query(None),
    db: Session = Depends(get_db),
) -> SurveyFunnelResponse:
    """Return step-level funnel analysis for a survey.

    Args:
        survey_id: Survey identifier
        start_date: Optional ISO datetime filter
        end_date: Optional ISO datetime filter
        db: Database session (injected)

    Returns:
        SurveyFunnelResponse with per-step counts and drop-off

    Raises:
        HTTPException 404: If survey_id not found
    """
    try:
        return get_survey_funnel(db, survey_id, start_date, end_date)
    except SurveyNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.get("/surveys/{survey_id}/responses", response_model=ResponseListResponse)
def survey_responses(
    survey_id: str,
    start_date: Optional[datetime] = Query(None),
    end_date: Optional[datetime] = Query(None),
    status: Optional[List[SessionStatus]] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=MAX_PAGE_SIZE),
    db: Session = Depends(get_db),
) -> ResponseListResponse:
    """Return one row per session of a survey, newest first.

    Args:
        survey_id: Survey identifier
        start_date: Optional ISO datetime filter on session start
        end_date: Optional ISO datetime filter on session start
        status: Optional status filter; repeat the parameter for more than one
        page: Page number, starting at 1
        page_size: Rows per page
        db: Database session (injected)

    Raises:
        HTTPException 404: If survey_id not found
    """
    try:
        return list_responses(
            db, survey_id, start_date, end_date, status, page, page_size
        )
    except SurveyNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.get("/sessions/{session_id}", response_model=ResponseDetail)
def session_detail(session_id: int, db: Session = Depends(get_db)) -> ResponseDetail:
    """Return one session with every message it received.

    Raises:
        HTTPException 404: If no session has this ID
    """
    try:
        return get_response_detail(db, session_id)
    except SessionNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.get("/surveys/{survey_id}/export")
def survey_export(
    survey_id: str,
    format: str = Query("csv", pattern="^(csv|json|xlsx)$"),  # noqa: A002
    start_date: Optional[datetime] = Query(None),
    end_date: Optional[datetime] = Query(None),
    db: Session = Depends(get_db),
) -> Response:
    """Export survey sessions in CSV, JSON, or XLSX format.

    Each row is one session, with one column per answer (stored values).

    Args:
        survey_id: Survey identifier
        format: Export format — one of csv, json, xlsx (default: csv)
        start_date: Optional ISO datetime filter
        end_date: Optional ISO datetime filter
        db: Database session (injected)

    Returns:
        File download response with appropriate Content-Type and Content-Disposition

    Raises:
        HTTPException 404: If survey_id not found
    """
    try:
        columns, rows = get_export_rows(db, survey_id, start_date, end_date)
    except SurveyNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))

    filename_base = f"survey_{survey_id}_export"
    records = [export_record(row, columns) for row in rows]

    if format == "csv":
        output = io.StringIO()
        writer = csv.DictWriter(output, fieldnames=export_headers(columns))
        writer.writeheader()
        for record in records:
            writer.writerow({k: "" if v is None else v for k, v in record.items()})
        return StreamingResponse(
            io.BytesIO(output.getvalue().encode("utf-8")),
            media_type="text/csv",
            headers={
                "Content-Disposition": f'attachment; filename="{filename_base}.csv"'
            },
        )

    elif format == "json":
        return Response(
            content=json.dumps(records, indent=2).encode("utf-8"),
            media_type="application/json",
            headers={
                "Content-Disposition": f'attachment; filename="{filename_base}.json"'
            },
        )

    else:  # xlsx
        xlsx_bytes = generate_xlsx(columns, rows)
        return StreamingResponse(
            io.BytesIO(xlsx_bytes),
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={
                "Content-Disposition": f'attachment; filename="{filename_base}.xlsx"'
            },
        )
