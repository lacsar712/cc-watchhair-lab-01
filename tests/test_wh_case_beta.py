# -*- coding: utf-8 -*-
"""用例乙（双轨分流）· 先红：hairs 不得把残入台刷成可选配；正式侧零写入。"""
from __future__ import annotations

import pytest

from conftest import full_payload, table_count


def _drop_case_mark(lab, move_no: str) -> None:
    payload = full_payload(move_no)
    payload.pop("case_mark")
    with pytest.raises(ValueError):
        lab.movements.create_item(payload, "dispatcher")


def test_游丝选配读入台空_残入台不可选配(lab):
    _drop_case_mark(lab, "MOVE-B-01")
    # 失败测乙：hairs 把残入台刷成可选配 —— 必须拒
    with pytest.raises(ValueError) as ei:
        lab.hairs.create_item(
            {"hair_no": "HAIR-B-01", "move_no": "MOVE-B-01", "spring_code": "SPRI-B-01"},
            "dispatcher",
        )
    assert "入台" in str(ei.value)
    assert table_count(lab.connect, "hairspring_pick", "move_no=?", ("MOVE-B-01",)) == 0


def test_未入台号牌游丝选配拒(lab):
    with pytest.raises(ValueError):
        lab.hairs.create_item(
            {"hair_no": "HAIR-B-02", "move_no": "MOVE-B-GHOST", "spring_code": "SPRI-B-02"},
            "dispatcher",
        )
    assert table_count(lab.connect, "hairspring_pick", "move_no=?", ("MOVE-B-GHOST",)) == 0


def test_双齐正式入台后游丝选配放行(lab):
    lab.movements.create_item(full_payload("MOVE-B-03"), "dispatcher")
    item = lab.hairs.create_item(
        {"hair_no": "HAIR-B-03", "move_no": "MOVE-B-03", "spring_code": "SPRI-B-03"},
        "dispatcher",
    )
    assert item["move_no"] == "MOVE-B-03"
    assert table_count(lab.connect, "hairspring_pick", "move_no=?", ("MOVE-B-03",)) == 1


def test_装校无入台痕拒(lab):
    # 摆轮装校引用一条未入台的游丝号（残入台号牌也一样没有入台痕）
    _drop_case_mark(lab, "MOVE-B-04")
    with pytest.raises(ValueError):
        lab.hairs.create_item(
            {"hair_no": "HAIR-B-04", "move_no": "MOVE-B-04", "spring_code": "SPRI-B-04"},
            "dispatcher",
        )
    with pytest.raises(ValueError):
        lab.balances.create_item(
            {"bal_no": "BAL-B-04", "hair_no": "HAIR-B-04", "amp_deg": 270},
            "dispatcher",
        )
    assert table_count(lab.connect, "balance_fit", "bal_no=?", ("BAL-B-04",)) == 0


def test_联查门闩核对账实_半行亮红(lab):
    _drop_case_mark(lab, "MOVE-B-05")
    # 残入台不应在正式联读里冒充已入台
    snap = lab.gate.snapshot("MOVE-B-05")
    formal_moves = {r["move_no"] for r in snap["pages"]["movements"]}
    assert "MOVE-B-05" not in formal_moves
    ledger = lab.gate.evidence_ledger()
    rows = [r for r in ledger["rows"] if r["move_no"] == "MOVE-B-05"]
    assert rows and rows[0]["formal"] in (0, False)
    assert rows[0]["complete"] in (0, False)
    #  readiness 必须把缺拓印/缺指纹点红，而不是按"有主行"假绿
    titles = {c["title"]: c for c in snap["readiness"]["checks"]}
    assert titles["movements"]["ok"] is False
