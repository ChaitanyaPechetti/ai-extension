from typing import List, Literal, TypedDict


ProviderName = Literal["mock"]


class SearchResult(TypedDict):
    title: str
    url: str
    snippet: str
    rank: int


class MockSearchProvider:
    """Simple mock provider returning canned results for demo and offline use."""

    def search(self, query: str, top_n: int = 5) -> List[SearchResult]:
        base = [
            {
                "title": "How to use Flask for simple APIs",
                "url": "https://example.com/flask-apis",
                "snippet": "A quickstart on building REST endpoints with Flask.",
            },
            {
                "title": "Understanding llama3 local inference",
                "url": "https://example.com/llama3-local",
                "snippet": "Guide to running llama3 locally with Ollama.",
            },
            {
                "title": "Search and ranking basics",
                "url": "https://example.com/search-ranking",
                "snippet": "Overview of query understanding, retrieval, and ranking.",
            },
            {
                "title": "Prompt engineering tips",
                "url": "https://example.com/prompts",
                "snippet": "Best practices for concise, cite-backed answers.",
            },
            {
                "title": "Using Python httpx for HTTP calls",
                "url": "https://example.com/httpx",
                "snippet": "Examples of sync and async requests in Python.",
            },
        ]
        results: List[SearchResult] = []
        for i, item in enumerate(base[: max(1, top_n)]):
            results.append(
                {
                    "title": item["title"],
                    "url": item["url"],
                    "snippet": item["snippet"],
                    "rank": i + 1,
                }
            )
        return results


def get_provider(name: ProviderName = "mock") -> MockSearchProvider:
    # Only mock supported for now
    return MockSearchProvider()

