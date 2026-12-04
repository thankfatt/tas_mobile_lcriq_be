"""Business operations for master-data CRUD, independent of HTTP routing."""
from datetime import date, datetime
from decimal import Decimal
from typing import Any
from enum import Enum

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from repositories.master_data_repository import master_data_repository


def _primitive(value: Any) -> Any:
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, dict):
        return {str(key): _primitive(item) for key, item in value.items()}
    if isinstance(value, (tuple, list, set)):
        return [_primitive(item) for item in value]
    return value


class MasterDataService:
    def __init__(self, repository=master_data_repository):
        self.repository = repository

    @staticmethod
    def serialize(row: Any) -> dict:
        values = {column.name: getattr(row, column.name) for column in row.__table__.columns
                  if column.name != "password_hash"}
        return _primitive(values)

    @staticmethod
    def commit(db: Session):
        try:
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            original = getattr(exc, "orig", None)
            args = getattr(original, "args", ())
            error_code = args[0] if args and isinstance(args[0], int) else None
            message = str(original or exc).lower()
            if error_code == 1062 or "unique constraint failed" in message or "duplicate entry" in message:
                detail = "Giá trị định danh đã tồn tại. Hãy dùng mã khác."
            elif error_code == 1452 or "foreign key constraint" in message:
                detail = "Một ID tham chiếu không tồn tại; hãy kiểm tra các ID liên quan."
            else:
                detail = "Dữ liệu vi phạm ràng buộc cơ sở dữ liệu."
            raise HTTPException(409, detail) from exc

    def list(self, db: Session, model, *, offset: int, limit: int, filters=None):
        rows = self.repository.list(db, model, offset=offset, limit=limit, filters=filters)
        return {"items": [self.serialize(row) for row in rows], "skip": offset, "limit": limit}

    def create(self, db: Session, model, values: dict):
        row = self.repository.add(db, model(**values))
        self.commit(db)
        db.refresh(row)
        return self.serialize(row)

    def get(self, db: Session, model, row_id: int):
        row = self.repository.get(db, model, row_id)
        if row is None:
            raise HTTPException(404, "Record not found")
        return self.serialize(row)

    def patch(self, db: Session, model, row_id: int, values: dict):
        row = self.repository.get(db, model, row_id)
        if row is None:
            raise HTTPException(404, "Record not found")
        for key, value in values.items():
            setattr(row, key, value)
        self.commit(db)
        db.refresh(row)
        return self.serialize(row)


master_data_service = MasterDataService()
