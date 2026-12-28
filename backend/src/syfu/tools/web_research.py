import json
import os
from pathlib import Path
from urllib.parse import urlsplit

from ddgs import DDGS
from langchain_core.tools import tool
from syfu.utils.file_handling import create_tool_log


def web_url(value):
    try:
        parsed = urlsplit(value)
        return parsed.scheme in {"http", "https"} and bool(parsed.hostname)
    except ValueError:
        return False


@tool()
def web_search(queries: list[str], prompt_id: str):
    """Search the web for relevant results with usable source links."""
    results = {}
    with DDGS(timeout=6) as ddgs:
        for query in queries:
            for backend in ("auto", "google,yandex,startpage"):
                try:
                    rows = ddgs.text(query, max_results=25, backend=backend)
                except Exception:
                    continue
                valid = [row for row in rows if web_url(row.get("href", ""))]
                for row in valid[:3]:
                    results[row["href"]] = row
                if valid:
                    break
    rows = list(results.values())
    create_tool_log("web_search", queries, rows, prompt_id)
    return json.dumps(rows) if rows else "Error: No usable web results. Try a different query."


def browser_channel():
    if os.getenv("BROWSER_CHANNEL"):
        return os.environ["BROWSER_CHANNEL"]
    for folder, binary, channel in (
        ("PROGRAMFILES", "Google/Chrome/Application/chrome.exe", "chrome"),
        ("PROGRAMFILES(X86)", "Microsoft/Edge/Application/msedge.exe", "msedge"),
    ):
        if os.getenv(folder) and (Path(os.environ[folder]) / binary).is_file():
            return channel
    return "chromium"


@tool()
async def deep_search(links: list[str], prompt_id: str):
    """Read public web pages and return source URLs with extracted Markdown."""
    from crawl4ai import AsyncWebCrawler, BrowserConfig, CrawlerRunConfig, CacheMode

    pages = []
    failed = []
    try:
        async with AsyncWebCrawler(config=BrowserConfig(
            chrome_channel=browser_channel(), headless=True, verbose=False
        )) as crawler:
            for link in links:
                if not web_url(link):
                    failed.append(link)
                    continue
                try:
                    page = await crawler.arun(url=link, config=CrawlerRunConfig(
                        cache_mode=CacheMode.BYPASS, page_timeout=25000, verbose=False
                    ))
                    text = str(page.markdown or "").strip()
                    if page.success and (page.status_code or 200) < 400 and text:
                        pages.append({"url": link, "markdown": text[:24000], "truncated": len(text)>24000})
                    else:
                        failed.append(link)
                except Exception:
                    failed.append(link)
    except Exception:
        return "Error: Could not start the scraper. Check the installed browser and BROWSER_CHANNEL."
    result = {"pages": pages, "failed": failed}
    create_tool_log("deep_search", links, result, prompt_id)
    return json.dumps(result) if pages else "Error: No readable pages returned."
