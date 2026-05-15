#!/usr/bin/env python3
"""
research_cli.py — ClaudeForge Research Toolkit

Three modes:
  search-only    Fetches and saves sources, no LLM
  local-summary  Python does heuristic summarization, no LLM
  hybrid         Python scrapes+condenses, Claude does synthesis

Examples:
  python tools/research_cli.py --query "EU AI Act 2025" --mode hybrid --max-results 8
  python tools/research_cli.py --query "SQLite WAL mode" --mode local-summary
  python tools/research_cli.py --query "React 19 features" --mode search-only --output-dir tmp/react19
"""

import argparse
import json
import os
import re
import sys
import time
import hashlib
from datetime import datetime
from pathlib import Path
from typing import Optional
from urllib.parse import urlencode, urlparse

try:
    import requests
    from bs4 import BeautifulSoup
except ImportError:
    print("Missing dependencies. Run: pip install requests beautifulsoup4 lxml")
    sys.exit(1)


# ── Configuration ────────────────────────────────────────────────────────────

# Minimal User-Agent: detailed Chrome UAs and Accept-Language headers cause
# DuckDuckGo Lite to return HTTP 202 redirects. Keep this bare-bones.
DEFAULT_HEADERS = {
    "User-Agent": "Mozilla/5.0",
}

CACHE_DIR = Path.home() / ".claude" / "research_cache"
CACHE_TTL_HOURS = 24

NOISE_TAGS = ["nav", "header", "footer", "aside", "script", "style",
              "noscript", "iframe", "form", "button", "cookie"]

SENTENCE_SPLIT = re.compile(r'(?<=[.!?])\s+')


# ── Cache ────────────────────────────────────────────────────────────────────

def cache_key(url: str) -> str:
    return hashlib.md5(url.encode()).hexdigest()


def cache_get(url: str) -> Optional[str]:
    if not CACHE_DIR.exists():
        return None
    path = CACHE_DIR / f"{cache_key(url)}.json"
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        age_hours = (time.time() - data["ts"]) / 3600
        if age_hours > CACHE_TTL_HOURS:
            return None
        return data["content"]
    except (json.JSONDecodeError, KeyError):
        return None


def cache_set(url: str, content: str):
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    path = CACHE_DIR / f"{cache_key(url)}.json"
    path.write_text(
        json.dumps({"ts": time.time(), "url": url, "content": content}),
        encoding="utf-8"
    )


# ── Search Providers ─────────────────────────────────────────────────────────

def search_duckduckgo(query: str, max_results: int = 10) -> list[dict]:
    """Search via DuckDuckGo Lite endpoint (no API key required).

    Uses lite.duckduckgo.com instead of html.duckduckgo.com because the lite
    endpoint is more permissive about minimal headers. The HTML endpoint tends
    to return 202 redirects when User-Agent or Accept-Language are detailed.
    """
    url = "https://lite.duckduckgo.com/lite/"
    params = {"q": query}
    try:
        resp = requests.post(url, data=params, headers=DEFAULT_HEADERS, timeout=15)
        resp.raise_for_status()
    except requests.RequestException as e:
        print(f"[search] DuckDuckGo error: {e}", file=sys.stderr)
        return []

    soup = BeautifulSoup(resp.text, "lxml")
    results = []
    rows = soup.select("table tr")
    i = 0
    while i < len(rows) and len(results) < max_results:
        row = rows[i]
        a = row.select_one("a")
        if a and a.get("href", "").startswith("http"):
            title = a.get_text(strip=True)
            href = a["href"]
            # Snippet typically lives in the next row
            snippet = ""
            if i + 1 < len(rows):
                next_td = rows[i + 1].select_one("td")
                if next_td:
                    snippet = next_td.get_text(strip=True)
            results.append({"title": title, "url": href, "snippet": snippet})
        i += 1
    return results


def search_brave(query: str, max_results: int = 10, api_key: str = "") -> list[dict]:
    """Brave Search API (requires BRAVE_API_KEY env var)."""
    key = api_key or os.environ.get("BRAVE_API_KEY", "")
    if not key:
        return []
    url = "https://api.search.brave.com/res/v1/web/search"
    headers = {**DEFAULT_HEADERS, "Accept": "application/json", "X-Subscription-Token": key}
    try:
        resp = requests.get(url, params={"q": query, "count": max_results},
                            headers=headers, timeout=15)
        resp.raise_for_status()
        data = resp.json()
        return [
            {"title": r["title"], "url": r["url"], "snippet": r.get("description", "")}
            for r in data.get("web", {}).get("results", [])
        ]
    except requests.RequestException as e:
        print(f"[brave] Error: {e}", file=sys.stderr)
        return []


def get_search_results(query: str, max_results: int, provider: str) -> list[dict]:
    if provider == "brave":
        results = search_brave(query, max_results)
        if not results:
            print("[search] Brave failed, falling back to DuckDuckGo", file=sys.stderr)
            results = search_duckduckgo(query, max_results)
    else:
        results = search_duckduckgo(query, max_results)
    print(f"[search] Found {len(results)} results", file=sys.stderr)
    return results


# ── Fetching & Extraction ────────────────────────────────────────────────────

def fetch_page(url: str, use_cache: bool = True) -> Optional[str]:
    cached = cache_get(url) if use_cache else None
    if cached:
        return cached
    try:
        resp = requests.get(url, headers=DEFAULT_HEADERS, timeout=15,
                            allow_redirects=True)
        resp.raise_for_status()
        content = resp.text
        if use_cache:
            cache_set(url, content)
        return content
    except requests.RequestException as e:
        print(f"[fetch] {url[:60]}... - {e}", file=sys.stderr)
        return None


def extract_text(html: str, url: str = "") -> str:
    soup = BeautifulSoup(html, "lxml")
    for tag in soup(NOISE_TAGS):
        tag.decompose()
    main = soup.find("article") or soup.find("main") or soup.find("body")
    if not main:
        return ""
    text = main.get_text(separator="\n", strip=True)
    lines = [line.strip() for line in text.splitlines() if len(line.strip()) > 40]
    return "\n".join(lines)


def score_relevance(text: str, query: str) -> float:
    """Simple relevance score based on keyword hits."""
    words = set(query.lower().split())
    text_lower = text.lower()
    hits = sum(1 for w in words if w in text_lower)
    return hits / max(len(words), 1)


# ── Local Summary (no LLM) ──────────────────────────────────────────────────

def local_summarize(text: str, query: str, max_sentences: int = 8) -> str:
    """
    Heuristic extractive summary:
    1. Split into sentences
    2. Score by keyword hits + position
    3. Return top-N in original order
    """
    sentences = SENTENCE_SPLIT.split(text)
    if not sentences:
        return text[:1000]

    words = set(query.lower().split())
    scored = []
    for i, sent in enumerate(sentences):
        if len(sent) < 30:
            continue
        sent_lower = sent.lower()
        kw_score = sum(1 for w in words if w in sent_lower)
        position_bonus = 1.5 if i < 5 else 1.0
        scored.append((kw_score * position_bonus, i, sent))

    scored.sort(key=lambda x: (-x[0], x[1]))
    top = sorted(scored[:max_sentences], key=lambda x: x[1])
    return " ".join(s[2] for s in top)


def build_local_report(sources: list[dict], query: str) -> str:
    """Build a complete text report without LLM."""
    lines = [f"# Research: {query}", f"*{datetime.now().strftime('%Y-%m-%d %H:%M')}*", ""]
    lines.append("## Sources\n")
    for i, s in enumerate(sources, 1):
        lines.append(f"{i}. [{s['title']}]({s['url']})")
    lines.append("\n## Extractive Summary Per Source\n")
    for s in sources:
        if s.get("extracted_text"):
            summary = local_summarize(s["extracted_text"], query)
            lines.append(f"### {s['title']}")
            lines.append(f"*{s['url']}*\n")
            lines.append(summary)
            lines.append("")
    return "\n".join(lines)


# ── Hybrid: Condensed Prompt for LLM ─────────────────────────────────────────

# Language-specific instructions used in build_condensed_prompt.
# Add new languages here as needed; default fallback is English.
_PROMPT_TEMPLATES: dict[str, dict] = {
    "en": {
        "intro": "You are a research assistant. Below is material from {n} sources about: **{query}**",
        "task": "Synthesize into a well-structured research brief with:",
        "bullets": [
            "Summary (3-5 sentences)",
            "Key insights (bullet list)",
            "Contradictions or uncertainties if any",
            "Recommended next steps for deeper research",
        ],
        "source_label": "Source",
        "begin_marker": "--- SOURCE MATERIAL ---",
        "end_marker": "--- END OF SOURCE MATERIAL ---",
        "closing": "Write the research brief now:",
    },
    "sv": {
        "intro": "Du är en research-assistent. Nedan finns material från {n} källor om: **{query}**",
        "task": "Syntetisera till en välstrukturerad research brief med:",
        "bullets": [
            "Sammanfattning (3–5 meningar)",
            "Viktigaste insikter (punktlista)",
            "Motstridigheter eller osäkerheter om sådana finns",
            "Rekommenderade nästa steg för djupare research",
        ],
        "source_label": "Källa",
        "begin_marker": "--- KÄLLMATERIAL ---",
        "end_marker": "--- SLUT PÅ KÄLLMATERIAL ---",
        "closing": "Skriv research-briefen nu:",
    },
}


def build_condensed_prompt(sources: list[dict], query: str,
                           max_chars_per_source: int = 2000,
                           language: str = "en") -> str:
    """
    Build a compressed underlay for Claude to synthesize.
    Each source condensed to max_chars_per_source characters.
    The prompt is rendered in the requested language (falls back to English).
    """
    tmpl = _PROMPT_TEMPLATES.get(language, _PROMPT_TEMPLATES["en"])
    parts = [
        tmpl["intro"].format(n=len(sources), query=query) + "\n\n",
        tmpl["task"] + "\n",
    ]
    parts.extend(f"- {b}\n" for b in tmpl["bullets"])
    parts.append("\n" + tmpl["begin_marker"] + "\n")
    for i, s in enumerate(sources, 1):
        text = s.get("extracted_text", s.get("snippet", ""))[:max_chars_per_source]
        parts.append(f"\n[{tmpl['source_label']} {i}] {s['title']}\nURL: {s['url']}\n{text}\n")
    parts.append("\n" + tmpl["end_marker"] + "\n\n" + tmpl["closing"])
    return "".join(parts)


# ── Output ───────────────────────────────────────────────────────────────────

def save_results(output_dir: Path, query: str, sources: list[dict],
                 mode: str, condensed_prompt: str = "") -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    slug = re.sub(r'[^\w\s-]', '', query.lower())[:40].strip().replace(' ', '-')
    ts = datetime.now().strftime("%Y%m%d_%H%M")
    base = output_dir / f"{ts}_{slug}"

    # Always save metadata
    meta_path = Path(f"{base}_meta.json")
    meta_path.write_text(json.dumps({
        "query": query, "mode": mode, "timestamp": ts,
        "sources": [{"title": s["title"], "url": s["url"], "snippet": s["snippet"]}
                    for s in sources]
    }, ensure_ascii=False, indent=2), encoding="utf-8")

    # Local report (search-only + local-summary)
    if mode in ("search-only", "local-summary"):
        report = build_local_report(sources, query)
        report_path = Path(f"{base}_report.md")
        report_path.write_text(report, encoding="utf-8")
        print(f"\nReport: {report_path}", flush=True)

    # Hybrid: save condensed prompt for Claude
    if mode == "hybrid" and condensed_prompt:
        prompt_path = Path(f"{base}_for_claude.md")
        prompt_path.write_text(condensed_prompt, encoding="utf-8")
        print(f"\nUnderlay for Claude: {prompt_path}", flush=True)
        print(f"\n{'='*60}", flush=True)
        print(f"NEXT STEP: Ask Claude to analyze the underlay:", flush=True)
        print(f'  "Analyze {prompt_path} and write a research brief about: {query}"', flush=True)
        print(f"{'='*60}", flush=True)

    print(f"Metadata: {meta_path}", flush=True)
    return base


# ── Main Flow ────────────────────────────────────────────────────────────────

def run(args):
    print(f"\nResearch: '{args.query}' | Mode: {args.mode} | Sources: {args.max_results}\n", flush=True)

    # 1. Search
    sources = get_search_results(args.query, args.max_results, args.search_provider)
    if not sources:
        print("No search results. Check network access.", file=sys.stderr)
        sys.exit(1)

    # 2. Fetch pages (skip for search-only)
    if args.mode != "search-only":
        for i, source in enumerate(sources):
            print(f"[{i+1}/{len(sources)}] Fetching: {source['url'][:70]}...", file=sys.stderr)
            html = fetch_page(source["url"], use_cache=not args.no_cache)
            if html:
                text = extract_text(html, source["url"])
                source["extracted_text"] = text
                source["relevance"] = score_relevance(text, args.query)
            else:
                source["extracted_text"] = source.get("snippet", "")
                source["relevance"] = 0.0
            time.sleep(args.delay)

        # Sort by relevance
        sources.sort(key=lambda x: -x.get("relevance", 0))
        if args.top_n:
            sources = sources[:args.top_n]
            print(f"[filter] Keeping top {args.top_n} most relevant sources", file=sys.stderr)

    # 3. Build output
    condensed = ""
    if args.mode == "hybrid":
        condensed = build_condensed_prompt(
            sources, args.query, args.max_chars_per_source, language=args.language
        )
        if args.print_prompt:
            print("\n" + condensed, flush=True)
            return

    output_dir = Path(args.output_dir)
    save_results(output_dir, args.query, sources, args.mode, condensed)

    # Statistics
    total_chars = sum(len(s.get("extracted_text", "")) for s in sources)
    condensed_chars = len(condensed)
    print(f"\nStatistics:", flush=True)
    print(f"   Raw text fetched:   {total_chars:,} chars", flush=True)
    if condensed_chars:
        ratio = total_chars / max(condensed_chars, 1)
        print(f"   Claude underlay:    {condensed_chars:,} chars ({ratio:.1f}x compression)", flush=True)
    print(f"   Source count:       {len(sources)}", flush=True)


# ── CLI Definition ────────────────────────────────────────────────────────────

def main():
    p = argparse.ArgumentParser(
        description="Research CLI — fetches and condenses information for Claude",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Modes:
  search-only    Fetch source list + snippets only, no LLM underlay
  local-summary  Python extracts key sentences without LLM
  hybrid         Python condenses, Claude synthesizes (recommended)

Examples:
  python tools/research_cli.py --query "EU AI Act 2025" --mode hybrid
  python tools/research_cli.py --query "Python asyncio patterns" --mode local-summary --max-results 5
  python tools/research_cli.py --query "React 19" --mode search-only --output-dir tmp/react
  python tools/research_cli.py --query "LLM context window" --mode hybrid --max-results 12 --top-n 6
        """,
    )
    p.add_argument("--query", "-q", required=True, help="Search query / topic")
    p.add_argument("--mode", "-m", choices=["search-only", "local-summary", "hybrid"],
                   default="hybrid", help="Run mode (default: hybrid)")
    p.add_argument("--max-results", "-n", type=int, default=8,
                   help="Max search results to fetch (default: 8)")
    p.add_argument("--top-n", type=int, default=0,
                   help="Keep only top-N most relevant after fetching (0 = all)")
    p.add_argument("--output-dir", "-o", default="tmp/research",
                   help="Output directory (default: tmp/research)")
    p.add_argument("--search-provider", choices=["duckduckgo", "brave"], default="duckduckgo",
                   help="Search provider (default: duckduckgo, brave requires BRAVE_API_KEY)")
    p.add_argument("--max-chars-per-source", type=int, default=2000,
                   help="Max chars per source in hybrid underlay (default: 2000)")
    p.add_argument("--delay", type=float, default=0.5,
                   help="Seconds between fetches (default: 0.5)")
    p.add_argument("--no-cache", action="store_true",
                   help="Ignore cache, always fetch fresh")
    p.add_argument("--print-prompt", action="store_true",
                   help="Print hybrid underlay to stdout (for piping to Claude)")
    p.add_argument("--language", default="en",
                   help="Language for the synthesis prompt (default: en). "
                        "Supported: en, sv. Falls back to en for unknown codes.")

    args = p.parse_args()
    run(args)


if __name__ == "__main__":
    main()
