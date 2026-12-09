# saved-posts-agent

Collects my saved posts from **LinkedIn** and **Instagram**, uses Claude to sort the
technical ones by concept and sub-topic, and writes them into a Markdown
knowledge base, one file per platform: `LINKEDIN_POSTS.md` and `INSTAGRAM_POSTS.md`. All original links are kept.

The code is public; the collected posts are not. They go into a separate
**private** repo (`KB_DIR`), because they include other people's post text and a
fairly personal picture of what you are reading and job-hunting for.

```
 LinkedIn export ─┐                    ┌─ classify (Claude) ─┐   ┌─► LINKEDIN_POSTS.md
 Instagram export ┼─► data/posts.json ─┤                     ├───┤                       ─► git push
 live browser scan┘   (dedup by URL)   └─ hand edits kept  ──┘   └─► INSTAGRAM_POSTS.md
                     └──────────────── all inside $KB_DIR (private repo) ────────────────┘
```

## Setup

```bash
cd saved-posts-agent
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
playwright install chromium
export ANTHROPIC_API_KEY=sk-ant-...   # without it, a basic keyword classifier is used

# Clone your private knowledge-base repo and point the agent at it
git clone git@github.com:<you>/knowledge-base.git ~/knowledge-base
export KB_DIR=~/knowledge-base         # default is ./kb, which is git-ignored here
```

## Use

**1. First run: import the official data exports.** This is the most reliable source.

- LinkedIn: *Settings → Data privacy → Get a copy of your data*
- Instagram: *Accounts Center → Your information and permissions → Download your information* (JSON format, include **Saved**)

```bash
python agent.py import --linkedin ~/Downloads/Basic_LinkedInDataExport.zip \
                       --instagram ~/Downloads/instagram-export.zip
```

**2. Live scan.** This picks up new saves and the captions Claude needs to sort posts.
Instagram exports include only the post link, not the caption, so Instagram posts stay
under *Unsorted* until a live scan adds their caption.

```bash
python agent.py run --linkedin --instagram --instagram-user <your_handle> --push
```

The first time, a browser window opens. Log in yourself, then press Enter in the terminal.
The login session is saved in `~/.saved-posts-agent/profile`, outside the repo, so the
agent never handles your password. On later runs you can add `--headless`.

**Individual steps**

| Command | What it does |
|---|---|
| `python agent.py import --linkedin PATH --instagram PATH` | Pull links from export folders, files or .zip archives |
| `python agent.py scan --linkedin --instagram --instagram-user H` | Logged-in browser scroll of your saved pages |
| `python agent.py classify [--force]` | Sort posts that have no concept yet (`--force` re-sorts all) |
| `python agent.py render` | Regenerate `$KB_DIR/LINKEDIN_POSTS.md` and `INSTAGRAM_POSTS.md` |
| `python agent.py run ... [--push]` | scan → classify → render, plus `git commit` and `git push` in `$KB_DIR` |

## How it works

- **No duplicates, no lost links.** Posts are keyed by a canonical URL, so tracking
  parameters are removed and `/user/p/ID` and `/p/ID` count as the same post. Merging
  only adds posts or fills in missing details. It never deletes anything.
  `render` will not write the file if any link would be dropped.
- **Consistent sections.** Each Claude request includes the existing concept and
  sub-topic tree, so new posts are filed under existing headings instead of
  near-duplicates.
- **Your corrections win.** To move a post, change its `concept` or `subtopic` in
  `$KB_DIR/data/posts.json`. The classifier only sorts posts that have no concept yet.
- **Nothing is filtered out.** Non-technical posts go under *Non-technical*, and posts
  with no caption go under *Unsorted*.
- Model: `claude-haiku-5-5` by default. Set `SAVED_POSTS_MODEL` to use a different one.

## Caveats

- LinkedIn and Instagram change their page layouts often. The live scanner collects any
  post-like link on your saved page rather than relying on exact CSS classes. If a scan
  ever finds 0 posts, update `EXTRACT_JS` in `collectors/live.py`.
- The scanner scrolls slowly, at roughly human speed. Don't run it in a tight loop.
- Live scanning needs your logged-in browser, so it runs on your laptop, not in CI.

## Tests

```bash
python -m pytest -q tests
```
