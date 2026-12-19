import json
from types import SimpleNamespace

from app.core.config import ROOT
from app.services.products import PROFESSIONAL_IDS, recommend_products


def test_compare_real_products():
    catalog = json.loads((ROOT / "data/reference/inbody_products_kr.json").read_text(encoding="utf-8"))
    categories = {row["code"]: row["name"] for row in catalog["categories"]}
    assert PROFESSIONAL_IDS == {
        row["id"] for row in catalog["products"]
        if row["category_code"] in {"body-composition", "body-water"} and row["usage"]["code"] != "personal"
    }
    products = [SimpleNamespace(id=row["id"], name=row["name"], spec=row["specifications"],
                                category=categories[row["category_code"]]) for row in catalog["products"]]
    by_id = {product.id: product.name for product in products}
    result = recommend_products(products, {"주파수": "5,50,250,500,1000,3000kHz", "측정방식": "BIA(DSM-BIA)"})
    first = result[0]
    assert by_id[first["제품"]] == "InBody970S"
    assert "주파수 5·50·250·500·1000·3000 kHz 지원" in first["확인한 규격"]
    assert "InBody770S" not in [by_id[item["제품"]] for item in result]
    assert recommend_products(products, {"품목": "체성분분석기"}) == []
    assert recommend_products(products, {"주파수": "9999kHz"}) == []
    home = [product for product in products if product.name in {"InBodyDial H40", "InBodyDial H30", "InBody H2", "InBodyBAND3", "BWA ON"}]
    assert len(home) == 5
    assert recommend_products(home, {"주파수": "50kHz"}) == []

    bands = {"주파수": "5,50kHz"}
    shortlist = [product for product in products if product.id in {1, 3, 5, 85}]
    result = recommend_products(shortlist, bands | {"특정제품명": "다른 회사 380"})
    assert [row["제품"] for row in result] == [1, 3, 85]
    assert all("규격서에 적힌 기준 모델" not in row["확인한 규격"] for row in result)
    model = recommend_products(products, bands | {"특정제품명": " inBODY  380 "})[0]
    assert model["제품"] == 3
    assert "규격서에 적힌 기준 모델" in model["확인한 규격"]
