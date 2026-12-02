#!/usr/bin/env python3
"""Remove Claude Code sessions with no activity in the last N days (default 35).

Dry run by default: it only lists what it would remove. Pass --apply to move
those files into a dated folder in the Trash (reversible), or --apply --delete
to remove them permanently.

A session is every file keyed by its session ID:
  ~/.claude/projects/<project>/<id>.jsonl                  transcript
  ~/.claude/projects/<project>/<id>/                       subagents, tool results, title
  ~/.claude/projects/<project>/<id>.desktop-released.json
  ~/.claude/file-history/<id>/
  ~/.claude/session-env/<id>/

A session's age is its *newest* modification time across all of those, so a
session whose subagent or file history changed recently is kept. Never touched:
projects/<project>/memory/ (Claude's memory), settings, anything not named by
a session ID, and Claude Desktop's own sidebar records -- a Desktop session
whose transcript is removed can no longer be reopened.

Usage:
  python3 claude_cleanup.py                 # dry run, keep the last 35 days
  python3 claude_cleanup.py --days 60       # dry run with a different cutoff
  python3 claude_cleanup.py --apply         # move old sessions to the Trash
  python3 claude_cleanup.py --apply --delete   # remove permanently
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

SESSION_ID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
# Sibling files next to a transcript that belong to the same session.
SESSION_SUFFIXES = (".jsonl", ".desktop-released.json")
# Top-level ~/.claude folders whose children are named by session ID.
PER_SESSION_DIRS = ("file-history", "session-env")


@dataclass
class Session:
    session_id: str
    paths: list[Path] = field(default_factory=list)
    newest_mtime: float = 0.0
    size: int = 0


def _walk_stats(path: Path) -> tuple[float, int]:
    """Newest mtime and total size of a file or folder tree, ignoring symlinks."""
    if path.is_symlink():
        return path.lstat().st_mtime, 0
    if path.is_file():
        st = path.stat()
        return st.st_mtime, st.st_size
    newest, size = path.stat().st_mtime, 0
    for root, dirs, files in os.walk(path, followlinks=False):
        for name in files + dirs:
            p = Path(root, name)
            try:
                st = p.lstat()
            except OSError:
                continue  # vanished mid-walk (a live session writing); skip it
            newest = max(newest, st.st_mtime)
            if p.is_file() and not p.is_symlink():
                size += st.st_size
    return newest, size


def find_sessions(claude_dir: Path) -> dict[str, Session]:
    sessions: dict[str, Session] = {}

    def add(session_id: str, path: Path) -> None:
        s = sessions.setdefault(session_id, Session(session_id))
        mtime, size = _walk_stats(path)
        s.paths.append(path)
        s.newest_mtime = max(s.newest_mtime, mtime)
        s.size += size

    projects = claude_dir / "projects"
    if projects.is_dir():
        for project in sorted(projects.iterdir()):
            if not project.is_dir() or project.is_symlink():
                continue
            for entry in sorted(project.iterdir()):
                name = entry.name
                if entry.is_dir() and SESSION_ID.fullmatch(name):
                    add(name, entry)
                    continue
                for suffix in SESSION_SUFFIXES:
                    stem = name[: -len(suffix)] if name.endswith(suffix) else None
                    if stem and SESSION_ID.fullmatch(stem) and entry.is_file():
                        add(stem, entry)
                        break
                # Anything else (notably memory/) is deliberately left alone.

    for top in PER_SESSION_DIRS:
        d = claude_dir / top
        if d.is_dir():
            for entry in sorted(d.iterdir()):
                if SESSION_ID.fullmatch(entry.name) and not entry.is_symlink():
                    add(entry.name, entry)

    return sessions


def _trash_root() -> Path:
    stamp = time.strftime("%Y%m%d-%H%M%S")
    if sys.platform == "darwin":
        base = Path.home() / ".Trash"
    else:  # freedesktop trash location, good enough as a holding folder
        base = (
            Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share"))
            / "Trash/files"
        )
    return base / f"claude-cleanup-{stamp}"


def _remove(path: Path, claude_dir: Path, trash: Path | None) -> None:
    if trash is None:
        if path.is_dir() and not path.is_symlink():
            shutil.rmtree(path)
        else:
            path.unlink()
        return
    # Keep the layout under the trash folder, so a session can be put back.
    dest = trash / path.relative_to(claude_dir)
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(path), str(dest))


def _fmt_size(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n} B"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument(
        "--days",
        type=int,
        default=35,
        help="keep sessions active within this many days (default 35)",
    )
    ap.add_argument(
        "--claude-dir",
        type=Path,
        default=Path.home() / ".claude",
        help="Claude Code data folder (default ~/.claude)",
    )
    ap.add_argument(
        "--apply",
        action="store_true",
        help="actually remove; without it this is a dry run",
    )
    ap.add_argument(
        "--delete",
        action="store_true",
        help="with --apply, delete permanently instead of moving to the Trash",
    )
    ap.add_argument(
        "--trash-dir",
        type=Path,
        help="folder to move removed sessions into (default: a dated folder in the Trash)",
    )
    ap.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="list every path, not just one line per session",
    )
    args = ap.parse_args(argv)

    if args.days < 1:
        ap.error("--days must be at least 1")
    if args.delete and not args.apply:
        ap.error("--delete only makes sense with --apply")
    claude_dir = args.claude_dir.expanduser().resolve()
    if not (claude_dir / "projects").is_dir():
        print(f"No projects folder in {claude_dir}; nothing to do.", file=sys.stderr)
        return 1

    cutoff = time.time() - args.days * 86400
    sessions = find_sessions(claude_dir)
    old = sorted(
        (s for s in sessions.values() if s.newest_mtime < cutoff),
        key=lambda s: s.newest_mtime,
    )
    kept = len(sessions) - len(old)
    total = sum(s.size for s in old)

    mode = (
        "DRY RUN"
        if not args.apply
        else ("DELETING" if args.delete else "MOVING TO TRASH")
    )
    print(f"{mode}: {claude_dir}, keeping sessions active in the last {args.days} days")
    for s in old:
        last = time.strftime("%Y-%m-%d", time.localtime(s.newest_mtime))
        print(
            f"  {s.session_id}  last active {last}  {_fmt_size(s.size):>9}  {len(s.paths)} item(s)"
        )
        if args.verbose:
            for p in s.paths:
                print(f"      {p.relative_to(claude_dir)}")
    print(f"{len(old)} session(s) to remove ({_fmt_size(total)}); {kept} kept.")

    if not args.apply:
        print("Nothing changed. Re-run with --apply to move these to the Trash.")
        return 0
    if not old:
        return 0

    trash = (
        None
        if args.delete
        else (args.trash_dir.expanduser() if args.trash_dir else _trash_root())
    )
    failures = 0
    for s in old:
        for p in s.paths:
            if not (p.exists() or p.is_symlink()):
                continue  # already gone, e.g. a re-run; keeps this idempotent
            try:
                _remove(p, claude_dir, trash)
            except OSError as exc:
                failures += 1
                print(f"  could not remove {p}: {exc}", file=sys.stderr)
    where = "permanently deleted" if trash is None else f"moved to {trash}"
    print(
        f"Done: {len(old)} session(s) {where}"
        + (f", {failures} error(s)" if failures else "")
        + "."
    )
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
