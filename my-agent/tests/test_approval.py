import asyncio
import json

import httpx
import pytest

from agent.execute_tool import DENIED, execute_tool
from agent.tools import TOOLS, files


@pytest.fixture(autouse=True)
def workspace(tmp_path, monkeypatch):
    folder = (tmp_path / "workspace").resolve()
    folder.mkdir()
    (folder / "todo.txt").write_text("Buy milk", encoding="utf-8")
    monkeypatch.setattr(files, "WORKSPACE", folder)
    return folder


def test_yes_deletes_only_a_file(workspace):
    (workspace / "notes").mkdir()
    approve = lambda name, args: True

    assert execute_tool("delete_file", {"path": "notes"}, approve=approve) == (
        "There is no file called notes"
    )
    assert (workspace / "notes").is_dir()
    assert execute_tool("delete_file", {"path": "todo.txt"}, approve=approve) == "Deleted todo.txt"
    assert not (workspace / "todo.txt").exists()


@pytest.mark.parametrize(
    ("name", "args"),
    [
        ("write_file", {"path": "todo.txt", "content": "New text"}),
        ("append_file", {"path": "todo.txt", "content": "New text"}),
        ("delete_file", {"path": "todo.txt"}),
    ],
)
def test_mutations_require_yes(workspace, name, args):
    assert execute_tool(name, args, approve=lambda name, args: False) == DENIED
    assert execute_tool(name, args) == DENIED
    assert (workspace / "todo.txt").read_text(encoding="utf-8") == "Buy milk"


def test_approval_error_denies_the_action(workspace):
    def unavailable(name, args):
        raise RuntimeError("Approval unavailable")

    assert execute_tool("delete_file", {"path": "todo.txt"}, approve=unavailable) == DENIED
    assert (workspace / "todo.txt").exists()


def test_approval_shows_the_validated_arguments():
    asked = []

    def approve(name, args):
        asked.append((name, args))
        return False

    execute_tool("write_file", {"path": "a.txt", "content": "Hello", "unused": "extra"}, approve=approve)
    assert asked == [("write_file", {"path": "a.txt", "content": "Hello"})]


def test_reads_and_invalid_arguments_do_not_ask():
    def approve(name, args):
        pytest.fail("No approval should be requested")

    assert execute_tool("read_file", {"path": "todo.txt"}, approve=approve) == "Buy milk"
    assert execute_tool("delete_file", {}, approve=approve).startswith("Invalid arguments")


def test_which_tools_need_approval():
    assert {tool.name for tool in TOOLS.values() if tool.needs_approval} == {
        "write_file",
        "append_file",
        "delete_file",
    }


@pytest.mark.parametrize("decision", [True, False, None])
def test_streamed_approval_is_single_use_and_expires(monkeypatch, workspace, decision):
    monkeypatch.setenv("PYTHON_DOTENV_DISABLED", "1")
    monkeypatch.setenv("GEMINI_API_KEY", "offline-test")
    monkeypatch.delenv("LMNR_PROJECT_API_KEY", raising=False)
    import main

    def run_agent(message, *, callbacks, history):
        result = execute_tool("delete_file", {"path": "todo.txt"}, approve=callbacks.on_approval)
        callbacks.on_token(result)

    monkeypatch.setattr(main, "run_agent", run_agent)
    monkeypatch.setattr(main, "APPROVAL_SECONDS", 0 if decision is None else 5)

    async def check():
        chat = main.chat(main.ChatRequest(message="Delete the to-do list"))
        stream = chat.body_iterator
        event = json.loads(await anext(stream))
        assert event["type"] == "approval"
        assert event["args"] == {"path": "todo.txt"}
        path = f"/api/approvals/{event['id']}"
        assert (workspace / "todo.txt").exists()

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=main.app), base_url="http://test"
        ) as client:
            if decision is not None:
                assert (await client.post(path, json={"approved": "yes"})).status_code == 422
                assert (await client.post(path, json={"approved": decision})).status_code == 200
            assert (await client.post(path, json={"approved": True})).status_code == 404

        resolution, result = [json.loads(line) async for line in stream]
        expected = {True: "allowed", False: "denied", None: "expired"}[decision]
        assert resolution == {"type": "approval_resolved", "id": event["id"], "status": expected}
        assert result["text"] == ("Deleted todo.txt" if decision is True else DENIED)
        assert (workspace / "todo.txt").exists() == (decision is not True)

    asyncio.run(check())
