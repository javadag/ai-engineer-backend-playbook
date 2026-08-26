"""Server-side chat history: windowing logic, persistence, and API behavior.

Fast tests only - the LLM graph is replaced with a scripted fake, so no
OpenRouter calls are made.
"""

import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage, HumanMessage
from sqlmodel import Session

from app.services.chat_history_service import (
    StoredTurn,
    append_message,
    get_or_create_conversation,
    load_turns,
    trim_to_window,
)
from main import app


# --------------------------------------------------------------------------
# Pure windowing function
# --------------------------------------------------------------------------


def turns(*contents: str) -> list[StoredTurn]:
    roles = ("user", "assistant")
    return [StoredTurn(role=roles[i % 2], content=c) for i, c in enumerate(contents)]


def test_trim_keeps_most_recent_messages():
    window = trim_to_window(turns("a", "b", "c", "d", "e"), max_messages=3)
    assert [t.content for t in window] == ["c", "d", "e"]


def test_trim_returns_everything_when_under_limit():
    window = trim_to_window(turns("a", "b"), max_messages=20)
    assert [t.content for t in window] == ["a", "b"]


def test_trim_never_drops_the_newest_message():
    window = trim_to_window(turns("old question", "newest"), max_messages=1)
    assert [t.content for t in window] == ["newest"]


def test_trim_rejects_invalid_limit():
    with pytest.raises(ValueError):
        trim_to_window(turns("a"), max_messages=0)


# --------------------------------------------------------------------------
# Persistence service
# --------------------------------------------------------------------------


def test_conversation_is_reused_for_same_session(db_engine, worker_session: Session):
    first = get_or_create_conversation(worker_session, "sess-1")
    second = get_or_create_conversation(worker_session, "sess-1")
    assert first.id == second.id


def test_each_new_session_gets_its_own_conversation(db_engine, worker_session: Session):
    a = get_or_create_conversation(worker_session, "sess-a")
    b = get_or_create_conversation(worker_session, "sess-b")
    assert a.id != b.id


def test_append_and_load_round_trip_preserves_order(db_engine, worker_session: Session):
    conversation = get_or_create_conversation(worker_session, "sess-order")
    append_message(worker_session, conversation.id, "user", "hi")  # type: ignore[arg-type]
    append_message(worker_session, conversation.id, "assistant", "hello!")  # type: ignore[arg-type]
    append_message(worker_session, conversation.id, "user", "book me")  # type: ignore[arg-type]

    stored = load_turns(worker_session, conversation.id)  # type: ignore[arg-type]
    assert [(t.role, t.content) for t in stored] == [
        ("user", "hi"),
        ("assistant", "hello!"),
        ("user", "book me"),
    ]


def test_append_rejects_unknown_role(db_engine, worker_session: Session):
    conversation = get_or_create_conversation(worker_session, "sess-role")
    with pytest.raises(ValueError):
        append_message(worker_session, conversation.id, "system", "nope")  # type: ignore[arg-type]


# --------------------------------------------------------------------------
# Chat API with a scripted graph
# --------------------------------------------------------------------------


class FakeGraph:
    """Records what context it receives and echoes back deterministically."""

    def __init__(self):
        self.calls: list[list[str]] = []

    def invoke(self, state, config=None):
        contents = [m.content for m in state["messages"]]
        self.calls.append(contents)
        reply = AIMessage(content=f"echo:{state['messages'][-1].content}")
        return {"messages": [*state["messages"][:-1], reply], "active_agent": "general"}


@pytest.fixture(name="fake_graph")
def fake_graph_fixture(monkeypatch):
    fake = FakeGraph()
    monkeypatch.setattr("app.api.v1.chat.agent_graph", fake)
    return fake


def test_first_message_creates_conversation_and_transcript(
    db_engine, client_with_chat_stub: TestClient, fake_graph
):
    res = client_with_chat_stub.post("/api/v1/chat/", json={"message": "hi there"})
    assert res.status_code == 200
    body = res.json()
    session_id = body["session_id"]
    assert body["reply"] == "echo:hi there"

    # Sidebar list shows it
    listing = client_with_chat_stub.get("/api/v1/chat/conversations").json()
    assert [c["session_id"] for c in listing] == [session_id]

    # Transcript contains both stored turns
    transcript = client_with_chat_stub.get(f"/api/v1/chat/conversations/{session_id}").json()
    assert [(m["role"], m["content"]) for m in transcript] == [
        ("user", "hi there"),
        ("assistant", "echo:hi there"),
    ]


def test_follow_up_message_receives_prior_context(
    db_engine, client_with_chat_stub: TestClient, fake_graph
):
    first = client_with_chat_stub.post("/api/v1/chat/", json={"message": "my name is John"}).json()
    client_with_chat_stub.post(
        "/api/v1/chat/", json={"message": "book me tomorrow", "session_id": first["session_id"]}
    )

    # The graph must have seen the earlier exchange as context on turn 2.
    second_call = fake_graph.calls[-1]
    assert "my name is John" in second_call
    assert "echo:my name is John" in second_call
    assert second_call[-1] == "book me tomorrow"


def test_window_limits_context_sent_to_llM(
    db_engine, worker_session: Session, client_with_chat_stub: TestClient, fake_graph, monkeypatch
):
    from app.core.config import settings

    monkeypatch.setattr(settings, "CHAT_HISTORY_WINDOW", 2)

    sid = client_with_chat_stub.post("/api/v1/chat/", json={"message": "msg-1"}).json()["session_id"]
    client_with_chat_stub.post("/api/v1/chat/", json={"message": "msg-2", "session_id": sid})
    client_with_chat_stub.post("/api/v1/chat/", json={"message": "msg-3", "session_id": sid})

    # Window=2 -> graph saw at most msg-1..msg-2 history plus the new message.
    third_call = fake_graph.calls[-1]
    assert len(third_call) <= 3
    assert "msg-3" in third_call


def test_unknown_session_transcript_returns_404(db_engine, client_with_chat_stub: TestClient):
    res = client_with_chat_stub.get("/api/v1/chat/conversations/does-not-exist")
    assert res.status_code == 404


@pytest.fixture(name="client_with_chat_stub")
def client_with_chat_stub_fixture(fake_graph) -> TestClient:
    return TestClient(app)
