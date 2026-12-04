from sqlalchemy import update, select
from sqlalchemy.orm import Session
from entities.measurement import MeasurementSession, MeasurementSnapshot


def claim_capture(db: Session, session_id: int) -> bool:
    result = db.execute(update(MeasurementSession).where(
        MeasurementSession.id == session_id,
        MeasurementSession.status == "IN_PROGRESS",
        MeasurementSession.capture_status == "NOT_CAPTURED",
    ).values(capture_status="CAPTURING"))
    db.commit()
    return result.rowcount == 1


def get_snapshot(db: Session, session_id: int):
    return db.scalar(select(MeasurementSnapshot).where(MeasurementSnapshot.session_id == session_id))
