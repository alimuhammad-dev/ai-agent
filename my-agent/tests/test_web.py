import httpx
import pytest

from agent.execute_tool import execute_tool
from agent.tools import web


@pytest.fixture
def fake_firecrawl(monkeypatch):
    monkeypatch.setenv("FIRECRAWL_API_KEY", "test-key")

    def answer_with(data, status=200):
        requests = []

        def post(url, *, headers, json, timeout):
            assert headers == {"Authorization": "Bearer test-key"}
            assert timeout == 60
            requests.append((url, json))
            request = httpx.Request("POST", url)
            return httpx.Response(status, json={"success": True, "data": data}, request=request)

        monkeypatch.setattr(web.httpx, "post", post)
        return requests

    return answer_with


def test_search_shows_title_address_and_description(fake_firecrawl):
    requests = fake_firecrawl({
        "web": [{"title": "Python", "url": "https://python.org", "description": "Home"}]
    })

    assert execute_tool("web_search", {"query": "python"}) == "Python\nhttps://python.org\nHome"
    assert requests == [(f"{web.FIRECRAWL}/search", {"query": "python", "limit": 5})]


def test_long_page_is_cut(fake_firecrawl):
    prefix = "a" * web.MAX_CHARS
    requests = fake_firecrawl({"markdown": prefix + "b"})

    url = "https://example.com/page"
    result = execute_tool("read_page", {"url": url})

    assert result == f"{prefix}\n\n(Cut: this is the first {web.MAX_CHARS} of {web.MAX_CHARS + 1} characters)"
    assert requests == [(f"{web.FIRECRAWL}/scrape", {"url": url, "formats": ["markdown"]})]


def test_failed_request_is_explained(fake_firecrawl):
    fake_firecrawl({}, status=402)
    result = execute_tool("web_search", {"query": "python"})

    assert result.startswith("Error running web_search:")
    assert "402" in result


def test_missing_key_is_explained(monkeypatch):
    monkeypatch.delenv("FIRECRAWL_API_KEY", raising=False)

    assert "no FIRECRAWL_API_KEY" in execute_tool("web_search", {"query": "python"})


def test_read_page_rejects_non_web_urls(fake_firecrawl):
    requests = fake_firecrawl({})

    assert "Invalid arguments for read_page" in execute_tool("read_page", {"url": "file:///notes.txt"})
    assert requests == []
