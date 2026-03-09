import os
import re
import json
from dataclasses import dataclass
from typing import List, Dict, Tuple

import requests


# -----------------------------
# Models
# -----------------------------

@dataclass
class Candidate:
    name: str
    url: str
    source: str
    snippet: str = ""
    score: int = 0
    why: str = ""


# -----------------------------
# Helpers
# -----------------------------

def clean(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip()


def split_csv(text: str) -> List[str]:
    return [x.strip() for x in (text or "").split(",") if x.strip()]


def safe_getenv(name: str) -> str:
    return os.getenv(name, "").strip()


def normalize_url(url: str) -> str:
    return clean(url).rstrip("/")


# -----------------------------
# URL filtering
# -----------------------------

def detect_source(url: str) -> str:
    u = (url or "").lower()
    if "linkedin.com/in/" in u:
        return "LinkedIn"
    if "github.com/" in u:
        return "GitHub"
    if "stackoverflow.com/users/" in u:
        return "StackOverflow"
    return "Other"


def is_linkedin_profile(url: str) -> bool:
    u = (url or "").lower()
    if "linkedin.com/in/" not in u:
        return False

    blocked = [
        "/jobs/",
        "/company/",
        "/school/",
        "/learning/",
        "/posts/",
        "/feed/",
        "/pulse/",
        "/showcase/",
        "/services/",
        "/groups/",
        "/events/",
    ]
    return not any(x in u for x in blocked)


def is_github_profile(url: str) -> bool:
    u = (url or "").lower()
    if "github.com/" not in u:
        return False

    blocked = [
        "/issues",
        "/pull",
        "/orgs/",
        "/topics/",
        "/search",
        "/marketplace",
        "/repositories",
        "/sponsors/",
        "/features",
        "/enterprise",
        "/pricing",
        "/readme",
    ]
    if any(x in u for x in blocked):
        return False

    path = u.split("github.com/", 1)[1].strip("/")
    if not path:
        return False

    # only single-segment user profiles
    return "/" not in path


def is_stackoverflow_profile(url: str) -> bool:
    u = (url or "").lower()
    return "stackoverflow.com/users/" in u


def is_candidate_url(url: str) -> bool:
    return (
        is_linkedin_profile(url)
        or is_github_profile(url)
        or is_stackoverflow_profile(url)
    )


def extract_name(title: str, url: str) -> str:
    title = clean(title)
    u = (url or "").lower()

    if "linkedin.com/in/" in u:
        title = re.sub(r"\s*\|\s*LinkedIn.*$", "", title, flags=re.I)
        return clean(title)

    if "github.com/" in u:
        title = re.sub(r"\s*·\s*GitHub.*$", "", title, flags=re.I)
        title = re.sub(r"\s*-\s*GitHub.*$", "", title, flags=re.I)
        return clean(title) or normalize_url(url).split("/")[-1]

    if "stackoverflow.com/users/" in u:
        title = re.sub(r"\s*-\s*Stack Overflow.*$", "", title, flags=re.I)
        return clean(title)

    return clean(title) or normalize_url(url)


# -----------------------------
# Query building
# -----------------------------

def build_queries(
    job_titles: str,
    primary_skills: str,
    secondary_skills: str,
    location: str,
    target_companies: str,
    exclude_companies: str,
) -> List[str]:
    titles = split_csv(job_titles)
    primary = split_csv(primary_skills)
    secondary = split_csv(secondary_skills)
    companies = split_csv(target_companies)
    exclude = split_csv(exclude_companies)

    if not titles:
        titles = ["Data Scientist"]

    # keep queries focused; too many terms kills results
    all_skills = (primary + secondary)[:4]

    skills_block = " ".join(f'"{s}"' for s in all_skills)
    location_block = f'"{location}"' if location else ""
    company_block = " ".join(f'"{c}"' for c in companies[:3])
    exclude_block = " ".join(f'-"{c}"' for c in exclude[:5])

    junk_block = (
        "-jobs -job -hiring -careers -career -salary -salaries "
        "-course -courses -degree -program -programs -bootcamp "
        "-apply -opening -openings -recruiter -recruiting "
        "-internship -internships"
    )

    queries: List[str] = []

    for title in titles[:4]:
        title_block = f'"{title}"'

        # LinkedIn
        queries.append(
            clean(
                f'site:linkedin.com/in {title_block} {skills_block} {location_block} '
                f'{company_block} {exclude_block} {junk_block}'
            )
        )

        # GitHub profile
        queries.append(
            clean(
                f'site:github.com {title_block} {skills_block} {location_block} '
                f'{company_block} {exclude_block} {junk_block}'
            )
        )

        # Stack Overflow user profile
        queries.append(
            clean(
                f'site:stackoverflow.com/users {title_block} {skills_block} {location_block} '
                f'{company_block} {exclude_block} {junk_block}'
            )
        )

        # LinkedIn fallback
        queries.append(
            clean(
                f'site:linkedin.com/in {title_block} {skills_block} {junk_block}'
            )
        )

    # de-dupe queries
    seen = set()
    final = []
    for q in queries:
        if q and q not in seen:
            seen.add(q)
            final.append(q)

    return final


# -----------------------------
# SerpAPI retrieval
# -----------------------------

def serpapi_search(query: str, limit: int = 10) -> List[Candidate]:
    api_key = safe_getenv("SERPAPI_API_KEY")
    if not api_key:
        raise RuntimeError("Missing SERPAPI_API_KEY in Streamlit Secrets")

    params = {
        "engine": "google",
        "q": query,
        "num": min(max(limit, 1), 10),
        "api_key": api_key,
        "hl": "en",
        "gl": "us",
    }

    resp = requests.get("https://serpapi.com/search.json", params=params, timeout=30)
    resp.raise_for_status()
    data = resp.json()

    organic = data.get("organic_results", [])
    candidates: List[Candidate] = []
    seen = set()

    for row in organic:
        url = normalize_url(row.get("link", ""))
        title = clean(row.get("title", ""))
        snippet = clean(row.get("snippet", ""))

        if not url or url in seen:
            continue
        if not is_candidate_url(url):
            continue

        blob = f"{url} {title} {snippet}".lower()
        blocked_terms = [
            "jobs",
            "job",
            "hiring",
            "career",
            "careers",
            "salary",
            "course",
            "courses",
            "degree",
            "program",
            "programs",
            "bootcamp",
            "apply",
        ]
        if any(term in blob for term in blocked_terms):
            continue

        seen.add(url)
        candidates.append(
            Candidate(
                name=extract_name(title, url),
                url=url,
                source=detect_source(url),
                snippet=snippet,
            )
        )

    return candidates


# -----------------------------
# Fraud / suspicious profile review
# -----------------------------

def fake_profile_score(name: str, url: str, snippet: str) -> Tuple[int, List[str]]:
    score = 0
    reasons = []

    name = name or ""
    url_l = (url or "").lower()
    snippet_l = (snippet or "").lower()

    if len(name.split()) < 2:
        score += 10
        reasons.append("single-part name")

    if any(ch.isdigit() for ch in name):
        score += 15
        reasons.append("digits in name")

    if name.isupper() and name:
        score += 8
        reasons.append("all-caps name")

    buzzwords = [
        "ai",
        "ml",
        "llm",
        "genai",
        "python",
        "sql",
        "pytorch",
        "tensorflow",
        "nlp",
        "rag",
        "agent",
    ]
    buzz_count = sum(snippet_l.count(word) for word in buzzwords)
    if buzz_count >= 8:
        score += 20
        reasons.append("heavy keyword stuffing")

    if "linkedin.com/in/" in url_l:
        slug = url_l.split("linkedin.com/in/", 1)[1].strip("/")
        if len(slug) < 4:
            score += 10
            reasons.append("very short linkedin slug")
        if slug.count("-") >= 4:
            score += 8
            reasons.append("odd linkedin slug pattern")

    if "github.com/" in url_l:
        path = url_l.split("github.com/", 1)[1].strip("/")
        if path and any(ch.isdigit() for ch in path) and len(path) > 12:
            score += 10
            reasons.append("odd github username")

    generic_phrases = [
        "results-driven",
        "highly motivated",
        "seasoned professional",
        "dynamic professional",
        "passionate about technology",
    ]
    generic_hits = sum(1 for p in generic_phrases if p in snippet_l)
    if generic_hits >= 2:
        score += 12
        reasons.append("generic buzzword language")

    return min(score, 100), reasons


def fraud_label(score: int) -> str:
    if score >= 40:
        return "High"
    if score >= 20:
        return "Medium"
    return "Low"


# -----------------------------
# Ranking
# -----------------------------

def heuristic_rank(
    candidates: List[Candidate],
    job_titles: str,
    primary_skills: str,
    secondary_skills: str,
    location: str,
    target_companies: str,
    job_description: str,
) -> List[Candidate]:
    titles = [t.lower() for t in split_csv(job_titles)]
    primary = [s.lower() for s in split_csv(primary_skills)]
    secondary = [s.lower() for s in split_csv(secondary_skills)]
    companies = [c.lower() for c in split_csv(target_companies)]
    loc = (location or "").lower()
    jd = (job_description or "").lower()

    for c in candidates:
        blob = f"{c.name} {c.snippet} {c.url}".lower()
        score = 40
        reasons = []

        for t in titles:
            if t and t in blob:
                score += 15
                reasons.append(f"title: {t}")

        for s in primary:
            if s and s in blob:
                score += 12
                reasons.append(f"primary skill: {s}")

        for s in secondary:
            if s and s in blob:
                score += 8
                reasons.append(f"secondary skill: {s}")

        if loc and loc in blob:
            score += 10
            reasons.append("location match")

        for comp in companies:
            if comp and comp in blob:
                score += 10
                reasons.append(f"target company: {comp}")

        # light JD signal
        jd_hits = 0
        for token in split_csv(primary_skills)[:3]:
            if token.lower() in jd and token.lower() in blob:
                jd_hits += 1
        if jd_hits:
            score += jd_hits * 5
            reasons.append("JD overlap")

        if c.source == "LinkedIn":
            score += 8
        elif c.source == "GitHub":
            score += 6
        elif c.source == "StackOverflow":
            score += 5

        c.score = min(score, 99)
        c.why = ", ".join(reasons[:4]) if reasons else "Matched via fallback ranking."

    return sorted(candidates, key=lambda x: x.score, reverse=True)


def openai_rank(
    candidates: List[Candidate],
    job_titles: str,
    primary_skills: str,
    secondary_skills: str,
    location: str,
    target_companies: str,
    job_description: str,
    max_results: int,
) -> List[Candidate]:
    api_key = safe_getenv("OPENAI_API_KEY")
    if not api_key:
        return heuristic_rank(
            candidates,
            job_titles,
            primary_skills,
            secondary_skills,
            location,
            target_companies,
            job_description,
        )[:max_results]

    payload = [
        {
            "index": i,
            "name": c.name,
            "url": c.url,
            "source": c.source,
            "snippet": c.snippet,
        }
        for i, c in enumerate(candidates)
    ]

    system = (
        "You rank public candidate profile results for recruiting. "
        "Only rank actual individual profiles. Ignore company pages, jobs, schools, courses, and articles. "
        "Return strict JSON only."
    )

    user = f"""
Job titles: {job_titles or "N/A"}
Primary skills: {primary_skills or "N/A"}
Secondary skills: {secondary_skills or "N/A"}
Location: {location or "N/A"}
Target companies: {target_companies or "N/A"}
Job description / notes: {job_description or "N/A"}

Candidates:
{json.dumps(payload, ensure_ascii=False)}

Return JSON like:
{{
  "ranked": [
    {{"index": 0, "score": 88, "why": "brief reason"}}
  ]
}}

Rules:
- score 0-100
- prefer strong title/skill/location/company fit
- rank only actual people profiles
- include at most {max_results} items
"""

    try:
        resp = requests.post(
            "https://api.openai.com/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": "gpt-4o-mini",
                "temperature": 0,
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
            },
            timeout=60,
        )
        resp.raise_for_status()
        data = resp.json()
        content = data["choices"][0]["message"]["content"]
        ranked_rows = json.loads(content).get("ranked", [])
    except Exception:
        return heuristic_rank(
            candidates,
            job_titles,
            primary_skills,
            secondary_skills,
            location,
            target_companies,
            job_description,
        )[:max_results]

    ranked_candidates: List[Candidate] = []
    seen = set()

    for row in ranked_rows:
        idx = row.get("index")
        if not isinstance(idx, int):
            continue
        if idx < 0 or idx >= len(candidates) or idx in seen:
            continue
        seen.add(idx)

        c = candidates[idx]
        c.score = int(row.get("score", 0))
        c.why = clean(row.get("why", ""))
        ranked_candidates.append(c)

    if not ranked_candidates:
        return heuristic_rank(
            candidates,
            job_titles,
            primary_skills,
            secondary_skills,
            location,
            target_companies,
            job_description,
        )[:max_results]

    return ranked_candidates[:max_results]


# -----------------------------
# Main search entry
# -----------------------------

def run_search(
    job_titles: str,
    primary_skills: str,
    secondary_skills: str,
    location: str,
    target_companies: str,
    exclude_companies: str,
    job_description: str = "",
    max_results: int = 10,
) -> List[Dict]:
    queries = build_queries(
        job_titles=job_titles,
        primary_skills=primary_skills,
        secondary_skills=secondary_skills,
        location=location,
        target_companies=target_companies,
        exclude_companies=exclude_companies,
    )

    raw_results: List[Candidate] = []
    for q in queries:
        raw_results.extend(serpapi_search(q, limit=max_results))

    dedup: Dict[str, Candidate] = {}
    for c in raw_results:
        key = normalize_url(c.url)
        if key not in dedup:
            dedup[key] = c

    candidates = list(dedup.values())

    ranked = openai_rank(
        candidates=candidates,
        job_titles=job_titles,
        primary_skills=primary_skills,
        secondary_skills=secondary_skills,
        location=location,
        target_companies=target_companies,
        job_description=job_description,
        max_results=max_results,
    )

    rows = []
    for i, c in enumerate(ranked, 1):
        fraud_score, fraud_notes = fake_profile_score(c.name, c.url, c.snippet)
        rows.append(
            {
                "Rank": i,
                "Source": c.source,
                "Score": c.score,
                "Name": c.name,
                "URL": c.url,
                "Why Matched": c.why,
                "Fraud Risk": fraud_label(fraud_score),
                "Fraud Notes": ", ".join(fraud_notes),
            }
        )

    return rows