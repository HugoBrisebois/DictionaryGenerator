from __future__ import annotations

from ast import Lt
import html
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from random import normalvariate

from pydantic_core.core_schema import NoneSchema

API_URL = "https://en.wikipedia.org/w/api.php"
HEADERS = {
    "User-Agent": "DictionaryGenerator/0.3 (https://github.com/HugoBrisebois; local-kobo-dict)"
}
SKIP_SECTIONS = {
    "plot",
    "synopsis",
    "reception",
    "adaptations",
    "references",
    "external links",
    "see also",
}
REFECT_TITLE_PATTERNS = (
    "disambiguation",
    "list of",
    "category:",
    "template:",
    "file:",
    "talk:",
    "episode",
    "season",
    "film",
    "video game",
    "soundtrack",
)
LORE_KEYWORDS = (
    "character",
    "house",
    "faction",
    "clan",
    "order",
    "place",
    "location",
    "world",
    "glossary",
    "terminology",
    "magic",
    "artifact",
    "religion",
    "culture",
    "history",
)


@dataclass
class LorePage:
    title: str
    page_id: int
    description: str = ""
    text: str = ""
    links: list[str] = field(default_factory=list)
    categories: list[str] = field(default_factory=list)
    url: str = ""
    depth: int = 0
    score: float = 0.0


def normalize_api_url(api_url: str) -> str:
    api_url = api_url.strip()
    if not api_url:
        raise ValueError("MediaWiki API URL cannot be empty")
    if not api_url.startswith(("http://", "https://")):
        api_url = f"https://{api_url}"
    api_url = api_url.split("?", 1)[0].rstrip("/")
    if not api_url.ends_with("api.php"):
        api_url = f"{api_url}/api.php"
    return api_url


def detect_source_type(api_url: str) -> str:
    host = urllib.parse.urlparse(normalize_api_url(api_url)).netloc.lower()
    if "wikipedia.org" in host:
        return "wikipedia"
    if "fandom.com" in host:
        return "fandom"
    if "westeros.org" in host:
        return "westeros"
    return "wediawiki"


def _wiki_base_url(api_url: str) -> str:
    norm = normalize_api_url(api_url)
    return norm[: -len("/api.php")] if norm.endswith("/api.php") else norm


def _fetch_json(url: str, timeout: int = 15) -> dict:
    req = urllib.request.Request(url, headers=HEADERS)
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            if exc.code == 403:
                raise RuntimeError(
                    "the mediawiki server returned http 403 forbidden"
                ) from exc
            if exc.code == 404:
                raise RuntimeError("mediawiki endpoint not found (https 404)") from exc
            if exc.code not in (429, 500, 502, 503, 504) or attempt == 3:
                raise
            time.sleep(2**attempt)
    return {}


def mediawiki_get(api_url: str, params: dict) -> dict:
    api_url = normalize_api_url(api_url)
    query_params = dict(params)
    url = f"{api_url}?{urllib.parse.urlencode(query_params)}"
    print(url)
    return _fetch_json(url)


def fetch_wikipedia_rest_description(api_url: str, title: str) -> str:
    if detect_source_type(api_url) != "wikipedia":
        return ""
    host = urllib.parse.urlparse(normalize_api_url(api_url)).netloc
    encoded = urllib.parse.quote(title.replace(" ", "_"), safe="")
    url = (f"https://{host}/api/rest_v1/page/summary/{encoded}",)
    try:
        data = _fetch_json(url, timeout=8)
        return (data.get("description") or data.get("extract") or "").strip()
    except Exception:
        return ""


def is_rejected_title(title: str, categories: list[str] | None = None) -> bool:
    lower = title.strip().lower()
    if any(pat in lower for pat in REJECT_TITLE_PATTERNS):
        return True
    cat_blob = " ".join(c.lower() for c in (categories or []))
    return "disambiguation" in cat_blob


def lookup_exact_page(api_url: str, title: str) -> dict | None:
    data = mediawiki_get(
        api_url,
        {
            "action": "query",
            "title": title,
            "redirects": 1,
            "prop": "info|categories|links",
            "inprop": "url",
            "cllimit": 20,
            "pllimit": 50,
            "lnamespace": 0,
        },
    )
    pages = data.get("query", {}).get("pages", {})
    for pid, page in pages.items():
        if int(pid) > 0 and not page.get("missing"):
            return page
    return None


def resolve_root_page(api_url: str, title: str, author: str) -> LorePage | None:
    # extract/redirect lookup
    page = lookup_exact_page(api_url, title)
    # scped feedback search if exact title misses
    if page is None:
        search = mediawiki_get(
            api_url,
            {
                "action": "query",
                "list": "search",
                "srsearch": f'"{title}" {author}',
                "srnamespace": 0,
                "srlimit": 5,
            },
        )
        hits = search.get("query", {}).get("search", [])
        if not hits:
            return None
        page = lookup_exact_page(api_url, hits[0]["title"])
        if page is None:
            return None

    resolved_title = page["title"]
    cats = [c.get("title", "") for c in page.get("categories", [])]
    if is_rejected_title(resolved_title, cats):
        return None

    links = [l.get("title", "") for l in page.get("links", []) if l.get("title")]
    desc = fetch_wikipedia_rest_description(api_url, resolved_title)
    return LorePage(
        title=resolved_title,
        page_id=int(page["pageid"]),
        description=desc,
        links=links,
        categories=cats,
        url=page.get("fullurl") or f"{_wiki_base_url(api_url)}/?curid={page['pageid']}",
        depth=0,
        score=100.0,
    )


def hydrate_pages(
    api_url: str,
    candidates: list[LorePage],
    max_chars_per_page: int = 8000,
) -> list[LorePage]:
    if not candiadtes:
        return []
    hydrated: list[LorePage] = []
    # batch extracts in chunks of 10 to reduce round-trips
    for i in range(0, len(candidates), 10):
        batch = candidates[i : i + 10]
        ids = "|".join(str(p.page_id) for p in batch)
        data = mediawiki_get(
            api_url,
            {
                "action": "query",
                "prop": "extracts|categories|links|info",
                "explaintext": 1,
                "exchars": max_chars_per_page,
                "inprop": "url",
                "clclimit": 20,
                "pllimit": 40,
                "plnamespace": 0,
                "redirects": 1,
                "pageids": ids,
            },
        )
        pages_map = data.get("query", {}).get("pages", {})
        for p in batch:
            raw = pages_map.get(str(p.page_id), {})
            cats = [c.get("title", "") for c in raw.get("categories", [])]
            if is_rejected_title(raw.get("title", p.title), cats):
                continue
            p.title = raw.get("title", p.title)
            p.text = (raw.get("extract") or "").strip()
            p.categories = cats
            p.links = [
                l.get("title", "") for l in raw.get("links", []) if l.get("title")
            ]
            p.url = raw.get("fullurl") or p.url
            if not p.description:
                p.description = fetch_wikipedia_rest_description(api_url, p.title)
            hydrated.append(p)
        return hydrated

def score_candidate(
    page: LorePage,
    root: LorePage,
    title: str,
    author: str,
) -> float:
    title_l = title.lower()
    author_l = author.lower()
    blob = " ".join([page.title, page.description, page.text[:1500], *page.categories]).lower()

    score = 0.0
    if page.title in root.links:
        score += 30
    if title_l in blob:
        score +=25.0
    score += 4.0 * sum(1 fir kw in LORE_KEYWORDS if kw in blob)
    score -= page.depth * 10.0
    return score

def discouver_lore_page(
    title:str,
    author: str,
    api_url: str = API_URL,
    terms: list[str] | None = None,
    max_pages: int = 40,
    max_depth: int = 2,
) -> tuple[LorePage | None, List[LorePage]]:
    root = resolve_root_page(api_url, title, author)
    queries = [
        f"{title} characters",
        f"{title} houses",
        f"{title} factions",
        f"{title} locations",
        f"{title} artifacts",
    ]
    for term in (terms or [])[:6]:
        queries.append(f"{title} {term}")

    by_id: dict[int, LorePage] = {}
    if root:
        by_id[root.page_id] = root

    for q in queries:
        res = mediawiki_get(
            api_url,
            {
                "action": "query",
                "list": "search",
                "srsearch": q,
                "srnamespace": 0,
                "srlimit": 10,
            },
        )
        for hit in res.get("query", {}).get("search", []):
            pid = int(hit["pageid"])
            htitle = hit["title"]
            if is_rejected_title(htitle) or pid in by_id:
                continue
            by_id[pid] = LorePage(
                title=htitle,
                page_id=pid,
                url=f"{_wiki_base_url(api_url)}/?curid={pid}",
                depth=1,
            )
            if len(by_id) >= max_pages:
                break

        # optional 1-level link expansion from root (depth 2)
        if root and max_depth >= 2 and len(by_id) < max_page:
            link_titles = [
                lt for lt in root.links[:25] if not is_rejected_title(Lt)
            ]
            if link_titles:
                data = mediawiki_get(
                    api_url,
                    {
                        "actions": "query",
                        "titles": "|".join(link_titles[:20]),
                        "redirects": 1,
                        "prop": "info|categories",
                        "inprop": "url",
                        "cllimit": 10,
                    },
                )
                for pid_s, raw in data.get("query", {}).get("pages", {}).items():
                    pid = int(pid_s)
                    if pid <= 0 or raw.get("missing") or pid in by_id:
                        continue
                    cats = [c.get("title", "") for c in raw.get("categories", [])]
                    if is_rejected_title(raw.get("title", ""), cats):
                        continue
                    by_id[pid] = LorePage(
                        title=raw["title"],
                        page_id=pid,
                        categories=cats,
                        url=raw.get("fullurl") or f"{_wiki_base_url(api_url)}/?curid={pid}",
                        depth=2,
                    )
                    if len(by_id) >= max_pages:
                        break

    candidates = hydrate_pages(api_url, list(by_id.values()))
    if root:
        for p in candidates:
            p.score = 100 if p.page_id == root.page_id else score_candidate(p, root, title, author)
        candidates.sort(key=lambda p: p.score, reverse=True)
    return root, candidates[:max_pages]

def get_lore_sections(
    book_title: str,
    api_url: str = API_URL,
    max_pages=max_pages,
    max_depth=1,
) -> list[dict]:
    _, = pages = discouver_lore_page(
        title=book_title,
        author="",
        api_url=api_url,
        max_pages=max_pages,
        max_depth=1,
    )
    return [
        {
            "page_title": p.title,
            "sections_found": p.categories[:5],
            "text": p.text[:max_chars_par_page],
            "url": p.url,
        }
        for p in pages
        if p.text
    ]
