from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import List, Optional

from pydantic import BaseModel, Field

from .models import ApplicationStatus, AllocationStatus, InterestEventType


# Core Schemas
class StudentCreate(BaseModel):
    email: str
    name: str
    phone: Optional[str] = None
    state: Optional[str] = None


class StudentRead(BaseModel):
    id: int
    email: str
    name: str
    phone: Optional[str]
    state: Optional[str]
    created_at: datetime

    class Config:
        from_attributes = True


class StreamCreate(BaseModel):
    code: str
    name: str
    description: Optional[str] = None


class StreamRead(BaseModel):
    id: int
    code: str
    name: str
    description: Optional[str]

    class Config:
        from_attributes = True


class CollegeCreate(BaseModel):
    name: str
    city: Optional[str] = None
    state: Optional[str] = None


class CollegeRead(BaseModel):
    id: int
    name: str
    city: Optional[str]
    state: Optional[str]

    class Config:
        from_attributes = True


class ProgramCreate(BaseModel):
    college_id: int
    stream_id: int
    total_seats: int = 60


class ProgramRead(BaseModel):
    id: int
    college_id: int
    stream_id: int
    total_seats: int

    class Config:
        from_attributes = True


class ApplicationCreate(BaseModel):
    student_id: int
    exam_score: Optional[float] = Field(default=None, ge=0, le=100)
    grade_score: Optional[float] = Field(default=None, ge=0, le=100)


class ApplicationRead(BaseModel):
    id: int
    student_id: int
    exam_score: Optional[float]
    grade_score: Optional[float]
    final_score: Optional[float]
    status: ApplicationStatus
    merit_rank: Optional[int]
    submitted_at: Optional[datetime]
    verified_at: Optional[datetime]
    allocated_program_id: Optional[int]
    allocation_status: AllocationStatus
    allocation_round: Optional[int]
    created_at: datetime

    class Config:
        from_attributes = True


class DocumentUploadResponse(BaseModel):
    id: int
    application_id: int
    doc_type: str
    filename: str
    storage_path: str
    verified: bool

    class Config:
        from_attributes = True


class PreferenceItem(BaseModel):
    program_id: int
    preference_order: int


class PreferencesSetRequest(BaseModel):
    items: List[PreferenceItem]


class InterestEventCreate(BaseModel):
    student_id: Optional[int] = None
    session_id: Optional[str] = None
    stream_id: int
    event_type: InterestEventType


# Analytics Schemas
class TrendingStreamItem(BaseModel):
    stream_id: int
    name: str
    code: str
    count: int


class TrendingResponse(BaseModel):
    total_events: int
    top_streams: List[TrendingStreamItem]


class FunnelResponse(BaseModel):
    views: int
    apply_starts: int
    submissions: int
    verified: int
    offered: int
    accepted: int


class MeritItem(BaseModel):
    application_id: int
    student_id: int
    final_score: float
    merit_rank: int


class SeatAllocationRequest(BaseModel):
    round: int


class SeatAllocationItem(BaseModel):
    student_id: int
    program_id: int
    round: int
    status: str


class SeatAllocationRunResponse(BaseModel):
    allocated: List[SeatAllocationItem]
    remaining_seats_by_program: dict[int, int]
