# -*- coding: utf-8 -*-
"""用例甲（缺证整笔回滚）· 先红：夹具入台漏拓印须先复现，禁止只落主行冒充已入台。"""
from __future__ import annotations

import pytest

from conftest import full_payload, table_count


def test_夹具入台漏拓印须先复现(lab):
    payload = full_payload("MOVE-A-01")
    payload.pop("case_mark")
    before = table_count(lab.connect, "movement_in")
    with pytest.raises(ValueError) as ei:
        lab.movements.create_item(payload, "dispatcher")
    assert "拓印" in str(ei.value)
    # 入台条数不增
    assert table_count(lab.connect, "movement_in") == before
    # 拓印零行（主行不得孤立冒充已入台）
    assert table_count(lab.connect, "case_engraving", "move_no=?", ("MOVE-A-01",)) == 0
    assert table_count(lab.connect, "movement_photo", "move_no=?", ("MOVE-A-01",)) == 0


def test_缺指纹整笔回滚且主行不落(lab):
    payload = full_payload("MOVE-A-02")
    payload.pop("fingerprint")
    before = table_count(lab.connect, "movement_in")
    with pytest.raises(ValueError) as ei:
        lab.movements.create_item(payload, "dispatcher")
    assert "指纹" in str(ei.value)
    assert table_count(lab.connect, "movement_in") == before
    assert table_count(lab.connect, "case_engraving", "move_no=?", ("MOVE-A-02",)) == 0
    assert table_count(lab.connect, "movement_photo", "move_no=?", ("MOVE-A-02",)) == 0
    # 失败测甲：主行在而拓印或指纹空 —— 整库不得出现这种半行
    with lab.connect() as conn:
        half = conn.execute(
            """
            SELECT m.move_no FROM movement_in m
            LEFT JOIN case_engraving c ON c.move_no = m.move_no
            LEFT JOIN movement_photo p ON p.move_no = m.move_no
            WHERE c.id IS NULL OR p.id IS NULL
            """
        ).fetchall()
    assert [r["move_no"] for r in half] == []


def test_缺证入台意图沉独立凭证并留拒因(lab):
    payload = full_payload("MOVE-A-03")
    payload.pop("case_mark")
    with pytest.raises(ValueError):
        lab.movements.create_item(payload, "dispatcher")
    # 正式侧零写入
    assert table_count(lab.connect, "movement_in", "move_no=?", ("MOVE-A-03",)) == 0
    # 独立凭证层留痕，且为开放残入台，拒因可在入台详情读到
    open_intents = lab.movements.list_intents(only_open=True)
    mine = [r for r in open_intents if r["move_no"] == "MOVE-A-03"]
    assert len(mine) == 1
    assert "拓印" in (mine[0].get("reject_reason") or "")
    detail = lab.movements.detail("MOVE-A-03")
    assert detail is not None
    joined = "|".join(str(v) for v in detail.values())
    assert "拓印" in joined


def test_双齐同事务三写正式徽立(lab):
    item = lab.movements.create_item(full_payload("MOVE-A-04"), "dispatcher")
    assert item["status"] == "正式"
    assert item.get("case_mark") == "CASE-MOVE-A-04"
    assert item.get("fingerprint") == "FP-MOVE-A-04"
    assert table_count(lab.connect, "movement_in", "move_no=?", ("MOVE-A-04",)) == 1
    assert table_count(lab.connect, "case_engraving", "move_no=?", ("MOVE-A-04",)) == 1
    assert table_count(lab.connect, "movement_photo", "move_no=?", ("MOVE-A-04",)) == 1
    # 双齐后不再挂开放残入台
    assert [r for r in lab.movements.list_intents(only_open=True) if r["move_no"] == "MOVE-A-04"] == []


def test_升正完成后残入台沉只读归档(lab):
    payload = full_payload("MOVE-A-05")
    payload.pop("fingerprint")
    with pytest.raises(ValueError):
        lab.movements.create_item(payload, "dispatcher")
    # 补齐指纹后升正
    ok = full_payload("MOVE-A-05")
    item = lab.movements.create_item(ok, "dispatcher")
    assert item["status"] == "正式"
    assert table_count(lab.connect, "movement_in", "move_no=?", ("MOVE-A-05",)) == 1
    # 开放队列已清空，全量凭证里只剩归档态
    assert lab.movements.list_intents(only_open=True) == []
    archived = [r for r in lab.movements.list_intents(only_open=False) if r["move_no"] == "MOVE-A-05"]
    assert len(archived) == 1
    assert archived[0].get("state") in ("已升正", "archived")


def test_http缺拓印返回400且正式侧零写入(lab):
    from http_core import handle

    from auth import login

    token = login("dispatcher", "watchhair")
    payload = full_payload("MOVE-A-06")
    payload.pop("case_mark")
    before = table_count(lab.connect, "movement_in")
    st, body, *_ = handle("POST", "/api/movements", payload, {}, {"X-Watchhair-Token": token})
    assert st == 400
    assert "拓印" in body.decode("utf-8")
    assert table_count(lab.connect, "movement_in") == before
