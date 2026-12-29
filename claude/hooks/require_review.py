"""Keep Claude Code from finishing until its code changes have been reviewed.

Registered for three hook events (see settings-hooks.json):
- UserPromptSubmit: remember the request and how the project looked before it.
- SubagentStart: record what the reviewer is about to see, and tell it the scope.
- Stop: if code changed since the last review, ask Claude to run the reviewer.

The project's state is stored as a git tree, so new and committed files count
too. Projects without git are not checked, and neither are documents, such as
posts and resumes.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REVIEWER = "expectation-reviewer"
MAX_REVIEWS = 2
MAX_REQUESTS = 5
MAX_REQUEST_CHARS = 4000
DOCUMENT_SUFFIXES = {
    ".md", ".rst", ".txt", ".tex", ".bib", ".doc", ".docx", ".odt", ".rtf", ".pdf",
    ".png", ".jpg", ".jpeg", ".gif", ".webp",
}
CODE_TXT_PREFIXES = {"requirements", "constraints", "cmakelists"}
BACKGROUND_REPORT_PREFIX = "<task-notification"
STATE_DIR = Path(tempfile.gettempdir()) / "claude-review-gate"


def run_git(project: Path, *args: str, env: dict | None = None) -> str:
    result = subprocess.run(
        ["git", "-c", "core.safecrlf=false", *args],
        cwd=project, env=env, stdin=subprocess.DEVNULL,
        capture_output=True, encoding="utf-8", errors="replace",
    )
    if result.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {result.stderr.strip()}")
    return result.stdout.strip()


def find_repository(folder: str) -> Path | None:
    try:
        return Path(run_git(Path(folder), "rev-parse", "--show-toplevel"))
    except RuntimeError:
        return None


def snapshot_without_touching_index(repository: Path) -> str:
    index = repository / run_git(repository, "rev-parse", "--git-path", "index")
    with tempfile.TemporaryDirectory() as folder:
        temporary_index = Path(folder) / "index"
        if index.exists():
            shutil.copy2(index, temporary_index)
        env = {**os.environ, "GIT_INDEX_FILE": str(temporary_index)}
        run_git(repository, "add", "--all", env=env)
        return run_git(repository, "write-tree", env=env)


def empty_tree(repository: Path) -> str:
    return run_git(repository, "mktree")


def is_document(path: Path) -> bool:
    name = path.stem.lower()
    if path.suffix.lower() == ".txt" and any(name.startswith(prefix) for prefix in CODE_TXT_PREFIXES):
        return False
    return path.suffix.lower() in DOCUMENT_SUFFIXES


def has_code_changes(repository: Path, before: str, after: str) -> bool:
    names = run_git(repository, "diff", "--name-only", "-z", before, after)
    paths = [Path(name) for name in names.split("\0") if name]
    return any(not is_document(path) for path in paths)


def state_path(session_id: str) -> Path:
    return STATE_DIR / f"{session_id}.json"


def load_state(session_id: str) -> dict | None:
    path = state_path(session_id)
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def save_state(session_id: str, state: dict) -> None:
    STATE_DIR.mkdir(exist_ok=True)
    state_path(session_id).write_text(json.dumps(state), encoding="utf-8")


def start_task(repository: Path | None, requests: list[str]) -> dict:
    tree = snapshot_without_touching_index(repository) if repository else None
    return {
        "before_task": tree,
        "last_reviewed": tree,
        "requests": requests,
        "reviews": 0,
        "reminders": 0,
        "finished": False,
    }


def use_empty_start_for_new_repository(state: dict, repository: Path) -> dict:
    if state["before_task"]:
        return state
    tree = empty_tree(repository)
    return {**state, "before_task": tree, "last_reviewed": tree}


def on_prompt(event: dict, repository: Path | None) -> None:
    state = load_state(event["session_id"])
    requests = state["requests"] if state else []
    prompt = event["prompt"]
    if not prompt.startswith(BACKGROUND_REPORT_PREFIX):
        requests = [*requests, prompt[:MAX_REQUEST_CHARS]][-MAX_REQUESTS:]

    if state is None or state["finished"]:
        state = start_task(repository, requests)
    else:
        state = {**state, "requests": requests}
    save_state(event["session_id"], state)


def on_reviewer_start(event: dict, repository: Path | None) -> dict | None:
    state = load_state(event["session_id"])
    if state is None or repository is None:
        return None

    state = use_empty_start_for_new_repository(state, repository)
    current = snapshot_without_touching_index(repository)
    state = {**state, "last_reviewed": current, "reviews": state["reviews"] + 1}
    save_state(event["session_id"], state)

    requests = "\n\n".join(f"<request>\n{text}\n</request>" for text in state["requests"])
    context = (
        f"The exact change to review, including new files:\n"
        f"git diff {state['before_task']} {current}\n\n"
        f"The user's latest messages, oldest first:\n{requests}"
    )
    return {"hookSpecificOutput": {"hookEventName": "SubagentStart", "additionalContext": context}}


def on_stop(event: dict, repository: Path | None) -> dict | None:
    state = load_state(event["session_id"])
    if state is None or repository is None:
        return None
    running = event.get("background_tasks", [])
    if any(task["type"] == "subagent" for task in running):
        return None  # Claude is woken again when the subagent reports back.

    state = use_empty_start_for_new_repository(state, repository)
    current = snapshot_without_touching_index(repository)
    needs_review = has_code_changes(repository, state["last_reviewed"], current)
    limit_reached = max(state["reviews"], state["reminders"]) >= MAX_REVIEWS

    if needs_review and not limit_reached:
        save_state(event["session_id"], {**state, "reminders": state["reminders"] + 1})
        return {"decision": "block", "reason": (
            f"Code changed since the last review. Run the {REVIEWER} subagent on it, "
            "check each finding against the code, fix the ones that hold up, then finish. "
            "If the reviewer can't run, or couldn't see a changed UI, say so in your reply."
        )}

    save_state(event["session_id"], {**state, "finished": True})
    if needs_review:
        return {"systemMessage": "Review limit reached: the latest code changes were not reviewed."}
    return None


def main() -> None:
    event = json.loads(sys.stdin.buffer.read())
    repository = find_repository(os.environ.get("CLAUDE_PROJECT_DIR") or event["cwd"])

    name = event["hook_event_name"]
    if name == "UserPromptSubmit":
        output = on_prompt(event, repository)
    elif name == "SubagentStart":
        output = on_reviewer_start(event, repository)
    elif name == "Stop":
        output = on_stop(event, repository)
    else:
        raise ValueError(f"require_review.py is not meant for the {name} event")

    if output:
        print(json.dumps(output))


if __name__ == "__main__":
    main()
