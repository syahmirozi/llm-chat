"""
LLM Chat API — FastAPI backend with Server-Sent Events streaming.

Architecture:
  POST /chat               → streams tokens via SSE (text/event-stream)
  GET  /sessions           → list all sessions (most-recent first)
  GET  /sessions/{id}      → get a single session with all messages
  DELETE /sessions/{id}    → delete a session and its messages

SSE Event types (JSON payload):
  {"type": "session",  "session_id": "..."}   ← always the first event
  {"type": "token",    "content":  "..."}      ← one per streamed token
  {"type": "done"}                             ← stream is finished
  {"type": "error",    "message": "..."}       ← if something goes wrong
"""

import json
import os
import uuid
from typing import AsyncGenerator

import anthropic
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session as DBSession

try:
    import openai
except ImportError:
    openai = None

try:
    import requests
except ImportError:
    requests = None

from database import get_db, init_db
from models import Message, Session

# ---------------------------------------------------------------------------
# App setup
# ---------------------------------------------------------------------------

app = FastAPI(
    title="LLM Chat API",
    description="Streaming chat with session management",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],         # Tighten in production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*", "X-API-Key", "X-Provider"],
)

# Anthropic client — will be created dynamically with user API keys
# anthropic_client = anthropic.Anthropic(api_key=os.getenv("ANTHROPIC_API_KEY", ""))

SYSTEM_PROMPT = (
    "You are a helpful, knowledgeable, and friendly AI assistant. "
    "Be concise but thorough. Format code blocks with Markdown fences."
)


@app.on_event("startup")
async def startup_event():
    init_db()


# ---------------------------------------------------------------------------
# Pydantic schemas
# ---------------------------------------------------------------------------

class ChatRequest(BaseModel):
    session_id: str | None = None   # omit to start a new session
    message: str
    provider: str = "openrouter"    # default to openrouter


class SessionOut(BaseModel):
    id: str
    title: str | None
    created_at: str
    updated_at: str
    message_count: int
    preview: str

    class Config:
        from_attributes = True


class MessageOut(BaseModel):
    id: int
    role: str
    content: str
    created_at: str

    class Config:
        from_attributes = True


class SessionDetailOut(BaseModel):
    id: str
    title: str | None
    created_at: str
    updated_at: str
    messages: list[MessageOut]


# ---------------------------------------------------------------------------
# SSE helper
# ---------------------------------------------------------------------------

def sse(payload: dict) -> str:
    """Encode a dict as an SSE data line."""
    return f"data: {json.dumps(payload)}\n\n"


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@app.post(
    "/chat",
    summary="Send a message and stream the LLM reply token-by-token",
    responses={200: {"content": {"text/event-stream": {}}}},
)
async def chat(request: ChatRequest, req: Request, db: DBSession = Depends(get_db)):
    """
    Main streaming endpoint.

    Flow:
    1. Resolve or create the chat session in SQLite.
    2. Persist the user's message.
    3. Fetch the full conversation history and feed it to the selected LLM provider.
    4. Stream tokens back via SSE, then persist the completed assistant reply.
    """

    # Get API key and provider from headers
    api_key = req.headers.get("X-API-Key")
    provider = req.headers.get("X-Provider") or request.provider

    if not api_key:
        raise HTTPException(status_code=400, detail="X-API-Key header is required")

    if provider not in ["openai", "openrouter", "anthropic"]:
        raise HTTPException(status_code=400, detail="Invalid provider. Must be one of: openai, openrouter, anthropic")

    # --- 1. Resolve session ---------------------------------------------------
    if request.session_id:
        session = db.query(Session).filter(Session.id == request.session_id).first()
        if not session:
            raise HTTPException(status_code=404, detail="Session not found")
    else:
        session = Session(id=str(uuid.uuid4()))
        db.add(session)
        db.commit()
        db.refresh(session)

    session_id = session.id

    # --- 2. Persist user message ----------------------------------------------
    user_message = Message(
        session_id=session_id,
        role="user",
        content=request.message,
    )
    db.add(user_message)

    # Auto-generate session title from first user message
    if session.title is None:
        session.title = (
            request.message[:60] + "…" if len(request.message) > 60 else request.message
        )

    db.commit()

    # --- 3. Build conversation history ----------------------------------------
    history = (
        db.query(Message)
        .filter(Message.session_id == session_id)
        .order_by(Message.created_at)
        .all()
    )
    messages_payload = [{"role": m.role, "content": m.content} for m in history]

    # --- 4. Stream from selected provider -----------------------------------
    async def event_generator() -> AsyncGenerator[str, None]:
        full_response = ""

        # First event: give the client the session ID (useful for new sessions)
        yield sse({"type": "session", "session_id": session_id})

        try:
            if provider == "anthropic":
                # Use Anthropic client
                client = anthropic.Anthropic(api_key=api_key)
                with client.messages.stream(
                    model="claude-3-5-sonnet-20241022",
                    max_tokens=2048,
                    system=SYSTEM_PROMPT,
                    messages=messages_payload,
                ) as stream:
                    for token in stream.text_stream:
                        full_response += token
                        yield sse({"type": "token", "content": token})

            elif provider == "openai":
                if not openai:
                    raise HTTPException(status_code=500, detail="OpenAI library not installed")
                client = openai.OpenAI(api_key=api_key)
                stream = client.chat.completions.create(
                    model="gpt-4",
                    messages=[{"role": "system", "content": SYSTEM_PROMPT}] + messages_payload,
                    max_tokens=2048,
                    stream=True,
                )
                for chunk in stream:
                    if chunk.choices[0].delta.content:
                        token = chunk.choices[0].delta.content
                        full_response += token
                        yield sse({"type": "token", "content": token})

            elif provider == "openrouter":
                if not requests:
                    raise HTTPException(status_code=500, detail="requests library not installed")

                # Convert messages to OpenRouter format
                or_messages = [{"role": "system", "content": SYSTEM_PROMPT}] + messages_payload

                response = requests.post(
                    "https://openrouter.ai/api/v1/chat/completions",
                    headers={
                        "Authorization": f"Bearer {api_key}",
                        "Content-Type": "application/json",
                    },
                    json={
                        "model": "anthropic/claude-3.5-sonnet",
                        "messages": or_messages,
                        "max_tokens": 2048,
                        "stream": True,
                    },
                    stream=True,
                )

                if response.status_code != 200:
                    raise HTTPException(status_code=response.status_code, detail="OpenRouter API error")

                for line in response.iter_lines():
                    if line:
                        line = line.decode('utf-8')
                        if line.startswith('data: '):
                            if line == 'data: [DONE]':
                                break
                            try:
                                data = json.loads(line[6:])
                                if 'choices' in data and data['choices'][0]['delta'].get('content'):
                                    token = data['choices'][0]['delta']['content']
                                    full_response += token
                                    yield sse({"type": "token", "content": token})
                            except json.JSONDecodeError:
                                continue

        except Exception as exc:
            yield sse({"type": "error", "message": str(exc)})
            return

        # Persist the completed assistant reply
        assistant_message = Message(
            session_id=session_id,
            role="assistant",
            content=full_response,
        )
        # Open a fresh DB session for the background write
        # (the request-scoped session may be closed by the time streaming ends)
        from database import SessionLocal
        with SessionLocal() as write_db:
            write_db.add(assistant_message)
            write_db.commit()

        yield sse({"type": "done"})

    return StreamingResponse(event_generator(), media_type="text/event-stream")


@app.get(
    "/sessions",
    response_model=list[SessionOut],
    summary="List all chat sessions (most recent first)",
)
def list_sessions(db: DBSession = Depends(get_db)):
    sessions = db.query(Session).order_by(Session.updated_at.desc()).all()
    result = []
    for s in sessions:
        msg_count = db.query(Message).filter(Message.session_id == s.id).count()
        first_user = (
            db.query(Message)
            .filter(Message.session_id == s.id, Message.role == "user")
            .order_by(Message.created_at)
            .first()
        )
        result.append(
            SessionOut(
                id=s.id,
                title=s.title,
                created_at=s.created_at.isoformat(),
                updated_at=s.updated_at.isoformat(),
                message_count=msg_count,
                preview=(
                    (first_user.content[:80] + "…")
                    if first_user and len(first_user.content) > 80
                    else (first_user.content if first_user else "Empty session")
                ),
            )
        )
    return result


@app.get(
    "/sessions/{session_id}",
    response_model=SessionDetailOut,
    summary="Fetch a session and its full message history",
)
def get_session(session_id: str, db: DBSession = Depends(get_db)):
    session = db.query(Session).filter(Session.id == session_id).first()
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    messages = (
        db.query(Message)
        .filter(Message.session_id == session_id)
        .order_by(Message.created_at)
        .all()
    )

    return SessionDetailOut(
        id=session.id,
        title=session.title,
        created_at=session.created_at.isoformat(),
        updated_at=session.updated_at.isoformat(),
        messages=[
            MessageOut(
                id=m.id,
                role=m.role,
                content=m.content,
                created_at=m.created_at.isoformat(),
            )
            for m in messages
        ],
    )


@app.delete("/sessions/{session_id}", summary="Delete a session and all its messages")
def delete_session(session_id: str, db: DBSession = Depends(get_db)):
    session = db.query(Session).filter(Session.id == session_id).first()
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    db.delete(session)
    db.commit()
    return {"deleted": session_id}


@app.get("/health", summary="Health check")
def health():
    return {"status": "ok"}
