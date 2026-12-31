from __future__ import annotations

from datetime import UTC, datetime
from threading import Lock
from uuid import uuid4

from fastapi import APIRouter, HTTPException, status

from .engine import preview_expense
from .models import ExpenseDraftInput, ExpensePreview, ExpenseRecord

router = APIRouter(prefix="/api/v1/expenses", tags=["expense drafts"])

_records: dict[str, ExpenseRecord] = {}
_records_lock = Lock()


@router.post("/preview", response_model=ExpensePreview)
def preview(draft: ExpenseDraftInput) -> ExpensePreview:
    return preview_expense(draft)


@router.post("", response_model=ExpenseRecord, status_code=status.HTTP_201_CREATED)
def create(draft: ExpenseDraftInput) -> ExpenseRecord:
    preview_result = preview_expense(draft)
    record = ExpenseRecord(
        **preview_result.model_dump(),
        id=str(uuid4()),
        created_at=datetime.now(UTC),
    )
    with _records_lock:
        _records[record.id] = record
    return record


@router.get("", response_model=list[ExpenseRecord])
def list_expenses() -> list[ExpenseRecord]:
    with _records_lock:
        return list(reversed(_records.values()))


@router.get("/{expense_id}", response_model=ExpenseRecord)
def get_expense(expense_id: str) -> ExpenseRecord:
    with _records_lock:
        record = _records.get(expense_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Expense draft not found")
    return record
