"""Write one Markdown file per platform (LINKEDIN_POSTS.md, INSTAGRAM_POSTS.md):
concepts > sub-topics > links.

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

UNSORTED = "Unsorted (needs review)"
SOURCE_LABEL = {"linkedin": "LinkedIn", "instagram": "Instagram"}


def output_path(source: str, kb_dir: Path = KB_DIR) -> Path:
    return kb_dir / f"{source.upper()}_POSTS.md"


def render_all(posts: dict[str, Post], kb_dir: Path = KB_DIR) -> dict[str, Path]:
    """Write one file per platform that has posts. Returns {source: path}."""
    written = {}
    for source in SOURCE_LABEL:
        subset = {u: p for u, p in posts.items() if p.source == source}
        if subset:
            out = output_path(source, kb_dir)
            render(subset, out, title=f"Saved {SOURCE_LABEL[source]} posts")
            written[source] = out
    return written


def render(posts: dict[str, Post], out: Path, title: str = "Saved posts") -> str:
    groups: dict[str, dict[str, list[Post]]] = {}
    for p in posts.values():
        concept = p.concept or UNSORTED
        sub = p.subtopic or ("" if concept == UNSORTED else "General")
        groups.setdefault(concept, {}).setdefault(sub, []).append(p)

    def concept_order(c: str):
        return (c == UNSORTED, c == NON_TECH, c.lower())

    concepts = sorted(groups, key=concept_order)

    lines = [
        f"# {title}",
        "",
        f"_{len(posts)} posts · "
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
