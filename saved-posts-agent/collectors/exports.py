"""Import saved posts from the official LinkedIn / Instagram data exports.

Both platforms change their export layout from time to time, so this does not
depend on exact file names or column names. It walks the export folder (or
.zip), and pulls every saved-post URL out of any .json/.csv/.html/.txt file,
keeping whatever author/date/text sits next to it.

LinkedIn:  Settings > Data privacy > Get a copy of your data
Instagram: Accounts Center > Your information and permissions >
           Download your information  (choose JSON, include "Saved")
"""
from __future__ import annotations

import csv
import json
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

from store import URL_PATTERNS, Post

TEXT_SUFFIXES = {".json", ".csv", ".html", ".htm", ".txt"}


def import_export(path: str | Path, source: str) -> list[Post]:
    path = Path(path)
    if path.suffix.lower() == ".zip":
        with TemporaryDirectory() as tmp:
            with zipfile.ZipFile(path) as zf:
                zf.extractall(tmp)
            return _walk(Path(tmp), source)
    return _walk(path, source)


def _walk(root: Path, source: str) -> list[Post]:
    files = [root] if root.is_file() else sorted(root.rglob("*"))
    posts: list[Post] = []
    for f in files:
        if not f.is_file() or f.suffix.lower() not in TEXT_SUFFIXES:
            continue
        # In a full export, only look at files about saved items. A single
        # file passed directly is always read.
        if root.is_dir() and "saved" not in str(f.relative_to(root)).lower():
            continue
        text = f.read_text(encoding="utf-8", errors="replace")
        if f.suffix.lower() == ".json":
            posts += _from_json(text, source)
        elif f.suffix.lower() == ".csv":
            posts += _from_csv(text, source)
        else:
            posts += _from_text(text, source)
    return posts


def _from_text(text: str, source: str) -> list[Post]:
    return [Post(url=u, source=source) for u in URL_PATTERNS[source].findall(text)]


def _from_csv(text: str, source: str) -> list[Post]:
    posts = []
    for row in csv.DictReader(text.splitlines()):
        blob = " ".join(str(v) for v in row.values() if v)
        for url in URL_PATTERNS[source].findall(blob):
            lowered = {(k or "").lower(): (v or "") for k, v in row.items()}
            posts.append(
                Post(
                    url=url,
                    source=source,
                    author=_first(lowered, "author", "owner", "name"),
                    saved_at=_first(lowered, "saved", "date", "time"),
                    text=_first(lowered, "title", "text", "content", "caption"),
                )
            )
    return posts


def _first(row: dict, *needles: str) -> str:
    for needle in needles:
        for key, value in row.items():
            if needle in key and value and "http" not in value:
                return value.strip()
    return ""


def _from_json(text: str, source: str) -> list[Post]:
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return _from_text(text, source)
    posts: list[Post] = []
    _visit(data, source, posts, context={})
    return posts


def _visit(node, source: str, out: list[Post], context: dict) -> None:
    """Depth-first walk. `context` carries the nearest enclosing title/owner,
    which is where Instagram puts the account name of a saved post."""
    if isinstance(node, dict):
        ctx = dict(context)
        for key in ("title", "owner", "author", "name"):
            if isinstance(node.get(key), str) and node[key]:
                ctx["author"] = node[key]
        ts = node.get("timestamp")
        if isinstance(ts, (int, float)) and ts > 0:
            ctx["saved_at"] = datetime.fromtimestamp(ts, timezone.utc).date().isoformat()
        for value in node.values():
            if isinstance(value, (dict, list)):
                _visit(value, source, out, ctx)
        for value in node.values():
            if isinstance(value, str):
                for url in URL_PATTERNS[source].findall(value):
                    out.append(
                        Post(
                            url=url,
                            source=source,
                            author=ctx.get("author", ""),
                            saved_at=ctx.get("saved_at", ""),
                        )
                    )
    elif isinstance(node, list):
        for item in node:
            _visit(item, source, out, context)
