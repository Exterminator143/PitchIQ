"""One-use approval receipts for browser-local saved-analysis deletion."""

from dataclasses import dataclass
from hmac import compare_digest
from threading import Lock
from time import monotonic
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.safety import Safety, classify

router = APIRouter(prefix="/api/approvals")
TTL = 180
LIMIT = 256
LOCK = Lock()

class ProposedAction(BaseModel):
    action: str = Field(max_length=60)
    session: str = Field(pattern=r"^[a-f0-9]{64}$")
    analysis_id: UUID
    revision: str = Field(pattern=r"^[a-f0-9]{64}$")
    title: str = Field(min_length=1, max_length=1400)

class Decision(ProposedAction):
    decision: Literal["approve", "reject"]

@dataclass(frozen=True)
class Pending:
    action: ProposedAction
    expires: float

PENDING: dict[UUID, Pending] = {}

@router.post("", status_code=201)
def propose(request: ProposedAction):
    if classify(request.action) is not Safety.APPROVAL:
        raise HTTPException(403, "This action cannot be authorized through approvals.")
    with LOCK:
        now = monotonic()
        for key in [key for key, value in PENDING.items() if value.expires <= now]:
            del PENDING[key]
        if len(PENDING) >= LIMIT:
            raise HTTPException(429, "Too many pending approvals. Try again shortly.")
        approval_id = uuid4()
        PENDING[approval_id] = Pending(request, now + TTL)
    return {"approval_id": approval_id, "status": "awaiting approval", "action": request.action,
            "analysis_id": request.analysis_id, "title": request.title, "expires_in": TTL,
            "consequence": "Permanently remove this saved snapshot from this browser's Saved Analyses."}

@router.post("/{approval_id}/decision")
def decide(approval_id: UUID, request: Decision):
    with LOCK:
        entry = PENDING.get(approval_id)
        if not entry or entry.expires <= monotonic():
            PENDING.pop(approval_id, None)
            raise HTTPException(410, "This approval has expired or was already used.")
        original = entry.action
        if not compare_digest(original.session, request.session) or any(
            getattr(original, key) != getattr(request, key) for key in ("action", "analysis_id", "revision", "title")
        ):
            raise HTTPException(403, "The approval does not match this session and snapshot.")
        del PENDING[approval_id]
    return {"status": "completed" if request.decision == "approve" else "rejected",
            "action": original.action, "analysis_id": original.analysis_id, "revision": original.revision,
            "approval_id": approval_id, "authorized": request.decision == "approve"}

