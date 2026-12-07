# -*- coding: utf-8 -*-
"""钟表游丝校准台 · 游丝选配（切向/粗磨/克拉/品位证/回测批/风控尺 禁同骨）。

门闩（本题钉死）：
- 选配只认正式入台且拓印、指纹双齐的号牌；movement_in 主行不构成入台痕。
- 残入台（movement_intent 开放凭证）与未入台号牌一律拒，禁止把残入台刷成可选配。
"""
from __future__ import annotations

from typing import Any

from db import audit, connect, now_iso


def _formal_intake(conn, move_no: str) -> dict[str, Any] | None:
    """已拓印集合：主行 + 壳号拓印 + 照片指纹三表齐套才算正式入台。"""
    return conn.execute(
        """
        SELECT m.move_no, c.case_mark, p.fingerprint
        FROM movement_in m
        JOIN case_engraving c ON c.move_no = m.move_no
        JOIN movement_photo p ON p.move_no = m.move_no
        WHERE m.move_no=?
        """,
        (move_no,),
    ).fetchone()


def list_items(limit: int = 200) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute("SELECT * FROM hairspring_pick ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]


def get_item(item_id: int) -> dict[str, Any] | None:
    with connect() as conn:
        r = conn.execute("SELECT * FROM hairspring_pick WHERE id=?", (item_id,)).fetchone()
    return dict(r) if r else None


def create_item(payload: dict[str, Any], actor: str) -> dict[str, Any]:
    data = dict(payload or {})
    data.setdefault("status", '试配')
    data.setdefault("note", "")
    data.setdefault("actor", "system")
    if data.get("hair_no") in (None, ""):
        raise ValueError("hair_no不能为空")
    if data.get("move_no") in (None, ""):
        raise ValueError("move_no不能为空")
    if data.get("spring_code") in (None, ""):
        raise ValueError("spring_code不能为空")
    if data.get("status") in (None, ""):
        raise ValueError("status不能为空")

    move_no = str(data["move_no"]).strip()
    with connect() as conn:
        # 游丝选配读入台空则拒：只放已拓印、已留指纹的正式入台。
        intake = _formal_intake(conn, move_no)
        if intake is None:
            open_intent = conn.execute(
                "SELECT id FROM movement_intent WHERE move_no=? AND state='open'",
                (move_no,),
            ).fetchone()
            if open_intent:
                raise ValueError(f"号牌 {move_no} 仍是缺证残入台，拓印/指纹未齐，不可选配")
            raise ValueError(f"号牌 {move_no} 无正式入台痕（主行+拓印+指纹未齐），不可选配")

    data["created_at"] = now_iso()
    data["updated_at"] = now_iso()
    data["actor"] = actor or data.get("actor") or "system"
    cols = ['hair_no', 'move_no', 'spring_code', 'status', 'note', 'actor', 'created_at', 'updated_at']
    values = [data.get(c) for c in cols]
    ph = ", ".join("?" for _ in cols)
    with connect() as conn:
        cur = conn.execute(
            "INSERT INTO hairspring_pick (" + ", ".join(cols) + ") VALUES (" + ph + ")",
            values,
        )
        conn.commit()
        item_id = int(cur.lastrowid)
    audit("hairspring_pick", item_id, "create", "游丝选配写入（已核验正式入台）", actor)
    item = get_item(item_id)
    if not item:
        raise ValueError("写入后读取失败")
    return item


def update_status(item_id: int, status: str, actor: str) -> dict[str, Any]:
    if not status:
        raise ValueError("状态不能为空")
    from services.policy import transition_note, validate_status
    validate_status("hairspring_pick", status)
    old = get_item(item_id)
    if not old:
        raise ValueError("记录不存在")
    with connect() as conn:
        conn.execute(
            "UPDATE hairspring_pick SET status=?, updated_at=? WHERE id=?",
            (status, now_iso(), item_id),
        )
        conn.commit()
    audit("hairspring_pick", item_id, "status", transition_note("hairspring_pick", str(old.get("status")), status), actor)
    item = get_item(item_id)
    if not item:
        raise ValueError("记录不存在")
    return item


def search_keyword(kw: str) -> list[dict[str, Any]]:
    kw = (kw or "").strip()
    rows = list_items(500)
    if not kw:
        return rows
    return [r for r in rows if kw in "|".join(str(v) for v in r.values())]


def summarize() -> dict[str, Any]:
    rows = list_items(500)
    by: dict[str, int] = {}
    for r in rows:
        st = str(r.get("status") or "未知")
        by[st] = by.get(st, 0) + 1
    return {"title": "游丝选配", "total": len(rows), "by_status": by}


def page_bundle() -> dict[str, Any]:
    return {
        "service": "hairs_svc.py",
        "title": "游丝选配",
        "table": "hairspring_pick",
        "summary": summarize(),
        "note": "选配只放拓印/指纹双齐的正式入台号牌；残入台沉凭证层，不可选配。",
        "key_field": "hair_no",
    }
