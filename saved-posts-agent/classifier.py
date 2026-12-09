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

# Ordered: the first matching rule wins. Concept/sub-topic names match the
# sections used for hand-sorted posts so everything lands in one tree.
_AG, _GA, _ML, _CP = "AI Agents", "Generative AI & LLMs", "Machine Learning & MLOps", "AI Engineering Career Path"
_AWS, _DO, _PR, _JS, _NT = "AWS & Cloud", "DevOps & Kubernetes", "Programming & Data Engineering", "Career & Job Search", NON_TECH
KEYWORDS = [
    # --- technical --------------------------------------------------------
    (_AWS, "AWS for GenAI & agents (Bedrock, AgentCore)", r"\bbedrock\b|agentcore|sagemaker|amazon q\b"),
    (_AG, "MCP (Model Context Protocol)", r"\bmcp servers?\b|model context protocol|\bmcp\b.{0,60}\b(server|protocol|tools? (call|use))"),
    (_GA, "Claude, Claude Code & Cowork", r"\bclaude\b|anthropic|cowork"),
    (_AG, "Frameworks & open-source agents", r"langgraph|langchain|crewai|autogen|\bn8n\b|agent framework|openclaw"),
    (_AG, "Courses & guides", r"\bai agents?\b|agentic|\bagents?\b.{0,40}\b(build|course|learn|guide)"),
    (_GA, "RAG & vector search", r"\brag\b|retrieval[- ]augmented|vector (db|database|search|store)|embeddings?"),
    (_GA, "Building LLMs from scratch", r"(build|train)\w* (an? |your own )?llms? from scratch|fine-?tun|\blora\b"),
    (_GA, "How LLMs work", r"how (llms?|chatgpt|transformers?) work|transformer architecture|tokeniz|attention is all"),
    (_GA, "Prompt engineering", r"prompt engineering|(chatgpt|claude|gemini|\bai\b|\bllms?\b|\bgpt\b).{0,80}\bprompts?\b|\bprompts?\b.{0,80}(chatgpt|claude|gemini|\bai\b|\bgpt\b)|^\W*act as an?\b"),
    (_AWS, "AWS services & architecture", r"\baws\b|amazon web services|\bs3\b|\bec2\b|\blambda\b|cloudformation|\bcdk\b|\biam\b|\bvpc\b|solutions architect"),
    (_DO, "Kubernetes & certifications", r"kubernetes|\bk8s\b|kubectl|\bhelm\b|\bcka\b"),
    (_DO, "IaC & GitOps", r"terraform|ansible|gitops|argo ?cd|infrastructure as code"),
    (_DO, "DevOps learning resources", r"devops|docker|ci/?cd|jenkins|github actions|linux command|\bsre\b|cloud engineer"),
    ("System Design", "System design & architecture", r"system design|load balanc|microservices?|distributed system|scalab|cach(e|ing) strateg"),
    (_ML, "ML engineering & MLOps", r"mlops|machine learning|\bml\b|deep learning|neural net|pytorch|tensorflow|scikit|computer vision|\bnlp\b"),
    (_PR, "Data engineering & platforms (Databricks, Snowflake)", r"\bsql\b|databricks|snowflake|pyspark|apache spark|kafka|airflow|data engineer(ing)?\b|\betl\b|power ?bi|tableau|data analy(st|tics)"),
    (_PR, "DSA", r"leetcode|\bdsa\b|data structures|dynamic programming|sorting algorithms?|graph algorithms?"),
    (_PR, "Python, Git & CS fundamentals", r"python|javascript|\bgit\b|github|coding|programming|developer|software engineer|programmer|techie|full[- ]stack|\bapi\b|vs ?code|\bhtml\b|\bcss\b"),
    (_GA, "AI tools & product news", r"aitools|artificial intelligence|#ai\b|chatgpt|\bgpt\b|gemini|openai|copilot|perplexity|\bllms?\b|generative ai|\bgenai\b|\bai tools?\b|cursor|lovable|replit|midjourney|notebooklm|vibe cod"),
    (_CP, "Roadmaps & advice", r"\bai engineer|\b(ai|ml|data|cloud|tech|coding)\b.{0,40}roadmap|roadmap.{0,40}\b(ai|ml|data|cloud)\b|learn ai\b|\bai\b.{0,30}\b(courses?|career|skills?)\b|\b(ai|tech|data|cloud|coding|it)\b.{0,30}(free courses?|certifications?)"),
    (_JS, "Resume & ATS", r"resume|\bcv\b|\bats\b|cover letter"),
    (_JS, "Interview prep", r"interview"),
    (_JS, "Job boards, hiring lists & outreach", r"job search|remote jobs?|hiring|job market|recruiter|referral|job seekers?|layoff"),
    (_JS, "LinkedIn profile & personal brand", r"linkedin|personal brand"),
    (_JS, "Career growth & soft skills", r"\bcareer\b|salary|promotion at work|public speaking|communication skills|leadership|corporate|manager"),
    # --- non-technical ----------------------------------------------------
    (_NT, "Kids & parenting", r"\bkids?\b|kiddo|toddler|child(ren)?|parent|preschool|kindergarten|montessori|worksheets?|\bmom\b|\bmum\b|baby|homeschool|sensory|fine motor|phonics"),
    (_NT, "Recipes & food", r"recipe|cook|curry|chutney|\bdal\b|paneer|chicken|masala|biryani|sandwich|snack|breakfast|dinner|lunch|bake|cake|dough|\btsp\b|tbsp|cups? of|ingredients|instafood|food"),
    (_NT, "Fitness & health", r"workout|exercise|yoga|\bfat\b|weight loss|belly|posture|stretch|fitness|\bgym\b|pilates|walking|protein|diet|dietitian|nutrition|hair ?(care|growth|fall)|skin ?care|sleep"),
    (_NT, "Personal finance & investing", r"invest|stock|mutual fund|\bsip\b|\bppf\b|401k|\broth\b|\bira\b|credit card|savings?|budget|financ|money|tax|wealth|real estate"),
    (_NT, "Books & self-improvement", r"\bbooks?\b|bookstagram|reading|\bread\b|habits?|discipline|productivity|mindset|self[- ]improvement|motivation|millionaire|success|journal"),
    (_NT, "Spiritual & festivals", r"\bom\b|mantra|ganesha|lakshmi|shiva|krishna|hanuman|diya|puja|pooja|temple|diwali|navratri|sankranti|ugadi|astrolog|vastu|manifest|affirmation|ritual|spiritual|god\b"),
    (_NT, "Travel & places", r"travel|trip|visit|vacation|itinerary|botanic|museum|beach|national park|things to do|weekend in|\bnyc\b|virginia|\bdc\b"),
    (_NT, "Home, style & lifestyle", r"decor|home organi|outfit|saree|dress|fashion|style|makeup|cleaning|hack|amazon finds|shopping|garden|plants?"),
    (_NT, "Content creation & social media", r"instagram|reels?|faceless|content creat|youtube channel|followers|canva|video edit|monetiz"),
]


def _keywords(p: Post) -> dict:
    text = re.sub(r"^(photo|video)( shared)? by .*? on \w+ \d{1,2}, \d{4}\.?", "", p.text, flags=re.I)
    text = (p.author + " " + text).lower()
    for concept, subtopic, pattern in KEYWORDS:
        if re.search(pattern, text):
            return {"title": _title(p.text), "concept": concept, "subtopic": subtopic, "technical": concept != NON_TECH}
    return None  # no rule matched: leave the post unsorted rather than guess


def _title(text: str) -> str:
    first = re.split(r"[\n.!?]", text.strip(), maxsplit=1)[0]
    words = first.split()
    return " ".join(words[:10]) + ("…" if len(words) > 10 else "")
