"""
Test suite for the LLM Chat API.

Strategy
────────
We use FastAPI's TestClient (synchronous) backed by a fresh in-memory SQLite
database for every test run.  The Anthropic client is *mocked* — we never hit
the real API in unit/integration tests — keeping tests fast, free, and
deterministic.

Test categories
───────────────
1. Health check              – basic smoke test
2. Session management        – create, list, fetch, delete
3. Chat endpoint (mocked)    – SSE stream structure, token ordering,
                               session persistence, conversation history
4. Edge cases                – missing session, empty message
"""

import json
import os
import sys
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

# conftest.py patches the DB engine and calls init_db() before this runs
from main import app  # noqa: E402 — backend/ is on sys.path via conftest

client = TestClient(app)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def parse_sse(raw: str) -> list[dict]:
    """Parse an SSE response body into a list of event dicts."""
    events = []
    for line in raw.splitlines():
        if line.startswith("data: "):
            events.append(json.loads(line[6:]))
    return events


def mock_stream(tokens: list[str]):
    """
    Build a mock that mimics anthropic_client.messages.stream() context manager.
    The .text_stream attribute is iterable and yields the supplied tokens.
    """
    stream_cm = MagicMock()
    stream_cm.__enter__ = MagicMock(return_value=stream_cm)
    stream_cm.__exit__ = MagicMock(return_value=False)
    stream_cm.text_stream = iter(tokens)
    return stream_cm


# ---------------------------------------------------------------------------
# 1. Health check
# ---------------------------------------------------------------------------

class TestHealth:
    def test_health_returns_ok(self):
        resp = client.get("/health")
        assert resp.status_code == 200
        assert resp.json() == {"status": "ok"}


# ---------------------------------------------------------------------------
# 2. Session management
# ---------------------------------------------------------------------------

class TestSessionManagement:
    def test_list_sessions_empty(self):
        resp = client.get("/sessions")
        assert resp.status_code == 200
        assert resp.json() == []

    @patch("main.anthropic_client.messages.stream")
    def test_create_session_via_chat(self, mock_stream_fn):
        mock_stream_fn.return_value = mock_stream(["Hello", " world"])
        resp = client.post("/chat", json={"message": "Hi there"})
        assert resp.status_code == 200
        events = parse_sse(resp.text)
        session_event = next(e for e in events if e["type"] == "session")
        return session_event["session_id"]

    @patch("main.anthropic_client.messages.stream")
    def test_session_appears_in_list(self, mock_stream_fn):
        mock_stream_fn.return_value = mock_stream(["Hi!"])
        client.post("/chat", json={"message": "First message"})

        resp = client.get("/sessions")
        assert resp.status_code == 200
        sessions = resp.json()
        assert len(sessions) >= 1
        assert sessions[0]["title"] is not None

    @patch("main.anthropic_client.messages.stream")
    def test_get_session_detail(self, mock_stream_fn):
        mock_stream_fn.return_value = mock_stream(["Sure!"])
        chat_resp = client.post("/chat", json={"message": "Tell me a joke"})
        events = parse_sse(chat_resp.text)
        sid = next(e for e in events if e["type"] == "session")["session_id"]

        resp = client.get(f"/sessions/{sid}")
        assert resp.status_code == 200
        data = resp.json()
        assert data["id"] == sid
        assert len(data["messages"]) == 2  # user + assistant
        assert data["messages"][0]["role"] == "user"
        assert data["messages"][1]["role"] == "assistant"

    @patch("main.anthropic_client.messages.stream")
    def test_delete_session(self, mock_stream_fn):
        mock_stream_fn.return_value = mock_stream(["Bye"])
        chat_resp = client.post("/chat", json={"message": "Delete me"})
        events = parse_sse(chat_resp.text)
        sid = next(e for e in events if e["type"] == "session")["session_id"]

        del_resp = client.delete(f"/sessions/{sid}")
        assert del_resp.status_code == 200
        assert del_resp.json() == {"deleted": sid}

        # Verify it's gone
        get_resp = client.get(f"/sessions/{sid}")
        assert get_resp.status_code == 404

    def test_get_nonexistent_session_returns_404(self):
        resp = client.get("/sessions/does-not-exist")
        assert resp.status_code == 404

    def test_delete_nonexistent_session_returns_404(self):
        resp = client.delete("/sessions/does-not-exist")
        assert resp.status_code == 404


# ---------------------------------------------------------------------------
# 3. Chat / SSE streaming
# ---------------------------------------------------------------------------

class TestChatStreaming:
    @patch("main.anthropic_client.messages.stream")
    def test_sse_event_order(self, mock_stream_fn):
        """Stream must start with 'session', then 'token'(s), then 'done'."""
        mock_stream_fn.return_value = mock_stream(["Tok1", " Tok2", " Tok3"])
        resp = client.post("/chat", json={"message": "stream test"})
        events = parse_sse(resp.text)

        assert events[0]["type"] == "session"
        token_events = [e for e in events if e["type"] == "token"]
        assert len(token_events) == 3
        assert token_events[0]["content"] == "Tok1"
        assert token_events[2]["content"] == " Tok3"
        assert events[-1]["type"] == "done"

    @patch("main.anthropic_client.messages.stream")
    def test_new_session_created_when_no_id_given(self, mock_stream_fn):
        mock_stream_fn.return_value = mock_stream(["OK"])
        resp = client.post("/chat", json={"message": "new session?"})
        events = parse_sse(resp.text)
        session_event = next(e for e in events if e["type"] == "session")
        assert "session_id" in session_event
        assert len(session_event["session_id"]) == 36  # UUID format

    @patch("main.anthropic_client.messages.stream")
    def test_continue_existing_session(self, mock_stream_fn):
        """Second message in the same session should send full history to LLM."""
        mock_stream_fn.return_value = mock_stream(["Answer 1"])
        resp1 = client.post("/chat", json={"message": "Question 1"})
        sid = next(e for e in parse_sse(resp1.text) if e["type"] == "session")["session_id"]

        mock_stream_fn.return_value = mock_stream(["Answer 2"])
        resp2 = client.post("/chat", json={"session_id": sid, "message": "Question 2"})
        events2 = parse_sse(resp2.text)

        # Same session ID echoed back
        assert next(e for e in events2 if e["type"] == "session")["session_id"] == sid

        # The call to anthropic received 3 messages (Q1, A1, Q2)
        call_args = mock_stream_fn.call_args
        messages_sent = call_args.kwargs.get("messages") or call_args.args[0]
        # Find messages kwarg
        if call_args.kwargs.get("messages"):
            messages_sent = call_args.kwargs["messages"]
        else:
            messages_sent = mock_stream_fn.call_args[1]["messages"]
        assert len(messages_sent) == 3
        assert messages_sent[0]["role"] == "user"
        assert messages_sent[1]["role"] == "assistant"
        assert messages_sent[2]["role"] == "user"

    @patch("main.anthropic_client.messages.stream")
    def test_chat_with_invalid_session_id_returns_404(self, mock_stream_fn):
        mock_stream_fn.return_value = mock_stream(["x"])
        resp = client.post("/chat", json={"session_id": "bad-id", "message": "hello"})
        assert resp.status_code == 404

    @patch("main.anthropic_client.messages.stream")
    def test_session_title_auto_generated(self, mock_stream_fn):
        """Session title should be derived from the first user message."""
        mock_stream_fn.return_value = mock_stream(["Sure!"])
        msg = "Explain quantum entanglement"
        resp = client.post("/chat", json={"message": msg})
        sid = next(e for e in parse_sse(resp.text) if e["type"] == "session")["session_id"]

        session_resp = client.get(f"/sessions/{sid}")
        assert session_resp.json()["title"] == msg

    @patch("main.anthropic_client.messages.stream")
    def test_long_message_title_truncated(self, mock_stream_fn):
        mock_stream_fn.return_value = mock_stream(["k"])
        long_msg = "A" * 100
        resp = client.post("/chat", json={"message": long_msg})
        sid = next(e for e in parse_sse(resp.text) if e["type"] == "session")["session_id"]
        title = client.get(f"/sessions/{sid}").json()["title"]
        assert len(title) <= 61  # 60 chars + ellipsis


# ---------------------------------------------------------------------------
# 4. Edge cases
# ---------------------------------------------------------------------------

class TestEdgeCases:
    @patch("main.anthropic_client.messages.stream")
    def test_empty_string_message_still_works(self, mock_stream_fn):
        mock_stream_fn.return_value = mock_stream(["..."])
        resp = client.post("/chat", json={"message": ""})
        # FastAPI accepts it (Pydantic allows empty string); LLM handles it
        assert resp.status_code == 200

    @patch("main.anthropic_client.messages.stream")
    def test_multiple_sessions_are_isolated(self, mock_stream_fn):
        """Messages from session A must not appear in session B's history."""
        mock_stream_fn.return_value = mock_stream(["Reply A"])
        respA = client.post("/chat", json={"message": "Session A message"})
        sidA = next(e for e in parse_sse(respA.text) if e["type"] == "session")["session_id"]

        mock_stream_fn.return_value = mock_stream(["Reply B"])
        respB = client.post("/chat", json={"message": "Session B message"})
        sidB = next(e for e in parse_sse(respB.text) if e["type"] == "session")["session_id"]

        assert sidA != sidB
        msgsA = client.get(f"/sessions/{sidA}").json()["messages"]
        msgsB = client.get(f"/sessions/{sidB}").json()["messages"]

        contents_A = {m["content"] for m in msgsA}
        contents_B = {m["content"] for m in msgsB}
        assert not contents_A.intersection(contents_B)
