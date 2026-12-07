# -*- coding: utf-8 -*-
"""共享夹具：每个用例一套全新的内存隔离模块与独立 sqlite 库。"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1] / "backend"
FRONTEND = BACKEND.parent / "frontend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

_RELOAD_PREFIXES = ("services",)
_RELOAD_EXACT = {"db", "auth", "seed", "session_util", "http_core"}


def _purge_modules() -> None:
    for name in list(sys.modules):
        if name in _RELOAD_EXACT or name.startswith(_RELOAD_PREFIXES):
            sys.modules.pop(name, None)


@pytest.fixture()
def lab(tmp_path, monkeypatch):
    monkeypatch.setenv("WATCHHAIR_DATA", str(tmp_path))
    monkeypatch.setenv("LAB_FRONTEND", str(FRONTEND))
    _purge_modules()
    import seed  # noqa: E402

    seed.seed_data()
    from db import connect  # noqa: E402
    from services import balances_svc, hair_gate, hairs_svc, movements_svc  # noqa: E402

    class Lab:
        pass

    holder = Lab()
    holder.connect = connect
    holder.movements = movements_svc
    holder.hairs = hairs_svc
    holder.balances = balances_svc
    holder.gate = hair_gate
    holder.tmp = tmp_path
    return holder


def full_payload(move_no: str = "MOVE-RX-1") -> dict:
    """拓印与指纹双齐的入台载荷。"""
    return {
        "move_no": move_no,
        "caliber": "CALI-RX",
        "qty": 1,
        "note": "夹具入台",
        "case_mark": f"CASE-{move_no}",
        "fingerprint": f"FP-{move_no}",
    }


def table_count(connect, table: str, where: str = "", params: tuple = ()) -> int:
    with connect() as conn:
        sql = f"SELECT COUNT(*) AS c FROM {table}"
        if where:
            sql += " WHERE " + where
        return int(conn.execute(sql, params).fetchone()["c"])
