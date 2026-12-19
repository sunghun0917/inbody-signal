"""나라장터 규격을 저장된 제품 사양과 비교한다."""

import re
from unicodedata import normalize


PROFESSIONAL_IDS = frozenset({6, 5, 4, 3, 85, 2, 1, 7, 8})
CATEGORIES = {"체성분분석기", "체수분측정기"}
FREQUENCY_GROUP = re.compile(r"(\d+(?:\.\d+)?(?:\s*[,·/]\s*\d+(?:\.\d+)?)*)\s*([kM]Hz)", re.I)
METHODS = re.compile(r"DSM[ -]?BIA|SMFIM|(?<![A-Z])BIA|DXA|DEXA", re.I)


def _frequencies(text):
    result = set()
    for group, unit in FREQUENCY_GROUP.findall(normalize("NFKC", text)):
        scale = 1000 if unit.lower() == "mhz" else 1
        result.update(float(number) * scale for number in re.findall(r"\d+(?:\.\d+)?", group))
    return result


def _method_tokens(text):
    text = text.upper()
    tokens = {match.replace(" ", "").replace("-", "").replace("DEXA", "DXA") for match in METHODS.findall(text)}
    if "부위별 직접 다주파수" in text:
        tokens.add("DSMBIA")
    if "임피던스" in text or "DSMBIA" in tokens or "SMFIM" in tokens:
        tokens.add("BIA")
    return tokens


def _check(matched, unknown, label, value, supported):
    if supported is True:
        if label == "요구기능":
            matched.append({"체수분": "체수분 측정", "위상각": "위상각 측정", "내장지방": "내장지방 확인"}.get(value, value))
        else:
            matched.append(f"{label} {value} 지원")
    elif supported is None:
        unknown.append(value if label == "요구기능" else f"{label} {value}")
    return supported is not False


def _features(value, comparison, manual, spec):
    catalog_features = [
        *(comparison.get("reportTypes") or []),
        *(str(row.get("value") or "") for row in spec.get("detail_page_rows", [])),
        *(spec.get("features") or []),
        *(item for report in spec.get("result_reports") or [] for item in report.get("measurement_or_analysis_items") or []),
    ]
    feature_text = "\n".join(re.sub(r"[^\w]", "", feature) for feature in catalog_features)
    phase = comparison.get("phaseAngleCount", manual.get("phase_angle_count"))
    for feature in re.split(r"\s*[,\n]\s*", value):
        token = re.sub(r"[^\w]", "", feature)
        if feature == "위상각" and isinstance(phase, int):
            supported = phase > 0
        elif feature == "소아용 결과지" and re.search(r"소아.{0,8}결과지", feature_text):
            supported = True
        elif feature == "결과 전산 연동" and set(comparison.get("resultCheck") or []) & {"LookinBody Web", "LB 프로그램"}:
            supported = True
        else:
            supported = True if token and token in feature_text else None
        if feature:
            if feature == "내장지방" and "내장지방단면적" in feature_text:
                feature = "내장지방 단면적 확인"
            yield "요구기능", feature, supported


def _frequency_requirement(value):
    required = _frequencies(value)
    band_range = re.search(r"(\d+(?:\.\d+)?)\s*[~～]\s*(\d+(?:\.\d+)?)\s*([kM]Hz)", value, re.I)
    count = re.search(r"(\d+)\s*가지\s*이상", value)
    if band_range:
        scale = 1000 if band_range[3].lower() == "mhz" else 1
        required = {float(band_range[1]) * scale, float(band_range[2]) * scale}
    label = "·".join(f"{band:g}" for band in sorted(required)) + " kHz" if required and not band_range else value
    return label, required, int(count[1]) if count else 0


def _compare(spec, specifications, bands, frequency):
    comparison = spec.get("manufacturer_comparison_data") or {}
    manual = spec.get("manual") or {}
    label, required, count = frequency
    if label:
        supported = (required <= bands and len(bands) >= count) if bands and required else None
        yield "주파수", label, supported
    if value := specifications.get("측정방식"):
        methods = [str(method.get(key, "")) for method in comparison.get("measurementMethods") or []
                   for key in ("name", "shortName")]
        available = _method_tokens(" ".join([*methods, str(manual.get("measurement_method") or "")]))
        required = _method_tokens(value)
        yield "측정방식", value, required <= available if required and available else None
    if value := specifications.get("측정부위"):
        impedance_count = comparison.get("impedanceCount") or manual.get("impedance_count")
        sites = re.fullmatch(r"(\d+)\s*부위", value)
        supported = None
        if sites and bands and isinstance(impedance_count, int) and impedance_count % len(bands) == 0:
            supported = impedance_count // len(bands) >= int(sites[1])
        yield "측정부위", value, supported
    if value := specifications.get("요구기능"):
        yield from _features(value, comparison, manual, spec)
    if value := specifications.get("규격"):
        yield "규격", value, None


def recommend_products(products, specifications):
    recommendations = []
    reference = "".join(specifications.get("특정제품명", "").casefold().split())
    frequency = _frequency_requirement(specifications.get("주파수", ""))
    _, required, count = frequency
    for product in products:
        if product.id not in PROFESSIONAL_IDS or product.category not in CATEGORIES:
            continue
        spec = product.spec or {}
        comparison = spec.get("manufacturer_comparison_data") or {}
        manual = spec.get("manual") or {}
        bands = _frequencies(" ".join(comparison.get("impedanceFrequencyBands") or []))
        bands = bands or set(manual.get("impedance_frequencies_khz") or [])
        named = bool(reference) and "".join(product.name.casefold().split()) == reference
        matched, unknown = [], []
        if named:
            matched.append("규격서에 적힌 기준 모델")
        if all(_check(matched, unknown, *item) for item in _compare(spec, specifications, bands, frequency)) and matched:
            extra = len(bands) - max(len(required), count) if required and required <= bands else float("inf")
            rank = (not named, -len(matched), extra, product.id)
            recommendations.append((rank, {"제품": product.id, "확인한 규격": matched, "확인 필요": unknown}))
    return [row for _, row in sorted(recommendations)[:3]]
