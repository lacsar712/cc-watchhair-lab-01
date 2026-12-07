# -*- coding: utf-8 -*-
"""联读门闩 · 钟表游丝校准台。

门闩（本题钉死）：
- 机芯入台的就绪判定以证据为准：主行 movement_in 必须同时有壳号拓印与照片指纹；
  只落主行一律亮红，禁止假绿。
- evidence_ledger 跨表双写联查，账实核对正式侧与证据侧是否齐套。
- 残入台凭证 movement_intent 只在 triage/归档视角出现，不混入正式 snapshot。
"""
from __future__ import annotations
from typing import Any
from db import connect


def evidence_ledger(limit: int = 500) -> dict[str, Any]:
    """跨表双写联查：每个号牌的主行/拓印/指纹齐套情况，账实核对。"""
    with connect() as conn:
        rows = conn.execute(
            """
            SELECT m.move_no AS move_no,
                   1 AS formal,
                   CASE WHEN c.id IS NOT NULL THEN 1 ELSE 0 END AS has_case_mark,
                   CASE WHEN p.id IS NOT NULL THEN 1 ELSE 0 END AS has_fingerprint,
                   CASE WHEN c.id IS NOT NULL AND p.id IS NOT NULL THEN 1 ELSE 0 END AS complete
            FROM movement_in m
            LEFT JOIN case_engraving c ON c.move_no = m.move_no
            LEFT JOIN movement_photo p ON p.move_no = m.move_no
            UNION ALL
            SELECT i.move_no AS move_no,
                   0 AS formal,
                   CASE WHEN i.case_mark IS NOT NULL AND i.case_mark <> '' THEN 1 ELSE 0 END AS has_case_mark,
                   CASE WHEN i.fingerprint IS NOT NULL AND i.fingerprint <> '' THEN 1 ELSE 0 END AS has_fingerprint,
                   0 AS complete
            FROM movement_intent i
            WHERE i.state = 'open'
            ORDER BY move_no
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        summary = conn.execute(
            """
            SELECT
              (SELECT COUNT(*) FROM movement_in) AS n_move,
              (SELECT COUNT(*) FROM case_engraving) AS n_case,
              (SELECT COUNT(*) FROM movement_photo) AS n_photo,
              (SELECT COUNT(*) FROM movement_intent WHERE state='open') AS n_open_intent,
              (SELECT COUNT(*) FROM movement_in m
                 LEFT JOIN case_engraving c ON c.move_no=m.move_no
                 LEFT JOIN movement_photo p ON p.move_no=m.move_no
               WHERE c.id IS NULL OR p.id IS NULL) AS n_half
            """
        ).fetchone()
    return {"rows": [dict(r) for r in rows], "summary": dict(summary)}


def _movement_readiness(rows: list[dict[str, Any]], open_intents: list[dict[str, Any]], ref: str) -> dict[str, Any]:
    incomplete = [r for r in rows if not r.get("case_mark") or not r.get("fingerprint")]
    if incomplete:
        nos = "、".join(str(r.get("move_no")) for r in incomplete[:8])
        ok = False
        detail = f"正式主行缺拓印/指纹，入台不立：{nos}"
    elif open_intents:
        nos = "、".join(str(r.get("move_no")) for r in open_intents[:8])
        ok = False
        detail = f"存在缺证残入台凭证（正式侧零写入）：{nos}"
    elif rows:
        ok = True
        detail = f"正式入台 {len(rows)} 条，拓印/指纹账实齐套"
    else:
        ok = False
        detail = "尚无正式入台"
    if ref:
        detail += f" · 引用={ref}"
    return {"title": "movements", "ok": ok, "detail": detail}


def snapshot(ref: str = "") -> dict[str, Any]:
    with connect() as conn:
        packs = {
            "movements": conn.execute(
                """
                SELECT m.*, c.case_mark, p.fingerprint
                FROM movement_in m
                LEFT JOIN case_engraving c ON c.move_no = m.move_no
                LEFT JOIN movement_photo p ON p.move_no = m.move_no
                ORDER BY m.id DESC LIMIT 8
                """
            ).fetchall(),
            "hairs": conn.execute("SELECT * FROM hairspring_pick ORDER BY id DESC LIMIT 8").fetchall(),
            "balances": conn.execute("SELECT * FROM balance_fit ORDER BY id DESC LIMIT 8").fetchall(),
            "isochrons": conn.execute("SELECT * FROM isochron_test ORDER BY id DESC LIMIT 8").fetchall(),
            "positions": conn.execute("SELECT * FROM position_test ORDER BY id DESC LIMIT 8").fetchall(),
            "temps": conn.execute("SELECT * FROM temp_comp ORDER BY id DESC LIMIT 8").fetchall(),
            "rates": conn.execute("SELECT * FROM rate_run ORDER BY id DESC LIMIT 8").fetchall(),
            "certs": conn.execute("SELECT * FROM final_cert ORDER BY id DESC LIMIT 8").fetchall(),
        }
        open_intents = conn.execute(
            "SELECT * FROM movement_intent WHERE state='open' ORDER BY id DESC LIMIT 8"
        ).fetchall()
    out = {k: [dict(r) for r in rows] for k, rows in packs.items()}
    intent_rows = [dict(r) for r in open_intents]
    checks = [_movement_readiness(out["movements"], intent_rows, ref)]
    for k, rows in out.items():
        if k == "movements":
            continue
        ok = bool(rows)
        checks.append({
            "title": k,
            "ok": ok,
            "detail": ("已有记录" if ok else "尚无记录") + (f" · 引用={ref}" if ref else ""),
        })
    from services.rules import rules_bundle
    return {
        "ref": ref,
        "pages": out,
        "open_intents": intent_rows,
        "ledger": evidence_ledger(),
        "rules": rules_bundle(),
        "readiness": {
            "summary_zh": "联读齐套概览（机芯入台按拓印+指纹证据判定，半行亮红）",
            "checks": checks,
        },
    }


def triage() -> dict[str, Any]:
    items = []
    snap = snapshot()
    for c in snap["readiness"]["checks"]:
        if not c["ok"]:
            items.append({"kind": "缺册", "ref": c["title"], "text": c["detail"]})
    for intent in snap.get("open_intents", []):
        items.append({
            "kind": "残入台",
            "ref": str(intent.get("move_no")),
            "text": f"入台正式不立：{intent.get('reject_reason') or '拓印/指纹未齐'}（只读凭证层）",
        })
    from services.rules import all_rule_entries
    for e in all_rule_entries():
        if e.get("status") in {"草稿", "试焙", "试煮", "试凝", "试拆", "试配", "失败"}:
            items.append({"kind": "规则提示", "ref": e["slug"], "text": e["hint"]})
    return {"count": len(items), "items": items}


def board() -> dict[str, Any]:
    t = triage()
    from services.rules import rules_bundle
    return {"title": '钟表游丝校准台', "triage": t, "chain": '机芯入台 → 游丝选配 → 摆轮装校 → 等时性测 → 位差测 → 温度补偿 → 走时走字 → 出厂检定签', "rules": rules_bundle()}
