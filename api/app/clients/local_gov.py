from http.client import HTTPException
import json
from urllib.error import HTTPError, URLError
from urllib.parse import unquote, urlencode
from urllib.request import build_opener

from scripts.web_fetch import NoRedirect


def documents(title: str, code: str | None, key: str) -> list[dict]:
    params = {"serviceKey": unquote(key), "type": "JSON", "pageNo": 1,
              "numOfRows": 100, "docTtl": title}
    if code:
        params["stdgCd"] = code
    endpoint = "https://apis.data.go.kr/B551982/lpd/doc_info"
    try:
        with build_opener(NoRedirect()).open(f"{endpoint}?{urlencode(params)}", timeout=20) as response:
            result = json.load(response)
        code = str(result["header"]["resultCode"])
        if code == "K3" and str(result["body"].get("totalCount")) == "0":
            return []
        if code not in {"K0", "0", "00"}:
            raise RuntimeError("지방정부 공공문서 API가 조회를 거절했습니다.")
        body = result["body"]
        items = body.get("items") or []
        if isinstance(items, dict):
            items = items.get("item") or []
        if isinstance(items, dict):
            return [items]
        if not isinstance(items, list) or not all(isinstance(item, dict) for item in items):
            raise ValueError
        return items
    except HTTPError as error:
        error.close()
        raise RuntimeError(f"지방정부 공공문서 HTTP {error.code}") from None
    except (HTTPException, URLError, OSError, ValueError, KeyError, TypeError, AttributeError):
        raise RuntimeError("지방정부 공공문서 응답을 읽지 못했습니다.") from None
