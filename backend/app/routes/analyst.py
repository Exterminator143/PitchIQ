from fastapi import APIRouter

from app.agent.orchestrator import ask
from app.agent.schemas import AskRequest, Response

router = APIRouter(prefix="/api/agent")

@router.post("/ask", response_model=Response)
def ask_agent(request: AskRequest):
    return ask(request)

