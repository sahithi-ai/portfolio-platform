"""Post model, URL canonicalisation and the JSON state file.

The state file (data/posts.json) is the source of truth. Every saved post is
keyed by its canonical URL, so re-running any collector never creates
duplicates and never drops a link that was collected earlier.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

# Where your collected posts live. Point KB_DIR at a clone of a PRIVATE repo:
# the data holds other people's post text and your reading/job-search history,
# so it should not sit in this (public) code repo. Default: ./kb (git-ignored).
KB_DIR = Path(os.environ.get("KB_DIR", Path(__file__).parent / "kb")).expanduser()
STATE_PATH = KB_DIR / "data" / "posts.json"

# What counts as a "saved post" link on each platform.
URL_PATTERNS = {
    "linkedin": re.compile(
        r"https?://(?:[a-z]{2,3}\.)?linkedin\.com/"
        r"(?:posts/[^\s\"'<>,)]+|feed/update/[^\s\"'<>,)]+|pulse/[^\s\"'<>,)]+"
        r"|events/[^\s\"'<>,)]+|learning/[^\s\"'<>,)]+)",
        re.I,
    ),
    "instagram": re.compile(
        r"https?://(?:www\.)?instagram\.com/(?:[\w.]+/)?(?:p|reel|reels|tv)/[\w-]+/?",
        re.I,
    ),
}


@dataclass
class Post:
    url: str
    source: str  # "linkedin" | "instagram"
    author: str = ""
    text: str = ""  # caption / post body, used only for classification
    saved_at: str = ""
    # Filled in by the classifier. Edit these by hand in posts.json to override;
    # the classifier only touches posts whose concept is empty.
    title: str = ""
    concept: str = ""
    subtopic: str = ""
    technical: bool | None = None
    extra: dict = field(default_factory=dict)


def canonical_url(url: str) -> str:
    """Strip tracking params, fragments and trailing slashes so the same post
    collected twice (export + live scan) maps to one key."""
    url = url.strip().rstrip(".,;")
    parts = urlsplit(url)
    host = parts.netloc.lower()
    if host.endswith("linkedin.com"):
        host = "www.linkedin.com"
    elif host.endswith("instagram.com"):
        host = "www.instagram.com"
    path = parts.path.rstrip("/")
    if host == "www.instagram.com":
        # /<user>/p/<id> and /p/<id> are the same post
        m = re.search(r"/(p|reel|reels|tv)/([\w-]+)", path)
        if m:
            kind = "reel" if m.group(1) in ("reel", "reels") else m.group(1)
            path = f"/{kind}/{m.group(2)}"
    return urlunsplit(("https", host, path, "", ""))


def detect_source(url: str) -> str | None:
    for source, pattern in URL_PATTERNS.items():
        if pattern.search(url):
            return source
    return None


def _clean(s: str) -> str:
    """Drop lone UTF-16 surrogates (left when a browser cuts text mid-emoji or
    mid 𝗯𝗼𝗹𝗱 character), and turn LinkedIn's 𝗯𝗼𝗹𝗱/𝘪𝘵𝘢𝘭𝘪𝘤 letters into plain text."""
    import unicodedata

    s = s.encode("utf-16", "surrogatepass").decode("utf-16", "ignore") if s else s
    s = "".join(ch for ch in s if not 0xD800 <= ord(ch) <= 0xDFFF)
    return unicodedata.normalize("NFKC", s).strip()


def load(path: Path = STATE_PATH) -> dict[str, Post]:
    if not path.exists():
        return {}
    raw = json.loads(path.read_text(encoding="utf-8"))
    return {p["url"]: Post(**p) for p in raw}


def save(posts: dict[str, Post], path: Path = STATE_PATH) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    ordered = sorted(posts.values(), key=lambda p: (p.source, p.url))
    tmp = path.with_suffix(".tmp")  # write-then-rename so a crash never leaves a half file
    tmp.write_text(
        json.dumps([asdict(p) for p in ordered], indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    tmp.replace(path)


def merge(posts: dict[str, Post], incoming: list[Post]) -> int:
    """Add new posts; enrich existing ones with any metadata they lacked.
    Never removes or overwrites. Returns the number of new posts."""
    added = 0
    for new in incoming:
        new.url = canonical_url(new.url)
        new.author, new.text = _clean(new.author), _clean(new.text)
        old = posts.get(new.url)
        if old is None:
            posts[new.url] = new
            added += 1
            continue
        for attr in ("author", "saved_at"):
            if not getattr(old, attr) and getattr(new, attr):
                setattr(old, attr, getattr(new, attr))
        if len(new.text) > len(old.text):
            old.text = new.text
    return added
