from typing import Optional

from fastapi import APIRouter
from pydantic import BaseModel

from backend.langgraph_agent import run_customer_support_graph

router = APIRouter()


class ChatRequest(BaseModel):
    message: str
    order_id: Optional[str] = None
    pending_intent: Optional[str] = None


class ChatResponse(BaseModel):
    intent: str
    response: str
    needs_order_id: bool = False
    pending_intent: Optional[str] = None
    language: str = "english"


@router.post("/chat", response_model=ChatResponse)
def chat_endpoint(payload: ChatRequest) -> ChatResponse:
    result = run_customer_support_graph(
        message=payload.message,
        order_id=payload.order_id,
        pending_intent=payload.pending_intent,
    )
    return ChatResponse(**result)
