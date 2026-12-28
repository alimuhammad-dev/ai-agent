import os

import httpx
from pydantic import AnyHttpUrl, BaseModel, Field

from agent.tools.tool import Tool

FIRECRAWL = "https://api.firecrawl.dev/v2"
MAX_CHARS = 20_000
SEARCH_LIMIT = 5


def firecrawl(endpoint: str, body: dict) -> dict:
    key = os.environ.get("FIRECRAWL_API_KEY", "").strip()
    if not key:
        raise RuntimeError("web tools are off: there is no FIRECRAWL_API_KEY in .env")
    response = httpx.post(
        f"{FIRECRAWL}/{endpoint}",
        headers={"Authorization": f"Bearer {key}"},
        json=body,
        timeout=60,
    )
    response.raise_for_status()
    return response.json()["data"]


class WebSearchArgs(BaseModel):
    query: str = Field(description="What to search for, in a few words")


def web_search(args: WebSearchArgs) -> str:
    results = firecrawl("search", {"query": args.query, "limit": SEARCH_LIMIT}).get("web") or []
    if not results:
        return "No results. Try different words"
    return "\n\n".join(
        f"{result.get('title') or ''}\n{result['url']}\n{result.get('description') or ''}"
        for result in results[:SEARCH_LIMIT]
    )


class ReadPageArgs(BaseModel):
    url: AnyHttpUrl = Field(description="The full address of the page, including https:// or http://")


def read_page(args: ReadPageArgs) -> str:
    page = firecrawl("scrape", {"url": str(args.url), "formats": ["markdown"]})
    text = page.get("markdown") or "The page has no text"
    if len(text) > MAX_CHARS:
        return f"{text[:MAX_CHARS]}\n\n(Cut: this is the first {MAX_CHARS} of {len(text)} characters)"
    return text


web_search_tool = Tool(
    name="web_search",
    description=(
        "Search the web for facts that change, such as news, prices and versions. "
        "Returns titles, addresses and short descriptions for up to five pages. "
        "Use read_page when you already have the address."
    ),
    args=WebSearchArgs,
    execute=web_search,
)

read_page_tool = Tool(
    name="read_page",
    description="Read the text of one web page, for example one that web_search found",
    args=ReadPageArgs,
    execute=read_page,
)
