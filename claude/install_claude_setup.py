"""Install, update or remove this Claude Code setup on one computer.

    python install_claude_setup.py                      install, or update to this version
    python install_claude_setup.py --screenshots        also let the reviewer look at UIs
    python install_claude_setup.py --uninstall          put everything back as it was

Existing instructions and settings are kept and backed up first.
"""

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

SOURCE = Path(__file__).resolve().parent
CLAUDE_FOLDER = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
INSTRUCTIONS = CLAUDE_FOLDER / "CLAUDE.md"
SETTINGS = CLAUDE_FOLDER / "settings.json"
REVIEWER = CLAUDE_FOLDER / "agents" / "expectation-reviewer.md"
HOOK_SCRIPT = CLAUDE_FOLDER / "hooks" / "require_review.py"
CAPTURE_SCRIPT = CLAUDE_FOLDER / "tools" / "capture_screen.py"
SCREENSHOT_ENVIRONMENT = CLAUDE_FOLDER / "tools" / ".venv"
RECORD_FOLDER = CLAUDE_FOLDER / "claude-setup"
RECORD = RECORD_FOLDER / "installed.json"
CLAUDE_AI_TEXT = RECORD_FOLDER / "claude-ai-instructions.md"

OWN_FILES = [REVIEWER, HOOK_SCRIPT, CAPTURE_SCRIPT]
CHANGED_FILES = [INSTRUCTIONS, SETTINGS, *OWN_FILES]
SCREENSHOT_PACKAGES = ["playwright", "pillow"]

BLOCK_START = "<!-- claude-setup: start (replaced on every update) -->"
BLOCK_END = "<!-- claude-setup: end -->"
CLAUDE_CODE_HEADING = "## Only in Claude Code"
SUPERSEDED_INSTRUCTIONS = "3183529103ee4620d6343abe3ae7dee5bed3e7d4823688f6f08ef4367a93898d"


def read_text(path: Path) -> str:
    if not path.exists():
        return ""
    try:
        return path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        raise SystemExit(f"{path} is not saved as UTF-8. Save it as UTF-8 and run this again. Nothing was changed.")


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def read_settings() -> dict:
    text = read_text(SETTINGS)
    try:
        return json.loads(text) if text.strip() else {}
    except json.JSONDecodeError as error:
        raise SystemExit(f"{SETTINGS} is not valid JSON ({error}). Fix it and run this again. Nothing was changed.")


def fingerprint(text: str) -> str:
    lines = [line.rstrip() for line in text.strip().splitlines()]
    return hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()


def without_block(text: str) -> str:
    return re.sub(f"{re.escape(BLOCK_START)}.*?{re.escape(BLOCK_END)}\n?", "", text, flags=re.S).strip()


def with_block(existing: str, instructions: str) -> str:
    block = f"{BLOCK_START}\n{instructions.strip()}\n{BLOCK_END}\n"
    kept = without_block(existing)
    if not kept or fingerprint(kept) in (SUPERSEDED_INSTRUCTIONS, fingerprint(instructions)):
        return block
    return f"{kept}\n\n{block}"


def is_own_hook(hook: dict) -> bool:
    return any(Path(str(argument)).name == HOOK_SCRIPT.name for argument in hook.get("args", []))


def without_own_hooks(settings: dict) -> dict:
    kept_events = {}
    for event, groups in settings.get("hooks", {}).items():
        kept_groups = []
        for group in groups:
            hooks = [hook for hook in group.get("hooks", []) if not is_own_hook(hook)]
            if hooks:
                kept_groups.append({**group, "hooks": hooks})
        if kept_groups:
            kept_events[event] = kept_groups
    others = {key: value for key, value in settings.items() if key != "hooks"}
    return {**others, "hooks": kept_events} if kept_events else others


def with_own_hooks(settings: dict) -> dict:
    settings = without_own_hooks(settings)
    hooks = dict(settings.get("hooks", {}))
    for event, groups in json.loads(read_text(SOURCE / "hook-settings.json")).items():
        for group in groups:
            for hook in group["hooks"]:
                hook["command"] = sys.executable
                hook["args"] = [HOOK_SCRIPT.as_posix()]
        hooks[event] = [*hooks.get(event, []), *groups]
    return {**settings, "hooks": hooks}


def screenshot_python() -> Path:
    return SCREENSHOT_ENVIRONMENT / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")


def reviewer_text() -> str:
    command = f'"{screenshot_python().as_posix()}" "{CAPTURE_SCRIPT.as_posix()}"'
    return read_text(SOURCE / "agents" / REVIEWER.name).replace("{capture_command}", command)


def back_up() -> Path:
    folder = RECORD_FOLDER / "backups" / datetime.now().strftime("%Y-%m-%d-%H%M%S-%f")
    folder.mkdir(parents=True)
    for path in CHANGED_FILES:
        if path.exists():
            copy = folder / path.relative_to(CLAUDE_FOLDER)
            copy.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, copy)
    return folder


def install_screenshot_packages() -> None:
    try:
        subprocess.run([sys.executable, "-m", "venv", str(SCREENSHOT_ENVIRONMENT)], check=True)
        subprocess.run([str(screenshot_python()), "-m", "pip", "install", "--quiet", "--upgrade",
                        *SCREENSHOT_PACKAGES], check=True)
    except subprocess.CalledProcessError as error:
        print(f"Screenshots were not set up ({error}). Everything else works; "
              "the reviewer will say when it can't see a UI.")
    else:
        print("Screenshots are ready.")


def install(screenshots: bool) -> None:
    if sys.prefix != sys.base_prefix:
        raise SystemExit("Run this with your normal Python, not inside a virtual environment. Nothing was changed.")

    record = json.loads(read_text(RECORD) or "{}")
    instructions = read_text(SOURCE / "CLAUDE.md")
    new_files = {
        INSTRUCTIONS: with_block(read_text(INSTRUCTIONS), instructions),
        SETTINGS: json.dumps(with_own_hooks(read_settings()), indent=2, ensure_ascii=False) + "\n",
        REVIEWER: reviewer_text(),
        HOOK_SCRIPT: read_text(SOURCE / "hooks" / HOOK_SCRIPT.name),
        CAPTURE_SCRIPT: read_text(SOURCE / "tools" / CAPTURE_SCRIPT.name),
        CLAUDE_AI_TEXT: instructions.split(CLAUDE_CODE_HEADING)[0].strip() + "\n",
    }

    backup = back_up()
    if not record:
        links = {path.name: os.readlink(path) for path in CHANGED_FILES if path.is_symlink()}
        record = {"original_backup": backup.name, "original_links": links}
    for path, text in new_files.items():
        if path.is_symlink():
            print(f"{path} was a link to {os.readlink(path)}. It is now a normal file; the linked file is unchanged.")
            path.unlink()
        write_text(path, text)
    write_text(RECORD, json.dumps(record, indent=2) + "\n")

    print(f"Installed in {CLAUDE_FOLDER}")
    print(f"Backup of the previous files: {backup}")
    if without_block(new_files[INSTRUCTIONS]):
        print(f"Your existing text in {INSTRUCTIONS} was kept above the new part. Check that they agree.")
    if screenshots:
        install_screenshot_packages()
    print(f"For claude.ai, paste the text of {CLAUDE_AI_TEXT} into Settings.")
    if not shutil.which("git"):
        print("Git was not found, so the automatic review will not run until it is installed.")


def restore(path: Path, remaining: str, original: Path, link: str | None) -> None:
    path.unlink(missing_ok=True)
    if link:
        try:
            path.symlink_to(link)
            return
        except OSError:
            print(f"Could not recreate the link {path} -> {link}. A copy was restored instead.")
    if remaining:
        write_text(path, remaining)
    elif original.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(original, path)


def uninstall() -> None:
    if not RECORD.exists():
        raise SystemExit(f"This setup is not installed in {CLAUDE_FOLDER}. Nothing was changed.")
    record = json.loads(read_text(RECORD))
    instructions = without_block(read_text(INSTRUCTIONS))
    settings = without_own_hooks(read_settings())
    remaining = {
        INSTRUCTIONS: f"{instructions}\n" if instructions else "",
        SETTINGS: json.dumps(settings, indent=2, ensure_ascii=False) + "\n" if settings else "",
    }

    backup = back_up()
    originals = RECORD_FOLDER / "backups" / record["original_backup"]
    for path in CHANGED_FILES:
        restore(path, remaining.get(path, ""), originals / path.relative_to(CLAUDE_FOLDER),
                record["original_links"].get(path.name))
    if SCREENSHOT_ENVIRONMENT.exists():
        shutil.rmtree(SCREENSHOT_ENVIRONMENT)
    CLAUDE_AI_TEXT.unlink(missing_ok=True)
    RECORD.unlink()
    print(f"Removed the setup from {CLAUDE_FOLDER}")
    print(f"Backup of the removed files: {backup}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--screenshots", action="store_true", help="install Playwright and Pillow in their own folder")
    parser.add_argument("--uninstall", action="store_true")
    arguments = parser.parse_args()

    if arguments.uninstall:
        uninstall()
    else:
        install(arguments.screenshots)


if __name__ == "__main__":
    main()
