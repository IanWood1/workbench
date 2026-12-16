#!/usr/bin/env python3
"""Check actual Git objects, including versions removed before a push."""

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile


LOCAL_PATHS = re.compile(
    rb"^(?:projects(?:-emu)?|research|plans|reviews|\.?beads|\.cache|\.codex|"
    rb"\.agent-board|\.direnv|\.venv)(?:/|$)"
    rb"|(?:^|/)(?:LOCAL_CONTEXT\.md|\.env(?:\..*)?|codex-session-.*\.md|"
    rb"settings\.local\.json|id_rsa|id_ed25519|.*\.(?:sqlite3?|db|p12|pfx|pem|key|log))$",
    re.IGNORECASE,
)
SHARED_PATHS = {
    b"projects/.gitkeep", b"projects/worktrees/.gitkeep",
    b"projects-emu/.gitkeep", b"projects-emu/worktrees/.gitkeep",
    b"plans/.gitkeep", b"reviews/.gitkeep", b".env.example",
}
PRIVATE_TEXT = {
    "private IPv4 address": re.compile(
        rb"(?<![\w.])(?:10\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01])|192\.168)"
        rb"\.\d{1,3}\.\d{1,3}(?!\w|\.\d)"
    ),
    "login at an IP address": re.compile(rb"(?<![\w.-])[\w.-]+@(?:\d{1,3}\.){3}\d{1,3}\b"),
    "internal hostname": re.compile(
        rb"\b[\w-]+\.(?:corp|internal|intranet|sharepoint\.com|atlassian\.net)\b", re.I
    ),
    "personal home directory": re.compile(rb"/(?:home|Users)/(?!original\b)[\w.-]+(?:/|\b)"),
    "email address (use a GitHub no-reply or example address)": re.compile(
        rb"(?<![\w.+-])(?!(?:git|noreply)@github\.com(?![\w-]|\.\w))[\w.+-]+@"
        rb"(?!(?:[\w-]+\.)*(?:noreply\.github\.com|example\.(?:com|net|org)|example|invalid|test)(?![\w-]|\.\w))"
        rb"(?:[\w-]+\.)+[a-z]{2,}\b", re.I
    ),
}


def git(*args):
    return subprocess.check_output(["git", *args])


def check_text(data, label):
    for reason, pattern in PRIVATE_TEXT.items():
        match = pattern.search(data)
        if match:
            line = data.count(b"\n", 0, match.start()) + 1
            raise ValueError(f"{label}, line {line}: {reason}")


def collect_files(listing, objects, names, *, commit=None):
    # ls-files --stage and ls-tree both use three fields followed by TAB and path.
    for record in listing.split(b"\0"):
        if not record:
            continue
        header, path = record.split(b"\t", 1)
        mode, second, third = header.split()
        if mode == b"160000" or third in (b"1", b"2", b"3"):
            raise ValueError("Cannot check a nested repository or unmerged entry")
        oid = third if second == b"blob" else second
        check_text(path, "file name")
        # Only the published root tracked the shared config in .cache.
        # Its contents still go through the normal secret and privacy checks.
        original_config = (
            commit == b"06015525be66da77fb842d4c909ed9462af6599c"
            and path == b".cache/peanut-review/.peanut-review.json"
        )
        if path not in SHARED_PATHS and not original_config and LOCAL_PATHS.search(path):
            raise ValueError(f"Local-only path in Git (object {oid[:12].decode()})")
        names.add(path)
        # Preserve the file types used by path-specific Gitleaks rules, even after renames.
        label = os.fsdecode(path)
        suffix = Path(label).suffix.lower()
        if label.lower().endswith("nuget.config"):
            suffix = ".nuget.config"
        elif suffix not in {".php", ".tf", ".hcl", ".yaml", ".yml"}:
            suffix = ""
        objects.setdefault(oid.decode() + suffix, f"object {oid[:12].decode()}")


def collect_history(tip, previous, objects, names, seen):
    kind = git("cat-file", "-t", tip).strip()
    while kind == b"tag":
        objects[tip.decode()] = f"tag {tip[:12].decode()}"
        tip = git("cat-file", "tag", tip).splitlines()[0].split()[1]
        kind = git("cat-file", "-t", tip).strip()
    if kind != b"commit":
        raise ValueError("Can only verify branches and tags pointing to commits")
    if git("rev-parse", "--is-shallow-repository").strip() == b"true":
        raise ValueError("Fetch the full history before checking publication")
    revisions = [tip]
    # A new ref or an unknown remote base needs a full ancestry check.
    if previous and not subprocess.run(
        ["git", "cat-file", "-e", previous + b"^{commit}"], stderr=subprocess.DEVNULL
    ).returncode:
        revisions.append(b"^" + previous)
    for commit in git("rev-list", *revisions, "--").splitlines():
        if commit in seen:
            continue
        seen.add(commit)
        objects[commit.decode()] = f"commit {commit[:12].decode()}"
        collect_files(git("ls-tree", "-rz", commit), objects, names, commit=commit)


def scan(objects, names, payloads=None):
    payloads = payloads or {}
    if not objects and not names and not payloads:
        return
    common = Path(os.fsdecode(git("rev-parse", "--git-common-dir").strip())).resolve()
    executable = common / "workbench-hooks/bin/gitleaks"
    if not executable.is_file():
        raise ValueError("Run scripts/install-hooks.sh to install Gitleaks")
    # Materialize symlink targets as plain text. Keep names out of scanner diagnostics.
    with tempfile.TemporaryDirectory(prefix="workbench-scan-") as directory:
        (Path(directory) / "names").write_bytes(b"\n".join(sorted(names)))
        for name, data in payloads.items():
            if len(data) > 5 * 1024 * 1024 or b"\0" in data:
                raise ValueError("Commit metadata exceeds scan limits or contains binary content")
            check_text(data, "proposed commit metadata")
            (Path(directory) / name).write_bytes(data)
        with subprocess.Popen(
            ["git", "cat-file", "--batch"], stdin=subprocess.PIPE, stdout=subprocess.PIPE
        ) as reader:
            for name, label in objects.items():
                oid = name.partition(".")[0].encode()
                reader.stdin.write(oid + b"\n")
                reader.stdin.flush()
                object_id, _, raw_size = reader.stdout.readline().split()
                size = int(raw_size)
                if size > 5 * 1024 * 1024:
                    raise ValueError(f"{label}: object exceeds the 5 MiB scan limit")
                data = reader.stdout.read(size)
                if object_id != oid or reader.stdout.read(1) != b"\n" or len(data) != size:
                    raise ValueError("Incomplete Git object")
                if b"\0" in data:
                    raise ValueError(f"{label}: cannot check binary content")
                check_text(data, label)
                (Path(directory) / name).write_bytes(data)
        if reader.returncode:
            raise ValueError("Git could not read all objects")
        result = subprocess.run(
            [executable, "dir", "--no-banner", "--redact", "--ignore-gitleaks-allow",
             "--report-format=json", "--report-path=-", directory],
            cwd=directory,
            env={k: v for k, v in os.environ.items() if not k.startswith("GITLEAKS_")},
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        )
        if result.returncode:
            # Reports contain secret values and temporary paths. Print only
            # validated rule IDs, line numbers, and stable object categories.
            diagnostics = []
            try:
                findings = json.loads(result.stdout)
                if not isinstance(findings, list):
                    raise ValueError("Invalid report")
                for finding in findings:
                    name = Path(finding["File"]).name
                    rule = finding["RuleID"]
                    line = finding["StartLine"]
                    if (not isinstance(rule, str)
                            or not re.fullmatch(r"[a-z0-9-]{1,80}", rule)
                            or type(line) is not int or line < 1):
                        raise ValueError("Invalid report")
                    if name in payloads:
                        label = "proposed commit metadata"
                    elif name == "names":
                        label = "file or ref name"
                    elif name in objects:
                        label = "object " + name.partition(".")[0][:12]
                    else:
                        raise ValueError("Invalid report")
                    diagnostics.append(f"{label}:{line}: {rule}")
            except (ValueError, TypeError, KeyError):
                diagnostics = []
            for diagnostic in diagnostics:
                print(diagnostic, file=sys.stderr)
            raise ValueError("Gitleaks reported a finding or could not complete the scan")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--index", action="store_true")
    mode.add_argument("--history", action="store_true")
    mode.add_argument("--pre-push", action="store_true")
    mode.add_argument("--commit-msg", type=Path, metavar="FILE")
    args = parser.parse_args()
    os.environ["GIT_NO_REPLACE_OBJECTS"] = "1"
    objects = {}
    names = set()
    seen = set()
    payloads = {}
    if args.commit_msg:
        try:
            message = args.commit_msg.read_bytes()
            identities = b"\n".join(
                subprocess.check_output(["git", "var", variable], stderr=subprocess.PIPE)
                for variable in ("GIT_AUTHOR_IDENT", "GIT_COMMITTER_IDENT")
            )
        except (OSError, subprocess.CalledProcessError):
            raise ValueError("Could not read proposed commit message or identities") from None
        payloads["commit-metadata"] = identities + b"\n" + message
    elif args.index:
        collect_files(git("ls-files", "--stage", "-z"), objects, names)
    elif args.history:
        collect_history(git("rev-parse", "HEAD").strip(), None, objects, names, seen)
    else:
        for line in sys.stdin.buffer:
            _, tip, destination, previous = line.split()
            if not tip.strip(b"0"):
                continue
            check_text(destination, "remote ref")
            names.add(destination)
            collect_history(tip, previous, objects, names, seen)
    scan(objects, names, payloads)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        sys.exit(f"Publication check failed: {error}")
