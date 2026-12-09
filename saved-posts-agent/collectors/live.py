"""Collect saved posts from a real, logged-in browser session.

Uses a dedicated Playwright browser profile stored outside the repo
(~/.saved-posts-agent/profile). The first run opens a visible window; you log
in yourself, and the session is reused on later runs. The agent never sees or
stores your password.

This reads only your own saved items, slowly, the way you would by scrolling.
Both sites change their markup often, so the selectors below are deliberately
loose: any link on the saved page that looks like a post URL is collected.
"""
from __future__ import annotations

import random
import time
from pathlib import Path

from store import Post, canonical_url, detect_source

PROFILE_DIR = Path.home() / ".saved-posts-agent" / "profile"

SAVED_PAGES = {
    "linkedin": "https://www.linkedin.com/my-items/saved-posts/",
    # {username} is filled in from --instagram-user
    "instagram": "https://www.instagram.com/{username}/saved/all-posts/",
}

# Runs in the page: every post-looking link plus the text of the card around it.
EXTRACT_JS = """
() => {
  const out = [];
  for (const a of document.querySelectorAll('a[href]')) {
    const href = a.href;
    if (!/linkedin\\.com\\/(posts|feed\\/update|pulse)\\//.test(href) &&
        !/instagram\\.com\\/([\\w.]+\\/)?(p|reel|tv)\\//.test(href)) continue;
    const card = a.closest('li, article, div[role="listitem"]') || a;
    const img = card.querySelector('img[alt]');
    const actor = card.querySelector(
      '.entity-result__title-text, [data-test-app-aware-link] span[aria-hidden], header a');
    out.push({
      url: href,
      author: actor ? actor.innerText.trim().split('\\n')[0] : '',
      // Instagram grid tiles carry the caption only in the image alt text
      text: [(card.innerText || '').trim(), img ? img.alt : ''].filter(Boolean).join('\\n').slice(0, 1500),
    });
  }
  return out;
}
"""


def scrape(source: str, username: str = "", max_posts: int = 2000, headless: bool = False) -> list[Post]:
    from playwright.sync_api import sync_playwright  # imported lazily: optional dependency

    url = SAVED_PAGES[source].format(username=username)
    if source == "instagram" and not username:
        raise SystemExit("Instagram needs --instagram-user <your handle>")

    PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    found: dict[str, Post] = {}
    with sync_playwright() as pw:
        ctx = pw.chromium.launch_persistent_context(str(PROFILE_DIR), headless=headless)
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto(url, wait_until="domcontentloaded")

        if _needs_login(page):
            print(f"\nLog in to {source} in the browser window, then press Enter here...")
            input()
            page.goto(url, wait_until="domcontentloaded")
            if _needs_login(page):
                ctx.close()
                raise SystemExit(f"Still not logged in to {source}; stopping.")

        stale_rounds = 0
        while len(found) < max_posts and stale_rounds < 4:
            before = len(found)
            for item in page.evaluate(EXTRACT_JS):
                key = canonical_url(item["url"])
                if detect_source(key) != source:
                    continue
                if key not in found or len(item["text"]) > len(found[key].text):
                    found[key] = Post(url=key, source=source, author=item["author"], text=item["text"])
            _load_more(page)
            stale_rounds = stale_rounds + 1 if len(found) == before else 0
            print(f"  {source}: {len(found)} posts so far", end="\r")
        print()
        ctx.close()
    return list(found.values())[:max_posts]


def _needs_login(page) -> bool:
    return any(s in page.url for s in ("/login", "/checkpoint", "/authwall", "/accounts/login", "/uas/"))


def _load_more(page) -> None:
    """Scroll like a person, and click LinkedIn's 'Show more results' if shown."""
    page.mouse.wheel(0, random.randint(2500, 4000))
    time.sleep(random.uniform(1.5, 3.5))
    button = page.locator("button:has-text('Show more results')")
    if button.count() and button.first.is_visible():
        button.first.click()
        time.sleep(random.uniform(1.5, 3.0))
