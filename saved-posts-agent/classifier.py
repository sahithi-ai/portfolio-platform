"""Sort posts into concept > sub-topic with Claude.

Only posts that have text and no concept yet are sent, so re-runs are cheap
and hand edits in posts.json are never overwritten. The current taxonomy is
included in every request so new posts reuse existing section names instead
of inventing near-duplicates ("LLMs" vs "Large Language Models").

Without ANTHROPIC_API_KEY it falls back to a simple keyword classifier, which
is good enough to try the pipeline end to end.
"""
from __future__ import annotations

import json
import os
import re

from store import Post

MODEL = os.environ.get("SAVED_POSTS_MODEL", "claude-haiku-5-5")
BATCH = 25
NON_TECH = "Non-technical"

SYSTEM = """You organise a software/cloud/AI engineer's saved social-media posts
into a personal knowledge base.

For each post return:
- title: a specific, descriptive title of at most 10 words (what the reader will learn)
- technical: true if the post teaches or discusses a technical concept, tool,
  architecture, or engineering career skill (interviews, system design prep count)
- concept: broad section, e.g. "AWS", "Generative AI & LLMs", "AI Agents",
  "Machine Learning", "Kubernetes & Containers", "DevOps & CI/CD",
  "System Design", "Security", "Data Engineering", "Python", "Career & Interviews"
- subtopic: narrower heading inside the concept, e.g. "RAG", "Lambda", "IAM"

Reuse an existing concept/subtopic from the taxonomy whenever one fits; only
create a new one when nothing fits. Non-technical posts get concept
"Non-technical" and a short subtopic such as "Motivation" or "Lifestyle"."""

TOOL = {
    "name": "file_posts",
    "description": "Record the classification for every post in the batch.",
    "input_schema": {
        "type": "object",
        "properties": {
            "posts": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "id": {"type": "integer"},
                        "title": {"type": "string"},
                        "technical": {"type": "boolean"},
                        "concept": {"type": "string"},
                        "subtopic": {"type": "string"},
                    },
                    "required": ["id", "title", "technical", "concept", "subtopic"],
                },
            }
        },
        "required": ["posts"],
    },
}


def classify(posts: dict[str, Post], force: bool = False) -> int:
    todo = [p for p in posts.values() if p.text.strip() and (force or not p.concept)]
    if not todo:
        return 0
    use_llm = bool(os.environ.get("ANTHROPIC_API_KEY"))
    if not use_llm:
        print("ANTHROPIC_API_KEY not set: using the keyword classifier.")
    for i in range(0, len(todo), BATCH):
        batch = todo[i : i + BATCH]
        results = _llm(batch, posts) if use_llm else [_keywords(p) for p in batch]
        for post, r in zip(batch, results):
            if r:
                post.title, post.concept, post.subtopic, post.technical = (
                    r["title"].strip(),
                    r["concept"].strip(),
                    r["subtopic"].strip(),
                    bool(r["technical"]),
                )
        print(f"  classified {min(i + BATCH, len(todo))}/{len(todo)}")
    return len(todo)


def taxonomy(posts: dict[str, Post]) -> dict[str, list[str]]:
    tax: dict[str, set[str]] = {}
    for p in posts.values():
        if p.concept:
            tax.setdefault(p.concept, set()).add(p.subtopic)
    return {k: sorted(v) for k, v in sorted(tax.items())}


def _llm(batch: list[Post], all_posts: dict[str, Post]) -> list[dict | None]:
    import anthropic

    client = anthropic.Anthropic()
    items = [
        {"id": n, "source": p.source, "author": p.author, "text": p.text[:1200]}
        for n, p in enumerate(batch)
    ]
    prompt = (
        f"Existing taxonomy:\n{json.dumps(taxonomy(all_posts), indent=1)}\n\n"
        f"Posts:\n{json.dumps(items, ensure_ascii=False, indent=1)}"
    )
    msg = client.messages.create(
        model=MODEL,
        max_tokens=4096,
        system=SYSTEM,
        tools=[TOOL],
        tool_choice={"type": "tool", "name": "file_posts"},
        messages=[{"role": "user", "content": prompt}],
    )
    by_id = {}
    for block in msg.content:
        if block.type == "tool_use":
            for r in block.input.get("posts", []):
                by_id[r["id"]] = r
    return [by_id.get(n) for n in range(len(batch))]


# --- offline fallback ------------------------------------------------------

KEYWORDS = [
    ("AI Agents", "Agent frameworks", r"\bagents?\b|agentic|langgraph|crewai|\bmcp\b|tool use"),
    ("Generative AI & LLMs", "RAG", r"\brag\b|retrieval|vector (db|database|store)|embedding"),
    ("Generative AI & LLMs", "Prompting & fine-tuning", r"prompt|fine-?tun|lora"),
    ("Generative AI & LLMs", "LLM fundamentals", r"\bllms?\b|gpt|claude|gemini|transformer|bedrock|genai|generative ai"),
    ("Machine Learning", "ML fundamentals", r"machine learning|\bml\b|neural|regression|xgboost|pytorch|sagemaker"),
    ("Kubernetes & Containers", "Kubernetes", r"kubernetes|\bk8s\b|kubectl|\beks\b|helm"),
    ("Kubernetes & Containers", "Docker", r"docker|container"),
    ("AWS", "Serverless", r"lambda|serverless|eventbridge|step functions"),
    ("AWS", "Security & IAM", r"\biam\b|guardduty|security hub|\bscp\b"),
    ("AWS", "General", r"\baws\b|amazon web services|\bs3\b|\bec2\b|cloudformation|\bcdk\b"),
    ("DevOps & CI/CD", "Infrastructure as Code", r"terraform|pulumi|infrastructure as code|\biac\b"),
    ("DevOps & CI/CD", "Pipelines", r"ci/cd|github actions|jenkins|argo ?cd|gitops|devops"),
    ("System Design", "Architecture", r"system design|architecture|microservice|scalab|caching|load balanc"),
    ("Security", "General", r"security|zero trust|oauth|vulnerab"),
    ("Data Engineering", "Pipelines & SQL", r"\bsql\b|spark|kafka|airflow|data (pipeline|engineering)|etl"),
    ("Python", "General", r"python|pandas|fastapi"),
    ("Career & Interviews", "Interview prep", r"interview|resume|leetcode|job search|hiring|career"),
]


def _keywords(p: Post) -> dict:
    text = p.text.lower()
    for concept, subtopic, pattern in KEYWORDS:
        if re.search(pattern, text):
            return {"title": _title(p.text), "concept": concept, "subtopic": subtopic, "technical": True}
    return {"title": _title(p.text), "concept": NON_TECH, "subtopic": "Other", "technical": False}


def _title(text: str) -> str:
    first = re.split(r"[\n.!?]", text.strip(), maxsplit=1)[0]
    words = first.split()
    return " ".join(words[:10]) + ("…" if len(words) > 10 else "")
