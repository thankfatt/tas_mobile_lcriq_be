"""Persistence operations shared by master-data CRUD services."""
from sqlalchemy import select
from sqlalchemy.orm import Session


class MasterDataRepository:
    def list(self, db: Session, model, *, offset: int, limit: int, filters: dict | None = None):
        statement = select(model)
        for name, value in (filters or {}).items():
            if value is not None:
                statement = statement.where(getattr(model, name) == value)
        # Deterministic newest-first order so skip/limit pages are stable.
        statement = statement.order_by(model.id.desc())
        return db.scalars(statement.offset(offset).limit(limit)).all()

    @staticmethod
    def get(db: Session, model, row_id: int):
        return db.get(model, row_id)

    @staticmethod
    def add(db: Session, row):
        db.add(row)
        return row


master_data_repository = MasterDataRepository()
