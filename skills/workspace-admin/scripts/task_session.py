#!/usr/bin/env python3
"""Small, explicit tmux operations for a workspace's coordinating Codex session."""

import argparse
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
from uuid import UUID


class TaskError(Exception):
    pass


def run(*args):
    result = subprocess.run(args, text=True, capture_output=True)
    if result.returncode:
        raise TaskError(result.stderr.strip() or f"{args[0]} exited {result.returncode}")
    return result.stdout.rstrip("\n")


def worktrees(workspace):
    output = run("git", "-C", str(workspace), "worktree", "list", "--porcelain")
    rows = []
    for block in output.split("\n\n"):
        row = {}
        for line in block.splitlines():
            key, _, value = line.partition(" ")
            if key in ("worktree", "HEAD", "branch"):
                row[key] = value
            elif key in ("detached", "locked", "prunable"):
                row[key] = value or True
        if "worktree" in row:
            rows.append(row)
    return rows


class Tmux:
    fields = {
        "socket": "socket_path",
        "session_id": "session_id", "session": "session_name",
        "window_id": "window_id", "window": "window_name",
        "pane_id": "pane_id", "command": "pane_current_command",
        "start_command": "pane_start_command", "dead": "pane_dead",
        "bound_command": "@organizer_command", "bound_start_command": "@organizer_start_command",
        "thread": "@organizer_thread", "role": "@organizer_role",
        "worktree": "@organizer_worktree", "review_dir": "@organizer_review_dir",
        "issue": "@organizer_issue", "editor_dir": "@organizer_editor_dir",
        "cwd": "pane_current_path",
    }

    def __init__(self, socket=None):
        self.prefix = ["tmux"] + (["-S", socket] if socket else [])

    def call(self, *args):
        return run(*self.prefix, *args)

    def panes(self):
        fmt = "\t".join("#{" + field + "}" for field in self.fields.values())
        output = self.call("list-panes", "-a", "-F", fmt)
        return [dict(zip(self.fields, line.split("\t"))) for line in output.splitlines()]

    def pane(self, pane_id):
        if not re.fullmatch(r"%\d+", pane_id):
            raise TaskError("Use an explicit pane ID such as %12 (from inventory).")
        for pane in self.panes():
            if pane["pane_id"] == pane_id:
                return pane
        raise TaskError(f"Pane {pane_id} no longer exists; inspect inventory again.")

    def session(self, value):
        sessions = {(p["session_id"], p["session"]) for p in self.panes()}
        matches = [sid for sid, name in sessions if value in (sid, name)]
        if len(matches) != 1:
            raise TaskError(f"Expected one exact session match for {value!r}; inspect inventory.")
        return matches[0]

    def option(self, target, name, value, pane=False):
        self.call("set-option", "-p" if pane else "-w", "-t", target, name, value)


def task_details(args):
    try:
        thread = str(UUID(args.thread))
    except ValueError:
        raise TaskError("--thread must be a Codex thread UUID.") from None
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,17}", args.name):
        raise TaskError("--name must be 1–18 lowercase letters, digits, or hyphens.")
    worktree = Path(args.worktree).resolve()
    review = Path(args.review_dir).resolve()
    registered = {Path(row["worktree"]).resolve() for row in worktrees(args.workspace)}
    if worktree not in registered or not worktree.is_dir():
        raise TaskError(f"Not an existing super worktree: {worktree}")
    if not review.is_dir() or not review.is_relative_to(worktree):
        raise TaskError("--review-dir must be an existing directory inside the worktree.")
    return {"thread": thread, "worktree": str(worktree), "review_dir": str(review),
            "issue": args.issue or ""}


def executable(name):
    path = shutil.which(name)
    if path is None:
        raise TaskError(f"{name} is not on PATH.")
    return path


def bind(tmux, pane_id, details, name, direct=False):
    pane = tmux.pane(pane_id)
    window_id = pane["window_id"]
    for other in tmux.panes():
        if other["window_id"] == window_id and other["thread"] not in ("", details["thread"]):
            raise TaskError(f"Window {window_id} is associated with another thread.")
        if (other["thread"] == details["thread"] and other["role"] == "codex"
                and other["pane_id"] != pane_id):
            raise TaskError(f"Thread already has a Codex pane: {other['pane_id']}")
    if pane["role"] == "editor":
        raise TaskError("Cannot bind an editor pane as the Codex pane.")
    # Only initial binding pins a name; repeated adoption preserves user renames.
    if not pane["thread"]:
        tmux.call("rename-window", "-t", window_id, name)
        tmux.option(window_id, "automatic-rename", "off")
    for key, value in details.items():
        tmux.option(window_id, "@organizer_" + key, value)
    tmux.option(pane_id, "@organizer_role", "codex", pane=True)
    # An adopted interactive shell survives Codex exiting. Directly launched
    # panes instead exit with Codex; their startup command detects respawning.
    tmux.option(pane_id, "@organizer_command", "" if direct else pane["command"], pane=True)
    tmux.option(pane_id, "@organizer_start_command", pane["start_command"], pane=True)
    return tmux.pane(pane_id)


def open_task(tmux, args, details):
    session_id = tmux.session(args.session)
    matches = [p for p in tmux.panes()
               if p["thread"] == details["thread"] and p["role"] == "codex"]
    if matches:
        if len(matches) != 1:
            raise TaskError("Multiple Codex panes match this thread; inspect inventory.")
        pane = matches[0]
        if (pane["dead"] == "1" or pane["start_command"] != pane["bound_start_command"]
                or (pane["bound_command"] and pane["command"] != pane["bound_command"])):
            raise TaskError(f"Pane {pane['pane_id']} no longer has its bound Codex process; "
                            "inspect inventory and explicitly rebind a confirmed Codex pane.")
        if pane["session_id"] != session_id:
            raise TaskError(f"Thread already has a window in session {pane['session']!r}.")
        if (pane["worktree"] != details["worktree"]
                or pane["review_dir"] != details["review_dir"]):
            raise TaskError("Existing task paths differ; use bind explicitly to update the association.")
        return {"created": False, **pane}
    pane_id = tmux.call("new-window", "-d", "-t", session_id + ":", "-n", args.name,
                        "-c", details["worktree"], "-P", "-F", "#{pane_id}",
                        executable("codex"), "resume", details["thread"], "--cd", details["worktree"])
    return {"created": True, **bind(tmux, pane_id, details, args.name, direct=True)}


def edit(tmux, pane_id, focus):
    pane = tmux.pane(pane_id)
    if pane["role"] != "codex" or not pane["thread"]:
        raise TaskError("Bind the task's Codex pane before opening its editor.")
    review = Path(pane["review_dir"])
    worktree = Path(pane["worktree"])
    if (not review.is_dir() or not worktree.is_dir()
            or not review.resolve().is_relative_to(worktree.resolve())):
        raise TaskError("The recorded review directory is missing or outside the worktree; rebind it.")
    matches = [p for p in tmux.panes() if p["window_id"] == pane["window_id"]
               and p["role"] == "editor" and p["editor_dir"] == str(review)
               and p["command"] == "nvim" and p["cwd"] == str(review)]
    if len(matches) > 1:
        raise TaskError("Multiple managed editors match; choose a pane from inventory.")
    if matches:
        editor = matches[0]
        created = False
    else:
        editor_id = tmux.call("split-window", "-d", "-h", "-l", "50%", "-t", pane_id,
                             "-c", str(review), "-P", "-F", "#{pane_id}", executable("nvim"), ".")
        tmux.option(editor_id, "@organizer_role", "editor", pane=True)
        tmux.option(editor_id, "@organizer_editor_dir", str(review), pane=True)
        editor = tmux.pane(editor_id)
        created = True
    if focus:
        tmux.call("select-pane", "-t", editor["pane_id"])
        tmux.call("select-window", "-t", editor["session_id"] + ":" + editor["window_id"])
    return {"created": created, **editor}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=Path(__file__).resolve().parents[3],
                        help="super checkout whose Git worktrees to inventory")
    parser.add_argument("--socket", help="explicit tmux socket path (tmux -S)")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("inventory", help="list super worktrees and tmux panes as JSON")
    for command in ("open", "bind"):
        sub = commands.add_parser(command)
        sub.add_argument("--session" if command == "open" else "--pane", required=True)
        sub.add_argument("--thread", required=True)
        sub.add_argument("--worktree", required=True)
        sub.add_argument("--review-dir", required=True)
        sub.add_argument("--name", required=True)
        sub.add_argument("--issue", help="Beads issue ID; stored as a navigation hint")
    sub = commands.add_parser("edit", help="open or reuse a managed Neovim pane on the right")
    sub.add_argument("--pane", required=True, help="task's Codex pane ID")
    sub.add_argument("--focus", action="store_true", help="select the editor and its window")
    args = parser.parse_args()
    tmux = Tmux(args.socket)
    try:
        if args.command == "inventory":
            result = {"worktrees": worktrees(args.workspace)}
            try:
                result["panes"] = tmux.panes()
            except (TaskError, OSError) as error:
                result.update(panes=[], tmux_error=str(error))
        elif args.command == "edit":
            result = edit(tmux, args.pane, args.focus)
        else:
            details = task_details(args)
            result = (open_task(tmux, args, details) if args.command == "open"
                      else bind(tmux, args.pane, details, args.name))
        print(json.dumps(result, indent=2))
    except (TaskError, OSError) as error:
        print(json.dumps({"error": str(error)}), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
