"""Search the internet for study topics and fetch readable content from web pages, PDFs, and YouTube."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import List, Optional
from urllib.parse import parse_qs, urlparse

import requests
import trafilatura
from bs4 import BeautifulSoup

from study_guardian.ingestion.file_loader import IngestionError, LoadedMaterial, _extract_pdf_bytes

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)


@dataclass
class WebSearchResult:
    title: str
    url: str
    snippet: str
    source: str  # wikipedia | web


def search_web_materials(query: str, max_results: int = 6) -> List[WebSearchResult]:
    """Search Wikipedia and DuckDuckGo for study resources matching `query`."""
    cleaned = query.strip()
    if not cleaned:
        return []

    results: List[WebSearchResult] = []
    seen_urls: set[str] = set()

    # 1. Wikipedia Opensearch / Query API (fast, reliable, educational)
    try:
        resp = requests.get(
            "https://en.wikipedia.org/w/api.php",
            params={
                "action": "query",
                "list": "search",
                "srsearch": cleaned,
                "srlimit": min(3, max_results),
                "format": "json",
            },
            headers={"User-Agent": "StudyGuardian/0.1 (Educational local app)"},
            timeout=8,
        )
        if resp.status_code == 200:
            for item in resp.json().get("query", {}).get("search", []):
                title = item.get("title", "").strip()
                if not title:
                    continue
                wiki_url = f"https://en.wikipedia.org/wiki/{title.replace(' ', '_')}"
                snippet = BeautifulSoup(item.get("snippet", ""), "html.parser").get_text()
                if wiki_url not in seen_urls:
                    seen_urls.add(wiki_url)
                    results.append(
                        WebSearchResult(
                            title=f"{title} — Wikipedia",
                            url=wiki_url,
                            snippet=snippet.strip(),
                            source="wikipedia",
                        )
                    )
    except requests.RequestException:
        pass

    # 2. DuckDuckGo Web Search via ddgs
    remaining = max(0, max_results - len(results))
    if remaining > 0:
        try:
            from ddgs import DDGS

            with DDGS() as ddgs:
                for hit in ddgs.text(cleaned, max_results=remaining + 2):
                    url = (hit.get("href") or hit.get("url") or "").strip()
                    title = (hit.get("title") or url).strip()
                    snippet = (hit.get("body") or hit.get("snippet") or "").strip()
                    if url and url not in seen_urls:
                        seen_urls.add(url)
                        results.append(
                            WebSearchResult(
                                title=title,
                                url=url,
                                snippet=snippet,
                                source="web",
                            )
                        )
                    if len(results) >= max_results:
                        break
        except Exception:
            pass

    return results[:max_results]


def extract_youtube_video_id(url: str) -> Optional[str]:
    parsed = urlparse(url)
    host = parsed.netloc.lower()
    if "youtu.be" in host:
        vid = parsed.path.strip("/").split("/")[0]
        return vid or None
    if "youtube.com" in host:
        if parsed.path == "/watch":
            return parse_qs(parsed.query).get("v", [None])[0]
        match = re.match(r"^/(?:embed|shorts|live)/([A-Za-z0-9_-]+)", parsed.path)
        if match:
            return match.group(1)
    return None


def fetch_url_content(url: str, timeout: int = 20) -> LoadedMaterial:
    """Fetch a web article, online PDF, or YouTube lecture transcript."""
    target = url.strip()
    if not target.startswith(("http://", "https://")):
        target = "https://" + target

    yt_id = extract_youtube_video_id(target)
    if yt_id:
        return _fetch_youtube_transcript(target, yt_id)

    try:
        resp = requests.get(
            target,
            headers={"User-Agent": USER_AGENT},
            timeout=timeout,
            allow_redirects=True,
        )
        resp.raise_for_status()
    except requests.RequestException as exc:
        raise IngestionError(f"Failed to fetch URL '{target}': {exc}") from exc

    content_type = resp.headers.get("Content-Type", "").lower()
    if "application/pdf" in content_type or target.lower().split("?")[0].endswith(".pdf"):
        text = _extract_pdf_bytes(resp.content)
        if not text:
            raise IngestionError("Downloaded PDF contained no extractable text.")
        title = urlparse(target).path.rsplit("/", 1)[-1] or "Web PDF"
        return LoadedMaterial(title=title, content=text, source_type="web", source_ref=target)

    html = resp.text
    soup = BeautifulSoup(html, "html.parser")
    page_title = (soup.title.string.strip() if soup.title and soup.title.string else "") or target

    extracted = trafilatura.extract(html, include_comments=False, include_tables=True)
    if not extracted or len(extracted.strip()) < 100:
        for tag in soup(["script", "style", "nav", "footer", "header", "noscript", "aside"]):
            tag.decompose()
        lines = [line.strip() for line in soup.get_text("\n").splitlines() if line.strip()]
        extracted = "\n".join(lines)

    cleaned_text = (extracted or "").strip()
    if not cleaned_text:
        raise IngestionError(f"Could not extract readable study text from '{target}'.")

    return LoadedMaterial(
        title=page_title,
        content=cleaned_text,
        source_type="web",
        source_ref=target,
    )


def _fetch_youtube_transcript(url: str, video_id: str) -> LoadedMaterial:
    try:
        from youtube_transcript_api import YouTubeTranscriptApi
    except ImportError as exc:
        raise IngestionError("youtube-transcript-api is not installed.") from exc

    try:
        api = YouTubeTranscriptApi()
        if hasattr(api, "fetch"):
            fetched = api.fetch(video_id)
            segments = [s.text for s in fetched]
        else:
            raw = YouTubeTranscriptApi.get_transcript(video_id)
            segments = [s["text"] for s in raw]
    except Exception as exc:
        raise IngestionError(f"Could not fetch YouTube transcript for {video_id}: {exc}") from exc

    text = " ".join(seg.strip() for seg in segments if seg.strip())
    if not text:
        raise IngestionError("YouTube transcript was empty.")

    # Try fetching page title gracefully
    title = f"YouTube Video ({video_id})"
    try:
        resp = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=8)
        if resp.status_code == 200:
            soup = BeautifulSoup(resp.text, "html.parser")
            if soup.title and soup.title.string:
                title = soup.title.string.replace(" - YouTube", "").strip()
    except requests.RequestException:
        pass

    return LoadedMaterial(
        title=title,
        content=text,
        source_type="youtube",
        source_ref=url,
    )
