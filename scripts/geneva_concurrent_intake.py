#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""日内瓦拓印并发双请求脚本。

用途：对同一号牌（默认 MOVE-GENEVE-01）从两个会话并发打 POST /api/movements，
验证同号牌双入台只一路（一 200 一 400），且拓印/指纹跨表双写账实相符。

用法：
  python scripts/geneva_concurrent_intake.py                 # 打本机 14300
  python scripts/geneva_concurrent_intake.py --base http://127.0.0.1:14300 --move-no MOVE-X-9
仅用标准库，登录 dispatcher/watchhair 后双线程同栅并发。
"""
from __future__ import annotations

import argparse
import json
import threading
import urllib.error
import urllib.request


def _post(base: str, path: str, body: dict, token: str | None = None) -> tuple[int, dict]:
    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(base.rstrip("/") + path, data=data, method="POST")
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("X-Watchhair-Token", token)
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8") or "{}")


def _get(base: str, path: str, token: str) -> tuple[int, dict]:
    req = urllib.request.Request(base.rstrip("/") + path, method="GET")
    req.add_header("X-Watchhair-Token", token)
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8") or "{}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:14300")
    ap.add_argument("--move-no", default="MOVE-GENEVE-01")
    ap.add_argument("--user", default="dispatcher")
    ap.add_argument("--password", default="watchhair")
    args = ap.parse_args()

    st, body = _post(args.base, "/api/login", {"username": args.user, "password": args.password})
    if st != 200 or not body.get("token"):
        print(f"[FATAL] 登录失败 status={st} body={body}")
        return 2
    token = body["token"]
    print(f"[OK] 登录成功 user={args.user}")

    payload = {
        "move_no": args.move_no,
        "caliber": "CALI-GENEVE",
        "qty": 1,
        "case_mark": f"CASE-{args.move_no}",
        "fingerprint": f"FP-{args.move_no}",
        "note": "日内瓦拓印并发双请求",
    }
    results: list[tuple[int, dict]] = []
    barrier = threading.Barrier(2)

    def hit(idx: int) -> None:
        barrier.wait()
        results.append((idx,) + _post(args.base, "/api/movements", dict(payload), token))

    threads = [threading.Thread(target=hit, args=(i,)) for i in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    for idx, status, resp in sorted(results):
        print(f"[REQ-{idx}] status={status} resp={json.dumps(resp, ensure_ascii=False)}")
    statuses = sorted(r[1] for r in results)
    ok_single_winner = statuses == [200, 400]
    print("[CHECK] 同号牌双入台只一路:", "PASS" if ok_single_winner else "FAIL")

    st, snap = _get(args.base, "/api/gate/snapshot?ref=" + args.move_no, token)
    ledger = (snap or {}).get("ledger", {})
    rows = [r for r in ledger.get("rows", []) if r.get("move_no") == args.move_no]
    print("[LEDGER]", json.dumps(rows, ensure_ascii=False))
    formal = [r for r in rows if r.get("formal")]
    ok_ledger = (
        st == 200
        and len(formal) == 1
        and formal[0].get("has_case_mark") in (1, True)
        and formal[0].get("has_fingerprint") in (1, True)
        and formal[0].get("complete") in (1, True)
    )
    print("[CHECK] 拓印指纹跨表双写账实相符:", "PASS" if ok_ledger else "FAIL")

    readiness = {c["title"]: c for c in (snap or {}).get("readiness", {}).get("checks", [])}
    print("[READINESS] movements:", json.dumps(readiness.get("movements"), ensure_ascii=False))
    return 0 if ok_single_winner and ok_ledger else 1


if __name__ == "__main__":
    raise SystemExit(main())
