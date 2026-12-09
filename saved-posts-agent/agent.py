#!/usr/bin/env python3
"""saved-posts-agent: LinkedIn + Instagram saved posts -> one organised Markdown file per platform.

  python agent.py import  --linkedin ~/Downloads/linkedin-export.zip
  python agent.py import  --instagram ~/Downloads/instagram-export.zip
  python agent.py scan    --linkedin --instagram --instagram-user <handle>
  python agent.py classify
  python agent.py render
  python agent.py run     [--linkedin] [--instagram --instagram-user <h>] [--push]

`run` = scan (live, for whichever platforms you pass) + classify + render
(+ git commit/push of LINKEDIN_POSTS.md, INSTAGRAM_POSTS.md and data/posts.json in $KB_DIR with --push).

Set KB_DIR to a clone of your PRIVATE knowledge-base repo.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))

import store  # noqa: E402
from classifier import classify  # noqa: E402
from render import output_path, render_all  # noqa: E402


def cmd_import(a) -> None:
    from collectors.exports import import_export

    posts = store.load()
    for source in ("linkedin", "instagram"):
        path = getattr(a, source)
        if path:
            found = import_export(path, source)
            added = store.merge(posts, found)
            print(f"{source}: {len(found)} links in export, {added} new")
    store.save(posts)


def cmd_scan(a) -> None:
    from collectors.live import scrape

    posts = store.load()
    for source in ("linkedin", "instagram"):
        if getattr(a, source):
            found = scrape(source, username=a.instagram_user or "", max_posts=a.max, headless=a.headless)
            added = store.merge(posts, found)
            print(f"{source}: {len(found)} saved posts on page, {added} new")
    store.save(posts)


def cmd_classify(a) -> None:
    posts = store.load()
    n = classify(posts, force=a.force)
    store.save(posts)
    print(f"classified {n} posts")


def cmd_render(_a) -> None:
    posts = store.load()
    for source, path in render_all(posts).items():
        n = sum(p.source == source for p in posts.values())
        print(f"wrote {path.name} with {n} posts")


def cmd_run(a) -> None:
    if a.linkedin or a.instagram:
        cmd_scan(a)
    cmd_classify(a)
    cmd_render(a)
    if a.push:
        files = [str(output_path(s)) for s in ("linkedin", "instagram") if output_path(s).exists()]
        files.append(str(store.STATE_PATH))
        subprocess.run(["git", "-C", str(store.KB_DIR), "add", *files], check=True)
        if subprocess.run(["git", "-C", str(store.KB_DIR), "diff", "--cached", "--quiet"]).returncode == 0:
            print("no changes to commit")
            return
        subprocess.run(["git", "-C", str(store.KB_DIR), "commit", "-m", "Update saved posts knowledge base"], check=True)
        subprocess.run(["git", "-C", str(store.KB_DIR), "push"], check=True)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    imp = sub.add_parser("import", help="import official data exports (folder, file or .zip)")
    imp.add_argument("--linkedin", metavar="PATH")
    imp.add_argument("--instagram", metavar="PATH")
    imp.set_defaults(fn=cmd_import)

    for name, fn in (("scan", cmd_scan), ("run", cmd_run)):
        s = sub.add_parser(name)
        s.add_argument("--linkedin", action="store_true", help="scan LinkedIn saved posts")
        s.add_argument("--instagram", action="store_true", help="scan Instagram saved posts")
        s.add_argument("--instagram-user", help="your Instagram handle")
        s.add_argument("--max", type=int, default=2000, help="stop after this many posts per platform")
        s.add_argument("--headless", action="store_true", help="hide the browser (only after first login)")
        if name == "run":
            s.add_argument("--force", action="store_true", help="re-classify everything")
            s.add_argument("--push", action="store_true", help="git commit + push the results")
        s.set_defaults(fn=fn)

    c = sub.add_parser("classify")
    c.add_argument("--force", action="store_true", help="re-classify posts that already have a concept")
    c.set_defaults(fn=cmd_classify)

    sub.add_parser("render").set_defaults(fn=cmd_render)

    a = p.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
