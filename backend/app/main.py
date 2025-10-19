from __future__ import annotations

import asyncio
from typing import Any

from fastapi import Depends, FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from fastapi.websockets import WebSocket, WebSocketDisconnect
from sqlalchemy.orm import Session

from .database import Base, engine, get_db
from . import models, schemas

app = FastAPI(title="Smart Admission Management System")

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# Simple in-memory analytics broadcaster
class AnalyticsBroadcaster:
    def __init__(self) -> None:
        self._clients: set[WebSocket] = set()
        self._lock = asyncio.Lock()

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        async with self._lock:
            self._clients.add(websocket)

    async def disconnect(self, websocket: WebSocket) -> None:
        async with self._lock:
            self._clients.discard(websocket)

    async def broadcast(self, payload: dict[str, Any]) -> None:
        async with self._lock:
            clients = list(self._clients)
        to_remove: list[WebSocket] = []
        for ws in clients:
            try:
                await ws.send_json(payload)
            except Exception:
                to_remove.append(ws)
        for ws in to_remove:
            async with self._lock:
                self._clients.discard(ws)


broadcaster = AnalyticsBroadcaster()


@app.on_event("startup")
def on_startup() -> None:
    Base.metadata.create_all(bind=engine)
    # Seed a few default streams and a college if empty
    with next(get_db()) as db:
        if db.query(models.Stream).count() == 0:
            default_streams = [
                ("CSE", "Computer Science and Engineering"),
                ("ECE", "Electronics and Communication Engineering"),
                ("ME", "Mechanical Engineering"),
                ("CE", "Civil Engineering"),
                ("EE", "Electrical Engineering"),
                ("AIML", "Artificial Intelligence and ML"),
            ]
            for code, name in default_streams:
                db.add(models.Stream(code=code, name=name))
            db.commit()
        if db.query(models.College).count() == 0:
            college = models.College(name="Global Institute of Technology", city="CityX", state="StateY")
            db.add(college)
            db.commit()
            db.refresh(college)
            # Create one program per stream
            streams = db.query(models.Stream).all()
            for s in streams:
                db.add(models.Program(college_id=college.id, stream_id=s.id, total_seats=60))
            db.commit()


# Utility functions

def compute_final_score(exam_score: float | None, grade_score: float | None) -> float | None:
    if exam_score is None and grade_score is None:
        return None
    exam = exam_score or 0.0
    grade = grade_score or 0.0
    return round(0.7 * exam + 0.3 * grade, 2)


# Routes: Students
@app.post("/students", response_model=schemas.StudentRead)
def create_student(payload: schemas.StudentCreate, db: Session = Depends(get_db)):
    existing = db.query(models.Student).filter_by(email=payload.email).first()
    if existing:
        raise HTTPException(status_code=400, detail="Email already registered")
    student = models.Student(email=payload.email, name=payload.name, phone=payload.phone, state=payload.state)
    db.add(student)
    db.commit()
    db.refresh(student)
    return student


@app.get("/students/{student_id}", response_model=schemas.StudentRead)
def get_student(student_id: int, db: Session = Depends(get_db)):
    student = db.get(models.Student, student_id)
    if not student:
        raise HTTPException(status_code=404, detail="Student not found")
    return student


# Routes: Streams, Colleges, Programs
@app.get("/streams", response_model=list[schemas.StreamRead])
def list_streams(db: Session = Depends(get_db)):
    return db.query(models.Stream).all()


@app.get("/colleges", response_model=list[schemas.CollegeRead])
def list_colleges(db: Session = Depends(get_db)):
    return db.query(models.College).all()


@app.get("/programs", response_model=list[schemas.ProgramRead])
def list_programs(db: Session = Depends(get_db)):
    return db.query(models.Program).all()


# Routes: Applications
@app.post("/applications", response_model=schemas.ApplicationRead)
def create_application(payload: schemas.ApplicationCreate, db: Session = Depends(get_db)):
    student = db.get(models.Student, payload.student_id)
    if not student:
        raise HTTPException(status_code=404, detail="Student not found")
    final_score = compute_final_score(payload.exam_score, payload.grade_score)
    app_row = models.Application(
        student_id=payload.student_id,
        exam_score=payload.exam_score,
        grade_score=payload.grade_score,
        final_score=final_score,
        status=models.ApplicationStatus.DRAFT,
    )
    db.add(app_row)
    db.commit()
    db.refresh(app_row)
    return app_row


@app.get("/applications/{application_id}", response_model=schemas.ApplicationRead)
def get_application(application_id: int, db: Session = Depends(get_db)):
    app_row = db.get(models.Application, application_id)
    if not app_row:
        raise HTTPException(status_code=404, detail="Application not found")
    return app_row


@app.post("/applications/{application_id}/submit", response_model=schemas.ApplicationRead)
def submit_application(application_id: int, db: Session = Depends(get_db)):
    app_row = db.get(models.Application, application_id)
    if not app_row:
        raise HTTPException(status_code=404, detail="Application not found")
    app_row.status = models.ApplicationStatus.SUBMITTED
    from datetime import datetime as _dt

    app_row.submitted_at = _dt.utcnow()
    db.commit()
    db.refresh(app_row)
    return app_row


@app.post("/applications/{application_id}/verify", response_model=schemas.ApplicationRead)
def verify_application(application_id: int, db: Session = Depends(get_db)):
    app_row = db.get(models.Application, application_id)
    if not app_row:
        raise HTTPException(status_code=404, detail="Application not found")
    # naive rule: if at least one doc verified, mark verified
    any_verified = (
        db.query(models.Document)
        .filter(models.Document.application_id == application_id, models.Document.verified == True)  # noqa: E712
        .count()
        > 0
    )
    if not any_verified:
        raise HTTPException(status_code=400, detail="No verified documents found")
    from datetime import datetime as _dt

    app_row.status = models.ApplicationStatus.VERIFIED
    app_row.verified_at = _dt.utcnow()
    db.commit()
    db.refresh(app_row)
    return app_row


# Routes: Document upload + verify
import os

UPLOAD_DIR = "backend/uploads"
os.makedirs(UPLOAD_DIR, exist_ok=True)


@app.post("/applications/{application_id}/documents", response_model=schemas.DocumentUploadResponse)
async def upload_document(
    application_id: int,
    doc_type: str,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    app_row = db.get(models.Application, application_id)
    if not app_row:
        raise HTTPException(status_code=404, detail="Application not found")
    file_path = os.path.join(UPLOAD_DIR, file.filename)
    content = await file.read()
    with open(file_path, "wb") as f:
        f.write(content)
    doc = models.Document(
        application_id=application_id,
        doc_type=doc_type,
        filename=file.filename,
        storage_path=file_path,
        verified=False,
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)
    return doc


@app.post("/documents/{document_id}/verify", response_model=schemas.DocumentUploadResponse)
def verify_document(document_id: int, verifier: str = "admin", db: Session = Depends(get_db)):
    doc = db.get(models.Document, document_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")
    from datetime import datetime as _dt

    doc.verified = True
    doc.verified_by = verifier
    doc.verified_at = _dt.utcnow()
    db.commit()
    db.refresh(doc)
    return doc


# Routes: Preferences
@app.post("/applications/{application_id}/preferences")
def set_preferences(application_id: int, payload: schemas.PreferencesSetRequest, db: Session = Depends(get_db)):
    app_row = db.get(models.Application, application_id)
    if not app_row:
        raise HTTPException(status_code=404, detail="Application not found")
    # clear existing
    db.query(models.Preference).filter(models.Preference.application_id == application_id).delete()
    for item in payload.items:
        db.add(
            models.Preference(
                application_id=application_id,
                program_id=item.program_id,
                preference_order=item.preference_order,
            )
        )
    db.commit()
    return {"status": "ok"}


@app.get("/applications/{application_id}/preferences", response_model=list[schemas.PreferenceItem])
def get_preferences(application_id: int, db: Session = Depends(get_db)):
    prefs = (
        db.query(models.Preference)
        .filter(models.Preference.application_id == application_id)
        .order_by(models.Preference.preference_order)
        .all()
    )
    return [schemas.PreferenceItem(program_id=p.program_id, preference_order=p.preference_order) for p in prefs]


# Routes: Interest + Analytics
@app.post("/interest")
def log_interest(payload: schemas.InterestEventCreate, db: Session = Depends(get_db)):
    stream = db.get(models.Stream, payload.stream_id)
    if not stream:
        raise HTTPException(status_code=404, detail="Stream not found")
    event = models.InterestEvent(
        student_id=payload.student_id,
        session_id=payload.session_id,
        stream_id=payload.stream_id,
        event_type=payload.event_type,
    )
    db.add(event)
    db.commit()

    # Fire-and-forget broadcast
    async def _notify() -> None:
        await broadcaster.broadcast({"type": "interest_event", "stream_id": stream.id, "event_type": payload.event_type})

    asyncio.create_task(_notify())
    return {"status": "ok"}


@app.get("/analytics/trending", response_model=schemas.TrendingResponse)
def analytics_trending(db: Session = Depends(get_db)):
    from sqlalchemy import func

    q = (
        db.query(models.Stream.id, models.Stream.name, models.Stream.code, func.count(models.InterestEvent.id))
        .join(models.InterestEvent, models.Stream.id == models.InterestEvent.stream_id)
        .group_by(models.Stream.id)
        .order_by(func.count(models.InterestEvent.id).desc())
    )
    rows = q.all()
    total = sum(r[3] for r in rows)
    top = [
        schemas.TrendingStreamItem(stream_id=r[0], name=r[1], code=r[2], count=r[3])
        for r in rows
    ]
    return schemas.TrendingResponse(total_events=total, top_streams=top)


@app.get("/analytics/funnel", response_model=schemas.FunnelResponse)
def analytics_funnel(db: Session = Depends(get_db)):
    from sqlalchemy import func

    views = (
        db.query(func.count(models.InterestEvent.id))
        .filter(models.InterestEvent.event_type == models.InterestEventType.VIEW)
        .scalar()
        or 0
    )
    apply_starts = (
        db.query(func.count(models.InterestEvent.id))
        .filter(models.InterestEvent.event_type == models.InterestEventType.APPLY_START)
        .scalar()
        or 0
    )
    submissions = db.query(models.Application).filter(models.Application.status.in_([models.ApplicationStatus.SUBMITTED, models.ApplicationStatus.VERIFIED])).count()
    verified = db.query(models.Application).filter(models.Application.status == models.ApplicationStatus.VERIFIED).count()
    offered = db.query(models.Application).filter(models.Application.allocation_status == models.AllocationStatus.OFFERED).count()
    accepted = db.query(models.Application).filter(models.Application.allocation_status == models.AllocationStatus.ACCEPTED).count()
    return schemas.FunnelResponse(
        views=views,
        apply_starts=apply_starts,
        submissions=submissions,
        verified=verified,
        offered=offered,
        accepted=accepted,
    )


# Routes: Merit
@app.post("/merit/generate")
def generate_merit(db: Session = Depends(get_db)):
    from sqlalchemy import desc

    # compute final scores for all submitted/verified applications
    apps = db.query(models.Application).filter(models.Application.status.in_([models.ApplicationStatus.SUBMITTED, models.ApplicationStatus.VERIFIED])).all()
    for a in apps:
        a.final_score = compute_final_score(a.exam_score, a.grade_score) or 0.0
    db.commit()

    ranked = db.query(models.Application).filter(models.Application.status.in_([models.ApplicationStatus.SUBMITTED, models.ApplicationStatus.VERIFIED])).order_by(desc(models.Application.final_score), models.Application.created_at).all()
    rank = 1
    for a in ranked:
        a.merit_rank = rank
        rank += 1
    db.commit()
    return {"count": len(ranked)}


@app.get("/merit", response_model=list[schemas.MeritItem])
def list_merit(db: Session = Depends(get_db)):
    apps = (
        db.query(models.Application)
        .filter(models.Application.merit_rank.is_not(None))
        .order_by(models.Application.merit_rank)
        .all()
    )
    return [
        schemas.MeritItem(
            application_id=a.id,
            student_id=a.student_id,
            final_score=a.final_score or 0.0,
            merit_rank=a.merit_rank or 0,
        )
        for a in apps
    ]


# Routes: Seat Allocation
@app.post("/allocation/run", response_model=schemas.SeatAllocationRunResponse)
def allocation_run(payload: schemas.SeatAllocationRequest, db: Session = Depends(get_db)):
    round_no = payload.round
    # Build seat availability map
    from collections import defaultdict

    program_seats: dict[int, int] = {}
    for p in db.query(models.Program).all():
        # seats remaining = total - already allocated (accepted or offered in current/prev rounds)
        already = (
            db.query(models.Application)
            .filter(models.Application.allocated_program_id == p.id, models.Application.allocation_status.in_([models.AllocationStatus.OFFERED, models.AllocationStatus.ACCEPTED]))
            .count()
        )
        program_seats[p.id] = max(p.total_seats - already, 0)

    # Iterate merit order
    candidates = (
        db.query(models.Application)
        .filter(models.Application.merit_rank.is_not(None))
        .order_by(models.Application.merit_rank)
        .all()
    )

    allocated_items: list[schemas.SeatAllocationItem] = []

    for app_row in candidates:
        if app_row.allocation_status in [models.AllocationStatus.ACCEPTED]:
            continue
        # If already offered in previous rounds and not accepted, re-try only higher prefs in this round
        prefs = (
            db.query(models.Preference)
            .filter(models.Preference.application_id == app_row.id)
            .order_by(models.Preference.preference_order)
            .all()
        )
        for pref in prefs:
            if program_seats.get(pref.program_id, 0) <= 0:
                continue
            # allocate
            app_row.allocated_program_id = pref.program_id
            app_row.allocation_status = models.AllocationStatus.OFFERED
            app_row.allocation_round = round_no
            db.add(models.SeatAllocation(round=round_no, program_id=pref.program_id, student_id=app_row.student_id, status="offered"))
            program_seats[pref.program_id] -= 1
            allocated_items.append(
                schemas.SeatAllocationItem(student_id=app_row.student_id, program_id=pref.program_id, round=round_no, status="offered")
            )
            break
    db.commit()

    return schemas.SeatAllocationRunResponse(allocated=allocated_items, remaining_seats_by_program=program_seats)


# WebSocket for analytics
@app.websocket("/ws/analytics")
async def ws_analytics(websocket: WebSocket):
    await broadcaster.connect(websocket)
    try:
        while True:
            # Keep the connection alive; we don't require client messages
            await websocket.receive_text()
    except WebSocketDisconnect:
        await broadcaster.disconnect(websocket)


@app.get("/", response_class=HTMLResponse)
async def root():
    return """
    <html>
    <head><title>Smart Admission API</title></head>
    <body>
        <h1>Smart Admission Management System API</h1>
        <p>Backend is running. Try <code>/streams</code>, <code>/analytics/trending</code>, <code>/merit</code>.</p>
    </body>
    </html>
    """
