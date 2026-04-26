# Synapse — LLM Chat Interface

A streaming chat application built with **FastAPI** + **Anthropic Claude** + **SQLite**, featuring real-time token streaming via Server-Sent Events (SSE).

---

## Architecture Overview

```
┌────────────────────┐        SSE stream         ┌──────────────────────┐
│   React Frontend   │ ◄──────────────────────── │   FastAPI Backend    │
│  (CDN / nginx:80)  │   POST /chat              │   (uvicorn:8000)     │
└────────────────────┘   GET  /sessions           └──────────┬───────────┘
                         GET  /sessions/{id}                 │
                         DELETE /sessions/{id}               │ SQLAlchemy ORM
                                                             ▼
                                                    ┌─────────────────┐
                                                    │  SQLite (chat.db)│
                                                    │  sessions table  │
                                                    │  messages table  │
                                                    └─────────────────┘
                                                             │
                                                    Anthropic Claude API
```

### Key Design Decisions

| Decision | Rationale |
|---|---|
| **SSE over WebSockets** | SSE is unidirectional (server→client), simpler, works over plain HTTP/1.1, and is ideal for LLM token streaming. WebSockets add unnecessary bidirectional complexity. |
| **SQLite** | Zero-config, file-based, perfect for a single-node demo. Swap to PostgreSQL by changing `DATABASE_URL`. |
| **Session = conversation thread** | One session holds N messages. Full history is replayed to the LLM on every request, giving it memory. |
| **Frontend as single HTML** | No build step, works offline from disk, easy to containerise. |

---

## Streaming Flow (SSE)

```
Client                          FastAPI                        Anthropic
  │                               │                               │
  │──── POST /chat ──────────────►│                               │
  │                               │── messages.stream() ─────────►│
  │◄── data: {type:"session"} ────│                               │
  │◄── data: {type:"token"} ──────│◄── token ─────────────────────│
  │◄── data: {type:"token"} ──────│◄── token ─────────────────────│
  │         ...                   │         ...                   │
  │◄── data: {type:"done"} ───────│  (persist assistant reply)    │
```

Each `data:` line is a JSON object. The client concatenates `token` payloads into the streaming bubble in real time.

---

## Quick Start

### Without Docker

```bash
# 1. Install backend deps
cd backend
pip install -r requirements.txt

# 2. Set API key
export ANTHROPIC_API_KEY=sk-ant-...

# 3. Start server
uvicorn main:app --reload --port 8000

# 4. Open frontend
open ../frontend/index.html
```

### With Docker Compose (recommended)

```bash
# Create .env file
echo "ANTHROPIC_API_KEY=sk-ant-..." > .env

# Build & run
docker compose up --build

# Visit:
#   Frontend → http://localhost:3000
#   API docs  → http://localhost:8000/docs
```

---

## API Reference

### `POST /chat`
Streams LLM response token by token.

**Request body:**
```json
{
  "session_id": "uuid-optional",   // omit to start a new session
  "message": "Hello, how are you?"
}
```

**Response:** `text/event-stream`
```
data: {"type": "session",  "session_id": "abc-123"}
data: {"type": "token",    "content": "Hello"}
data: {"type": "token",    "content": " there!"}
data: {"type": "done"}
```

### `GET /sessions`
Returns all sessions, most recent first.

### `GET /sessions/{id}`
Returns session detail with full message history.

### `DELETE /sessions/{id}`
Deletes a session and all its messages (cascade).

### `GET /health`
Returns `{"status": "ok"}`.

---

## Project Structure

```
llm-chat/
├── backend/
│   ├── main.py          ← FastAPI app, routes, SSE logic
│   ├── models.py        ← SQLAlchemy ORM models (Session, Message)
│   ├── database.py      ← Engine, SessionLocal, init_db()
│   └── requirements.txt
├── frontend/
│   └── index.html       ← Single-file React app (CDN React + Babel)
├── tests/
│   └── test_api.py      ← Pytest test suite (22 tests)
├── Dockerfile.backend
├── Dockerfile.frontend
├── docker-compose.yml
└── README.md
```

---

## Running Tests

```bash
cd backend
pip install -r requirements.txt
cd ..

# Run all tests
pytest tests/ -v

# With coverage
pip install pytest-cov
pytest tests/ -v --cov=backend --cov-report=term-missing
```

### Test Coverage

| Category | Tests | What's verified |
|---|---|---|
| Health | 1 | Server is up and returns `ok` |
| Session management | 5 | Create, list, fetch, delete, 404 on missing |
| SSE streaming | 5 | Event order, new session, continue session, history sent to LLM, 404 on bad ID |
| Edge cases | 2 | Empty message, session isolation |

The Anthropic API is **fully mocked** in all tests — no API key required to run tests.

---

## Session Management

- A **session** is automatically created when `session_id` is omitted from the request.
- The **title** is derived from the first user message (truncated to 60 chars).
- The full **conversation history** is replayed to the LLM on every turn, giving it memory of the entire thread.
- Sessions persist in `chat.db` (SQLite) and survive server restarts.
