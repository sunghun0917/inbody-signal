from http.client import HTTPException
import json
from urllib.error import HTTPError, URLError
from urllib.request import Request, build_opener

from scripts.web_fetch import NoRedirect


def search(query: str, key: str) -> list[str]:
    payload = {"query": query, "country": "KR", "max_results": 10, "max_tokens_per_page": 1}
    request = Request(
        "https://api.perplexity.ai/search",
        data=json.dumps(payload).encode(),
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
    )
    try:
        with build_opener(NoRedirect()).open(request, timeout=20) as response:
            return [row["url"] for row in json.load(response)["results"]]
    except HTTPError as error:
        error.close()
        raise RuntimeError(f"Perplexity 검색 HTTP {error.code}") from None
    except (HTTPException, URLError, OSError, ValueError, KeyError, TypeError):
        raise RuntimeError("Perplexity 검색 응답을 읽지 못했습니다.") from None
