"""나라장터 API 호출, 응답 확인과 원본 개인정보 가리기."""

from collections import Counter
from datetime import datetime
import json
import re
import time
from urllib.error import HTTPError
from urllib.parse import quote, quote_plus, unquote, urlencode, urlsplit
from urllib.request import Request, urlopen

from app.core.config import KST
from scripts import g2b_merge


PRIVATE = re.compile(r"tel(?:No|Num|$)|ofcl|email|chrg|brffc|exctvNm|crdtrNm|rprs?nt|repres|fax|mob[il]+(?:No|Num)", re.I)
MASK = "[가림]"
PAGE_SIZE = 100


class ResponseError(Exception):
    pass


class DailyLimit(ResponseError):
    pass


def clean(value, secrets, names=()):
    if isinstance(value, dict):
        people = {item.strip() for field, item in value.items()
                  if isinstance(item, str) and g2b_merge.PRIVATE_NAME.search(field)}
        awards = value.get("bidwinrInfoList") or ""
        people.update(re.findall(r"\[\d+\^[^^\]]*\^[^^\]]*\^([^^\]]+)", awards))
        names = tuple(sorted(set(names) | (people - {"", "-", MASK}), key=lambda name: (-len(name), name)))
        result = {}
        for field, item in value.items():
            if item is None or item == "":
                continue
            institution = field.casefold().endswith("insttnm")
            if PRIVATE.search(field) and not institution:
                item = MASK
            elif field == "bidwinrInfoList" and isinstance(item, str):
                item = re.sub(r"(\[\d+\^[^^\]]*\^[^^\]]*\^)[^^\]]*", r"\1[가림]", item)
            structural = institution or field in g2b_merge.REF_FIELDS or field.endswith(("Dt", "Ord"))
            result[clean(field, secrets)] = clean(item, secrets, () if structural else names)
        return result
    if isinstance(value, list):
        return [clean(item, secrets, names) for item in value]
    if isinstance(value, str):
        for secret in secrets:
            value = re.sub(re.escape(secret), MASK, value, flags=re.I)
        return g2b_merge.redact(value.replace("\x00", ""), names)
    return value


class Client:
    def __init__(self, key, directory, daily_limit=1000):
        self.key = unquote(key)
        self.secrets = sorted({key, self.key, quote(self.key, safe=""), quote_plus(self.key)} - {""}, key=len, reverse=True)
        self.directory = directory
        self.daily_limit = daily_limit
        self.calls = Counter()
        self.last_request = 0.0

    def _page(self, url, service, params):
        if not self.key:
            raise ResponseError("DATA_GO_KR_KEY 설정 확인 필요")
        target = urlsplit(url)
        if target.scheme != "https" or target.netloc != "apis.data.go.kr" or target.query or target.fragment:
            raise ResponseError("나라장터 API 주소 확인 필요")
        query = urlencode(params | {"serviceKey": self.key, "numOfRows": PAGE_SIZE, "type": "json"})
        request = Request(f"{url}?{query}", headers={"User-Agent": "inbody-signal/0.1"})
        for attempt in range(2):
            state_path = self.directory / f"calls-{datetime.now(KST).date()}.json"
            state = g2b_merge.read_json(state_path) if state_path.is_file() else {}
            usage = state.setdefault(service, {"count": 0, "limited": False})
            if usage["limited"] or usage["count"] >= self.daily_limit:
                raise DailyLimit("일일 호출 한도")
            time.sleep(max(0, 0.42 - (time.monotonic() - self.last_request)))
            usage["count"] += 1
            g2b_merge.write_json(state_path, state)
            self.calls[service] += 1
            self.last_request = time.monotonic()
            try:
                with urlopen(request, timeout=20) as response:
                    return self._decode(response.read())
            except HTTPError as error:
                status = error.code
                error.close()
                if status == 429:
                    usage["limited"] = True
                    g2b_merge.write_json(state_path, state)
                    raise DailyLimit("HTTP 429 일일 호출 한도") from None
                reason = f"HTTP {status}"
                if status < 500:
                    break
            except DailyLimit:
                usage["limited"] = True
                g2b_merge.write_json(state_path, state)
                raise
            except OSError:
                reason = "API 접속 실패 또는 시간 초과"
            if not attempt:
                time.sleep(1)
        raise ResponseError(reason) from None

    def _decode(self, payload):
        try:
            root = json.loads(payload)
            response = (root.get("response") or root.get("OpenAPI_ServiceResponse")
                        or root.get("nkoneps.com.response.ResponseError") or root)
            header = response.get("header") or response.get("cmmMsgHeader") or {}
            code = str(header.get("resultCode", header.get("returnReasonCode", "")))
        except (AttributeError, TypeError, ValueError):
            # 공공데이터포털 오류는 JSON 요청에도 XML로 돌아올 수 있다.
            match = re.search(rb"<(?:returnReasonCode|resultCode)>\s*([0-9]{1,3})\s*</", payload)
            code = match[1].decode("ascii") if match else ""
            response = {}
        if code in {"22", "022"}:
            raise DailyLimit("API 응답코드 22 일일 호출 한도")
        if code in {"3", "03"}:
            return 0, []
        if code not in {"0", "00", "0000"}:
            raise ResponseError(f"API 응답코드 {code}" if re.fullmatch(r"[0-9]{1,4}", code) else "API 응답 형식 확인 필요")
        try:
            body = response["body"]
            total = int(body["totalCount"])
            items = body.get("items") or []
            if isinstance(items, dict):
                items = items.get("item") or []
            if isinstance(items, dict):
                items = [items]
            if not isinstance(items, list) or any(not isinstance(item, dict) for item in items):
                raise ValueError
            return total, clean(items, self.secrets)
        except (AttributeError, KeyError, TypeError, ValueError):
            raise ResponseError("API 자료 형식 확인 필요") from None

    def rows(self, url, params):
        service = urlsplit(url).path.split("/")[-2]
        page, seen = 1, 0
        while True:
            total, items = self._page(url, service, params | {"pageNo": page})
            yield from items
            seen += len(items)
            if seen >= total:
                return
            if not items:
                raise ResponseError("API 페이지 응답 누락")
            page += 1
