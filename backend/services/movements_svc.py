# -*- coding: utf-8 -*-
"""钟表游丝校准台 · 机芯入台（切向/粗磨/克拉/品位证/回测批/风控尺 禁同骨）。

门闩（本题钉死）：
- 入台写口必须同事务写主行 movement_in、壳号拓印 case_engraving、照片指纹 movement_photo；
  缺拓印或缺指纹则正式入台不立，整笔回滚，禁止只落主行冒充已入台。
- 缺证意图沉独立凭证层 movement_intent（正式侧零写入），补齐升正后凭证转只读归档。
- 同号牌唯一：进程内写锁 + 库内唯一索引双保险，同号牌双会话双入台只一路。
"""
from __future__ import annotations

import sqlite3
import threading
from typing import Any

from db import audit, connect, now_iso

FORMAL_STATUS = "正式"
INTENT_OPEN = "open"
INTENT_ARCHIVED = "已升正"

# 同进程双会话（线程）串行化入台写口；跨进程由 sqlite 唯一索引兜底。
_WRITE_LOCK = threading.RLock()


def _missing_evidence(data: dict[str, Any]) -> list[str]:
    reasons: list[str] = []
    if not str(data.get("case_mark") or "").strip():
        reasons.append("缺壳号拓印")
    if not str(data.get("fingerprint") or "").strip():
        reasons.append("缺机芯照片指纹")
    return reasons


def _record_intent(data: dict[str, Any], reasons: list[str], actor: str) -> None:
    """缺证意图沉独立凭证层；同号牌只保留一条开放残入台。"""
    ts = now_iso()
    with connect() as conn:
        row = conn.execute(
            "SELECT id FROM movement_intent WHERE move_no=? AND state=?",
            (data["move_no"], INTENT_OPEN),
        ).fetchone()
        if row:
            conn.execute(
                "UPDATE movement_intent SET caliber=?, qty=?, case_mark=?, fingerprint=?, "
                "reject_reason=?, actor=?, updated_at=? WHERE id=?",
                (
                    data.get("caliber"),
                    data.get("qty"),
                    str(data.get("case_mark") or "").strip() or None,
                    str(data.get("fingerprint") or "").strip() or None,
                    "；".join(reasons),
                    actor,
                    ts,
                    row["id"],
                ),
            )
        else:
            conn.execute(
                "INSERT INTO movement_intent(move_no, caliber, qty, case_mark, fingerprint, "
                "reject_reason, state, actor, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                (
                    data["move_no"],
                    data.get("caliber"),
                    data.get("qty"),
                    str(data.get("case_mark") or "").strip() or None,
                    str(data.get("fingerprint") or "").strip() or None,
                    "；".join(reasons),
                    INTENT_OPEN,
                    actor,
                    ts,
                    ts,
                ),
            )
        conn.commit()


def list_items(limit: int = 200) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute(
            """
            SELECT m.*, c.case_mark, p.fingerprint
            FROM movement_in m
            LEFT JOIN case_engraving c ON c.move_no = m.move_no
            LEFT JOIN movement_photo p ON p.move_no = m.move_no
            ORDER BY m.id DESC LIMIT ?
            """,
            (limit,),
        ).fetchall()
    return [dict(r) for r in rows]


def get_item(item_id: int) -> dict[str, Any] | None:
    with connect() as conn:
        r = conn.execute(
            """
            SELECT m.*, c.case_mark, p.fingerprint
            FROM movement_in m
            LEFT JOIN case_engraving c ON c.move_no = m.move_no
            LEFT JOIN movement_photo p ON p.move_no = m.move_no
            WHERE m.id=?
            """,
            (item_id,),
        ).fetchone()
    return dict(r) if r else None


def _get_formal_by_move_no(conn: sqlite3.Connection, move_no: str) -> dict[str, Any] | None:
    r = conn.execute("SELECT * FROM movement_in WHERE move_no=?", (move_no,)).fetchone()
    return dict(r) if r else None


def create_item(payload: dict[str, Any], actor: str) -> dict[str, Any]:
    data = dict(payload or {})
    data.setdefault("note", "")
    if data.get("move_no") in (None, ""):
        raise ValueError("move_no不能为空")
    if data.get("caliber") in (None, ""):
        raise ValueError("caliber不能为空")
    if data.get("qty") in (None, ""):
        raise ValueError("qty不能为空")
    data["qty"] = float(data["qty"])
    actor = actor or data.get("actor") or "system"
    data["move_no"] = str(data["move_no"]).strip()
    data["case_mark"] = str(data.get("case_mark") or "").strip()
    data["fingerprint"] = str(data.get("fingerprint") or "").strip()

    reasons = _missing_evidence(data)
    with _WRITE_LOCK:
        if reasons:
            # 双轨分流：正式侧零写入，意图沉独立凭证层，入台详情可读拒因。
            _record_intent(data, reasons, actor)
            raise ValueError("入台正式不立：" + "，".join(reasons) + "；缺证意图已沉残入台凭证")

        ts = now_iso()
        try:
            with connect() as conn:
                if _get_formal_by_move_no(conn, data["move_no"]):
                    raise ValueError(f"同号牌 {data['move_no']} 已入台，禁止双入台")
                cur = conn.execute(
                    "INSERT INTO movement_in(move_no, caliber, qty, status, note, actor, "
                    "created_at, updated_at) VALUES (?,?,?,?,?,?,?,?)",
                    (
                        data["move_no"],
                        data["caliber"],
                        data["qty"],
                        FORMAL_STATUS,
                        data.get("note") or "",
                        actor,
                        ts,
                        ts,
                    ),
                )
                item_id = int(cur.lastrowid)
                # 同事务三写：主行 → 壳号拓印附页 → 机芯照片指纹，任一失败整体回滚。
                conn.execute(
                    "INSERT INTO case_engraving(move_no, case_mark, actor, created_at, updated_at) "
                    "VALUES (?,?,?,?,?)",
                    (data["move_no"], data["case_mark"], actor, ts, ts),
                )
                conn.execute(
                    "INSERT INTO movement_photo(move_no, fingerprint, actor, created_at, updated_at) "
                    "VALUES (?,?,?,?,?)",
                    (data["move_no"], data["fingerprint"], actor, ts, ts),
                )
                conn.execute(
                    "UPDATE movement_intent SET state=?, updated_at=? "
                    "WHERE move_no=? AND state=?",
                    (INTENT_ARCHIVED, ts, data["move_no"], INTENT_OPEN),
                )
                conn.commit()
        except sqlite3.IntegrityError as exc:
            # 跨进程/越锁争用由唯一索引兜底：同号牌双入台只一路。
            raise ValueError(f"同号牌 {data['move_no']} 已入台，禁止双入台") from exc

    audit("movement_in", item_id, "create", "机芯入台同事务三写（主行+拓印+指纹）", actor)
    item = get_item(item_id)
    if not item:
        raise ValueError("写入后读取失败")
    return item


def list_intents(only_open: bool = True, limit: int = 200) -> list[dict[str, Any]]:
    sql = "SELECT * FROM movement_intent"
    params: tuple[Any, ...] = ()
    if only_open:
        sql += " WHERE state=?"
        params = (INTENT_OPEN,)
    sql += " ORDER BY id DESC LIMIT ?"
    params = params + (limit,)
    with connect() as conn:
        rows = conn.execute(sql, params).fetchall()
    return [dict(r) for r in rows]


def detail(move_no: str) -> dict[str, Any] | None:
    """入台详情：正式侧三表联查；未立正式则回退残入台凭证，拒因随详情返回。"""
    with connect() as conn:
        formal = conn.execute(
            """
            SELECT m.*, c.case_mark, p.fingerprint
            FROM movement_in m
            LEFT JOIN case_engraving c ON c.move_no = m.move_no
            LEFT JOIN movement_photo p ON p.move_no = m.move_no
            WHERE m.move_no=?
            """,
            (move_no,),
        ).fetchone()
        if formal:
            out = dict(formal)
            out["formal"] = 1
            out["reject_reason"] = None
            return out
        intent = conn.execute(
            "SELECT * FROM movement_intent WHERE move_no=? ORDER BY id DESC LIMIT 1",
            (move_no,),
        ).fetchone()
    if not intent:
        return None
    out = dict(intent)
    out["formal"] = 0
    return out


def update_status(item_id: int, status: str, actor: str) -> dict[str, Any]:
    if not status:
        raise ValueError("状态不能为空")
    from services.policy import transition_note, validate_status
    validate_status("movement_in", status)
    old = get_item(item_id)
    if not old:
        raise ValueError("记录不存在")
    with connect() as conn:
        conn.execute(
            "UPDATE movement_in SET status=?, updated_at=? WHERE id=?",
            (status, now_iso(), item_id),
        )
        conn.commit()
    audit("movement_in", item_id, "status", transition_note("movement_in", str(old.get("status")), status), actor)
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
    open_intents = len(list_intents(only_open=True))
    return {
        "title": "机芯入台",
        "total": len(rows),
        "by_status": by,
        "open_intents": open_intents,
    }


def page_bundle() -> dict[str, Any]:
    return {
        "service": "movements_svc.py",
        "title": "机芯入台",
        "table": "movement_in",
        "summary": summarize(),
        "note": "入台写口同事务三写主行/拓印/指纹；缺证沉残入台凭证，正式侧零写入。",
        "key_field": "move_no",
    }
