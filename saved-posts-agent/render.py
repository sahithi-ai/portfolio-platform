"""Write SAVED_POSTS.md: one file, concepts > sub-topics > links.

Technical concepts come first, then "Non-technical", then posts that have no
caption yet (still linked, so nothing is lost). The render refuses to write a
file that is missing any URL from the state file.
"""
from __future__ import annotations

import re
from datetime import date
from pathlib import Path

from classifier import NON_TECH
from store import KB_DIR, Post

OUTPUT = KB_DIR / "SAVED_POSTS.md"
UNSORTED = "Unsorted (no caption yet)"
SOURCE_LABEL = {"linkedin": "LinkedIn", "instagram": "Instagram"}


def render(posts: dict[str, Post], out: Path = OUTPUT) -> str:
    groups: dict[str, dict[str, list[Post]]] = {}
    for p in posts.values():
        concept = p.concept or UNSORTED
        sub = p.subtopic or ("" if concept == UNSORTED else "General")
        groups.setdefault(concept, {}).setdefault(sub, []).append(p)

    def concept_order(c: str):
        return (c == UNSORTED, c == NON_TECH, c.lower())

    concepts = sorted(groups, key=concept_order)
    counts = {s: sum(p.source == s for p in posts.values()) for s in SOURCE_LABEL}

    lines = [
        "# Saved posts — technical knowledge base",
        "",
        f"_{len(posts)} posts ({counts['linkedin']} LinkedIn, {counts['instagram']} Instagram) · "
        f"generated {date.today().isoformat()} by saved-posts-agent. "
        "Edit concepts in `data/posts.json`, not here — this file is regenerated._",
        "",
        "## Contents",
        "",
    ]
    for c in concepts:
        n = sum(len(v) for v in groups[c].values())
        lines.append(f"- [{c}](#{_anchor(c)}) ({n})")
    lines.append("")

    for c in concepts:
        lines += [f"## {c}", ""]
        for sub in sorted(groups[c], key=str.lower):
            if sub:
                lines += [f"### {sub}", ""]
            for p in sorted(groups[c][sub], key=lambda x: (x.title or x.url).lower()):
                lines.append(_entry(p))
            lines.append("")

    md = "\n".join(lines).rstrip() + "\n"
    missing = [u for u in posts if f"({u})" not in md]
    if missing:
        raise RuntimeError(f"{len(missing)} links would be dropped, refusing to write: {missing[:3]}")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(md, encoding="utf-8")
    return md


def _entry(p: Post) -> str:
    label = p.title or _fallback_label(p)
    label = label.replace("[", "(").replace("]", ")")
    meta = [SOURCE_LABEL.get(p.source, p.source)]
    if p.author:
        meta.append(p.author)
    if p.saved_at:
        meta.append(p.saved_at[:10])
    return f"- [{label}]({p.url}) — " + " · ".join(meta)


def _fallback_label(p: Post) -> str:
    if p.author:
        return f"Post by {p.author}"
    return p.url.split("/")[-1][:40] or p.url


def _anchor(heading: str) -> str:
    """GitHub's heading anchor rules: lowercase, drop punctuation, spaces to '-'."""
    a = heading.strip().lower()
    a = re.sub(r"[^\w\- ]", "", a)
    return a.replace(" ", "-")
