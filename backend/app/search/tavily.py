"""Web search through Tavily (https://docs.tavily.com). The only code that knows its API."""

from dataclasses import dataclass
from typing import Protocol

import httpx


class SearchError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass
class SearchResult:
    title: str
    url: str
    snippet: str


class SearchProvider(Protocol):
    name: str

    def search(self, query: str, max_results: int) -> list[SearchResult]: ...


class TavilySearch:
    name = "tavily"

    def __init__(self, api_key: str, *, transport: httpx.BaseTransport | None = None):
        self._client = httpx.Client(
            base_url="https://api.tavily.com/",
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=30,
            transport=transport,
        )

    def close(self) -> None:
        self._client.close()

    def search(self, query: str, max_results: int) -> list[SearchResult]:
        body = {
            "query": query,
            "max_results": max_results,
            "search_depth": "basic",  # one credit per search
            "include_answer": False,
            "include_raw_content": False,
        }
        try:
            response = self._client.post("search", json=body)
        except httpx.HTTPError as error:
            raise SearchError("search_unreachable", "Could not reach the search service.") from error
        if response.status_code in (401, 403):
            raise SearchError("search_auth_failed", "The search service rejected the API key.")
        if response.status_code in (429, 432, 433):
            raise SearchError("search_limit_reached", "The search limit or credits ran out.")
        if response.status_code >= 400:
            raise SearchError("search_error", f"Search returned HTTP {response.status_code}.")
        try:
            return [
                SearchResult(
                    title=str(item.get("title") or ""),
                    url=str(item["url"]),
                    snippet=str(item.get("content") or "")[:300],
                )
                for item in response.json()["results"]
            ]
        except (ValueError, KeyError, TypeError, AttributeError) as error:
            raise SearchError("search_bad_response", "The search reply was not understood.") from error
