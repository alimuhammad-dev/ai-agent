import json
import queue
import threading
import traceback
from dataclasses import dataclass, field
from time import monotonic
from typing import Literal
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field, StrictBool

from agent.callbacks import AgentCallbacks
from agent.run import run_agent

app = FastAPI()
APPROVAL_SECONDS = 300


@dataclass
class PendingApproval:
    deadline: float
    ready: threading.Event = field(default_factory=threading.Event)
    approved: bool | None = None


waiting: dict[str, PendingApproval] = {}
waiting_lock = threading.Lock()


class Approval(BaseModel):
    approved: StrictBool


@app.post("/api/approvals/{approval_id}")
async def answer_approval(approval_id: str, approval: Approval) -> dict:
    with waiting_lock:
        pending = waiting.pop(approval_id, None)
        if pending is None or monotonic() >= pending.deadline:
            raise HTTPException(404, "This approval was already answered or has expired.")
        pending.approved = approval.approved
        pending.ready.set()
    return {"ok": True}


class HistoryMessage(BaseModel):
    role: Literal["user", "agent"]
    text: str


class ChatRequest(BaseModel):
    message: str = Field(min_length=1)
    history: list[HistoryMessage] = Field(default_factory=list)


# The page sends a message. We run the agent and stream back what it does, one
# JSON event per line, so the page can show the answer as it is written:
#   {"type": "token", "text": "..."}                    a piece of the answer
#   {"type": "tool_start", "name": "...", "args": {}}   a tool starts
#   {"type": "tool_end", "name": "...", "result": "..."} a tool is done
#   {"type": "error", "error": "..."}                   something went wrong
@app.post("/api/chat")
def chat(request: ChatRequest) -> StreamingResponse:
    events = queue.Queue()  # the agent puts events in, the response takes them out

    def ask_person(name: str, args: dict) -> bool:
        approval_id = uuid4().hex
        pending = PendingApproval(deadline=monotonic() + APPROVAL_SECONDS)
        with waiting_lock:
            waiting[approval_id] = pending
        try:
            events.put({"type": "approval", "id": approval_id, "name": name, "args": args})
            pending.ready.wait(timeout=max(0, pending.deadline - monotonic()))
        finally:
            with waiting_lock:
                waiting.pop(approval_id, None)
        status = {True: "allowed", False: "denied", None: "expired"}[pending.approved]
        events.put({"type": "approval_resolved", "id": approval_id, "status": status})
        return pending.approved is True

    callbacks = AgentCallbacks(
        on_token=lambda text: events.put({"type": "token", "text": text}),
        on_tool_call_start=lambda name, args: events.put(
            {"type": "tool_start", "name": name, "args": args}
        ),
        on_tool_call_end=lambda name, result: events.put(
            {"type": "tool_end", "name": name, "result": result}
        ),
        on_approval=ask_person,
    )

    # The agent runs in its own thread, so we can send events while it works.
    def work() -> None:
        try:
            history = [message.model_dump() for message in request.history]
            run_agent(request.message, callbacks=callbacks, history=history)
        except Exception:
            traceback.print_exc()  # the details go to the terminal
            message = "Something went wrong. Look in the server terminal."
            events.put({"type": "error", "error": message})
        finally:
            events.put(None)  # the end

    threading.Thread(target=work, daemon=True).start()

    def stream():
        while (event := events.get()) is not None:
            yield json.dumps(event) + "\n"

    return StreamingResponse(stream(), media_type="application/x-ndjson")


# Any error we didn't expect ends up here. The details go to the terminal.
@app.exception_handler(Exception)
def unexpected_error(request: Request, error: Exception) -> JSONResponse:
    message = "Something went wrong. Look in the server terminal."
    return JSONResponse(status_code=500, content={"error": message})
