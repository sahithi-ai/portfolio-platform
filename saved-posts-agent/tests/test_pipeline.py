"""End-to-end test on fixture data: import exports, merge a simulated live scan,
classify offline, render, and check that every link survives exactly once."""
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent))

import store  # noqa: E402
from classifier import classify  # noqa: E402
from collectors.exports import import_export  # noqa: E402
from render import render_all  # noqa: E402

FIX = HERE / "fixtures"


def build(tmp_path):
    os.environ.pop("ANTHROPIC_API_KEY", None)
    posts: dict = {}
    store.merge(posts, import_export(FIX / "ig_export", "instagram"))
    store.merge(posts, import_export(FIX / "li_export", "linkedin"))
    live = [store.Post(**p) for p in json.loads((FIX / "live_sample.json").read_text())]
    store.merge(posts, live)
    classify(posts)
    paths = render_all(posts, tmp_path)
    return posts, "\n".join(p.read_text() for p in paths.values())


def test_exports_parsed():
    ig = import_export(FIX / "ig_export", "instagram")
    li = import_export(FIX / "li_export", "linkedin")
    assert len(ig) == 3 and ig[0].author == "aws.builders" and ig[0].saved_at
    assert len(li) == 3 and li[0].author == "Jane Doe" and "RAG" in li[0].text


def test_dedup_across_export_and_live(tmp_path):
    posts, _ = build(tmp_path)
    # 3 IG + 3 LI from exports, live adds 1 new LinkedIn post; the other 3 are duplicates
    assert len(posts) == 7
    lambda_post = posts["https://www.instagram.com/p/CxRaG001"]
    assert "Lambda" in lambda_post.text  # export entry enriched with live caption


def test_every_link_once_and_grouped(tmp_path):
    posts, md = build(tmp_path)
    for url in posts:
        assert md.count(f"({url})") == 1, url
    assert "## AWS & Cloud" in md
    assert "## DevOps & Kubernetes" in md and "### Kubernetes & certifications" in md
    assert "## Generative AI & LLMs" in md and "### RAG & vector search" in md
    assert "## Non-technical" in md
    assert "## Unsorted (needs review)" in md  # travel reel from export has no caption
    assert "utm_source" not in md and "igsh" not in md


def test_hand_edits_survive_reclassify(tmp_path):
    posts, _ = build(tmp_path)
    p = posts["https://www.instagram.com/reel/DkUbe002"]
    p.concept, p.subtopic = "DevOps & Kubernetes", "Networking"
    classify(posts)
    assert p.subtopic == "Networking"


def test_state_roundtrip(tmp_path):
    posts, _ = build(tmp_path)
    path = tmp_path / "posts.json"
    store.save(posts, path)
    again = store.load(path)
    assert again.keys() == posts.keys()
    assert store.merge(again, list(store.load(path).values())) == 0


def test_one_file_per_platform(tmp_path):
    posts, _ = build(tmp_path)
    li = (tmp_path / "LINKEDIN_POSTS.md").read_text()
    ig = (tmp_path / "INSTAGRAM_POSTS.md").read_text()
    assert "instagram.com" not in li and "linkedin.com/" not in ig.split("generated")[1]
    assert li.startswith("# Saved LinkedIn posts") and ig.startswith("# Saved Instagram posts")
