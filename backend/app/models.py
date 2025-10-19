from __future__ import annotations

from datetime import datetime
from enum import Enum

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Enum as SAEnum,
    Float,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship, Mapped, mapped_column

from .database import Base


class InterestEventType(str, Enum):
    VIEW = "view"
    CLICK = "click"
    SHORTLIST = "shortlist"
    APPLY_START = "apply_start"


class Student(Base):
    __tablename__ = "students"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    email: Mapped[str] = mapped_column(String, unique=True, index=True)
    name: Mapped[str] = mapped_column(String)
    phone: Mapped[str | None] = mapped_column(String, nullable=True)
    state: Mapped[str | None] = mapped_column(String, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    applications: Mapped[list[Application]] = relationship("Application", back_populates="student")


class Stream(Base):
    __tablename__ = "streams"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String, unique=True, index=True)
    name: Mapped[str] = mapped_column(String, index=True)
    description: Mapped[str | None] = mapped_column(String, nullable=True)

    programs: Mapped[list[Program]] = relationship("Program", back_populates="stream")


class College(Base):
    __tablename__ = "colleges"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String, unique=True)
    city: Mapped[str | None] = mapped_column(String, nullable=True)
    state: Mapped[str | None] = mapped_column(String, nullable=True)

    programs: Mapped[list[Program]] = relationship("Program", back_populates="college")


class Program(Base):
    __tablename__ = "programs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    college_id: Mapped[int] = mapped_column(ForeignKey("colleges.id"))
    stream_id: Mapped[int] = mapped_column(ForeignKey("streams.id"))
    total_seats: Mapped[int] = mapped_column(Integer, default=60)

    college: Mapped[College] = relationship("College", back_populates="programs")
    stream: Mapped[Stream] = relationship("Stream", back_populates="programs")
    preferences: Mapped[list[Preference]] = relationship("Preference", back_populates="program")


class ApplicationStatus(str, Enum):
    DRAFT = "draft"
    SUBMITTED = "submitted"
    VERIFIED = "verified"
    REJECTED = "rejected"


class AllocationStatus(str, Enum):
    NONE = "none"
    OFFERED = "offered"
    ACCEPTED = "accepted"
    REJECTED = "rejected"


class Application(Base):
    __tablename__ = "applications"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id"), index=True)

    exam_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    grade_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    final_score: Mapped[float | None] = mapped_column(Float, nullable=True)

    status: Mapped[ApplicationStatus] = mapped_column(SAEnum(ApplicationStatus), default=ApplicationStatus.DRAFT)
    merit_rank: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)

    submitted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    allocated_program_id: Mapped[int | None] = mapped_column(ForeignKey("programs.id"), nullable=True)
    allocation_status: Mapped[AllocationStatus] = mapped_column(
        SAEnum(AllocationStatus), default=AllocationStatus.NONE
    )
    allocation_round: Mapped[int | None] = mapped_column(Integer, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    student: Mapped[Student] = relationship("Student", back_populates="applications")
    documents: Mapped[list[Document]] = relationship("Document", back_populates="application")
    preferences: Mapped[list[Preference]] = relationship("Preference", back_populates="application", order_by="Preference.preference_order")


class Document(Base):
    __tablename__ = "documents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    application_id: Mapped[int] = mapped_column(ForeignKey("applications.id"), index=True)
    doc_type: Mapped[str] = mapped_column(String)
    filename: Mapped[str] = mapped_column(String)
    storage_path: Mapped[str] = mapped_column(String)
    verified: Mapped[bool] = mapped_column(Boolean, default=False)
    verified_by: Mapped[str | None] = mapped_column(String, nullable=True)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    application: Mapped[Application] = relationship("Application", back_populates="documents")


class Preference(Base):
    __tablename__ = "preferences"
    __table_args__ = (
        UniqueConstraint("application_id", "preference_order", name="uq_app_pref_order"),
        UniqueConstraint("application_id", "program_id", name="uq_app_program_unique"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    application_id: Mapped[int] = mapped_column(ForeignKey("applications.id"), index=True)
    program_id: Mapped[int] = mapped_column(ForeignKey("programs.id"), index=True)
    preference_order: Mapped[int] = mapped_column(Integer)

    application: Mapped[Application] = relationship("Application", back_populates="preferences")
    program: Mapped[Program] = relationship("Program", back_populates="preferences")


class InterestEvent(Base):
    __tablename__ = "interest_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    student_id: Mapped[int | None] = mapped_column(ForeignKey("students.id"), nullable=True)
    session_id: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    stream_id: Mapped[int] = mapped_column(ForeignKey("streams.id"), index=True)
    event_type: Mapped[InterestEventType] = mapped_column(SAEnum(InterestEventType))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)


class SeatAllocation(Base):
    __tablename__ = "seat_allocations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    round: Mapped[int] = mapped_column(Integer, index=True)
    program_id: Mapped[int] = mapped_column(ForeignKey("programs.id"), index=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id"), index=True)
    status: Mapped[str] = mapped_column(String, default="offered")
    allocated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
