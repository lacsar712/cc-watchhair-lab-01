# -*- coding: utf-8 -*-
"""争用用例 · 先红：同号牌双会话双入台只一路；并发不得产生半行。"""
from __future__ import annotations

import threading

import pytest

from conftest import full_payload, table_count


def _run_concurrently(fn, times: int) -> list[Exception | None]:
    errors: list[Exception | None] = [None] * times
    barrier = threading.Barrier(times)

    def worker(i: int) -> None:
        barrier.wait()
        try:
            fn(i)
        except Exception as exc:  # noqa: BLE001 - 汇总到主线程断言
            errors[i] = exc

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(times)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return errors


def test_同号牌双会话双入台只一路(lab):
    payload = full_payload("MOVE-C-01")

    def submit(_i: int) -> None:
        lab.movements.create_item(dict(payload), f"dispatcher-{_i}")

    errors = _run_concurrently(submit, 2)
    assert sum(e is None for e in errors) == 1
    loser = next(e for e in errors if e is not None)
    assert isinstance(loser, ValueError)
    assert "同号牌" in str(loser) or "已入台" in str(loser)
    assert table_count(lab.connect, "movement_in", "move_no=?", ("MOVE-C-01",)) == 1
    assert table_count(lab.connect, "case_engraving", "move_no=?", ("MOVE-C-01",)) == 1
    assert table_count(lab.connect, "movement_photo", "move_no=?", ("MOVE-C-01",)) == 1


def test_缺证并发正式侧零写入(lab):
    payload = full_payload("MOVE-C-02")
    payload.pop("fingerprint")

    def submit(_i: int) -> None:
        lab.movements.create_item(dict(payload), f"dispatcher-{_i}")

    errors = _run_concurrently(submit, 2)
    assert errors and all(isinstance(e, ValueError) and "指纹" in str(e) for e in errors)
    assert table_count(lab.connect, "movement_in", "move_no=?", ("MOVE-C-02",)) == 0
    assert table_count(lab.connect, "case_engraving", "move_no=?", ("MOVE-C-02",)) == 0
    assert table_count(lab.connect, "movement_photo", "move_no=?", ("MOVE-C-02",)) == 0
    assert len(lab.movements.list_intents(only_open=True)) >= 1


def test_http双请求只一路(lab):
    from http_core import handle

    from auth import login

    token = login("dispatcher", "watchhair")
    payload = full_payload("MOVE-C-03")
    statuses: list[int] = []
    barrier = threading.Barrier(2)

    def hit(_i: int) -> None:
        barrier.wait()
        st, _b, *_ = handle(
            "POST", "/api/movements", dict(payload), {}, {"X-Watchhair-Token": token}
        )
        statuses.append(st)

    threads = [threading.Thread(target=hit, args=(i,)) for i in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(statuses) == [200, 400]
    assert table_count(lab.connect, "movement_in", "move_no=?", ("MOVE-C-03",)) == 1


def test_拓印指纹跨表双写联查核对账实(lab):
    for no in ("MOVE-C-04", "MOVE-C-05"):
        lab.movements.create_item(full_payload(no), "dispatcher")
    ledger = lab.gate.evidence_ledger()
    rows = {r["move_no"]: r for r in ledger["rows"] if r["move_no"] in ("MOVE-C-04", "MOVE-C-05")}
    for no, r in rows.items():
        assert r["formal"] in (1, True)
        assert r["has_case_mark"] in (1, True)
        assert r["has_fingerprint"] in (1, True)
        assert r["complete"] in (1, True)
    # 三表行数账实相符，无孤立拓印/指纹
    with lab.connect() as conn:
        n_move = conn.execute("SELECT COUNT(*) AS c FROM movement_in").fetchone()["c"]
        n_case = conn.execute("SELECT COUNT(*) AS c FROM case_engraving").fetchone()["c"]
        n_photo = conn.execute("SELECT COUNT(*) AS c FROM movement_photo").fetchone()["c"]
        orphans = conn.execute(
            """
            SELECT COUNT(*) AS c FROM case_engraving c
            LEFT JOIN movement_in m ON m.move_no = c.move_no WHERE m.id IS NULL
            """
        ).fetchone()["c"]
    assert n_move == n_case == n_photo
    assert orphans == 0
