import os

import pytest

from agent.execute_tool import execute_tool as ask_and_execute
from agent.tools import files


def execute_tool(name: str, args: dict) -> str:
    return ask_and_execute(name, args, approve=lambda name, args: True)


@pytest.fixture(autouse=True)
def workspace(tmp_path, monkeypatch):
    folder = (tmp_path / "workspace").resolve()
    folder.mkdir()
    monkeypatch.setattr(files, "WORKSPACE", folder)
    return folder


def test_write_then_read(workspace):
    path = "notes/today.txt"
    execute_tool("write_file", {"path": path, "content": "Hello"})
    execute_tool("write_file", {"path": path, "content": "Café"})

    assert (workspace / path).read_text(encoding="utf-8") == "Café"
    assert execute_tool("read_file", {"path": path}) == "Café"


def test_list_marks_folders(workspace):
    (workspace / "notes").mkdir()
    (workspace / "config.json").write_text("{}", encoding="utf-8")

    assert execute_tool("list_files", {}) == "config.json\nnotes/"


def test_missing_file_is_explained():
    assert execute_tool("read_file", {"path": "nope.txt"}) == "There is no file called nope.txt"


def test_long_file_is_cut(workspace):
    prefix = "a" * files.MAX_CHARS
    (workspace / "long.txt").write_text(prefix + "b", encoding="utf-8")
    result = execute_tool("read_file", {"path": "long.txt"})

    assert result == f"{prefix}\n\n(Cut: this is the first {files.MAX_CHARS} of {files.MAX_CHARS + 1} characters)"


def test_append_keeps_existing_text(workspace):
    todo = workspace / "todo.txt"
    todo.write_text("Buy milk\n", encoding="utf-8")

    added = "Water the plants\n"
    assert execute_tool("append_file", {"path": "todo.txt", "content": added}) == (
        f"Added {len(added)} characters to todo.txt"
    )
    assert todo.read_text(encoding="utf-8") == "Buy milk\nWater the plants\n"


def test_parent_segments_can_stay_inside(workspace):
    (workspace / "notes").mkdir()
    (workspace / "config.json").write_text("{}", encoding="utf-8")

    assert execute_tool("read_file", {"path": "notes/../config.json"}) == "{}"


@pytest.mark.parametrize("kind", ["parent", "nested_parent", "absolute", "link"])
def test_cannot_leave_the_workspace(workspace, kind):
    private = workspace.parent / "private"
    private.mkdir()
    secret = private / "secret.txt"
    secret.write_text("the key", encoding="utf-8")
    (workspace / "notes").mkdir()

    if kind == "link":
        link = workspace / "link"
        try:
            link.symlink_to(private, target_is_directory=True)
        except OSError as error:
            if os.name != "nt" or error.winerror != 1314:
                raise
            # Windows junctions can be created without symbolic-link permission.
            import _winapi

            _winapi.CreateJunction(str(private), str(link))
        assert execute_tool("list_files", {}) == "notes/"

    folder = {
        "parent": "../private",
        "nested_parent": "notes/../../private",
        "absolute": str(private),
        "link": "link",
    }[kind]
    path = f"{folder}/secret.txt"

    assert "outside the workspace" in execute_tool("list_files", {"path": folder})
    assert "outside the workspace" in execute_tool("read_file", {"path": path})
    assert "outside the workspace" in execute_tool("write_file", {"path": path, "content": "x"})
    assert "outside the workspace" in execute_tool("append_file", {"path": path, "content": "x"})
    assert "outside the workspace" in execute_tool("delete_file", {"path": path})
    assert secret.read_text(encoding="utf-8") == "the key"
