#!/usr/bin/env python3
"""A股简易选股器 — 零依赖本地网页工具。

数据来源：东方财富全市场行情公开接口（免 key、免登录）。
全市场约 5800 只 A 股分页拉取后在本地按条件筛选。
仅作数据筛选演示，不构成投资建议。

用法：python3 app.py [--port 8768]，浏览器打开 http://127.0.0.1:8768
"""
import argparse
import json
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs

# push2 过载时会 302 跳到 push2delay，也会直接 502/超时；备用域名成功率更高，优先用它
# 2026-12-05 实测：主域名与 push2delay 同时 502 时，编号节点 48.push2 仍可达，故纳入兜底链
HOSTS = ["https://push2delay.eastmoney.com", "https://48.push2.eastmoney.com",
         "https://push2.eastmoney.com", "https://82.push2.eastmoney.com"]
STATIC = Path(__file__).parent / "static"
PAGE_SIZE = 500
RESULT_CAP = 300
_cache = {}  # "market" -> (ts, snapshot)
_scan_lock = threading.Lock()

# fid 用 f12（代码）：按涨幅排序时盘中价格变动会让股票跨页漂移、整页漏掉，
# 代码序不随行情变，分页才稳定；筛选结果在本地再按涨幅排序，不受影响。
CLIST_PATH = ("/api/qt/clist/get?pn={pn}&pz=" + str(PAGE_SIZE) +
              "&po=1&np=1&fltt=2&invt=2&fid=f12"
              "&fs=m:0+t:6,m:0+t:80,m:1+t:2,m:1+t:23"
              "&fields=f12,f14,f2,f3,f5,f6,f8,f10,f15,f16,f17,f18")


def fetch_json(url, timeout=8):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def num(v):
    """接口缺失值会返回 '-' 字符串，统一转成 None。"""
    if isinstance(v, (int, float)):
        return v
    return None


def norm_stock(x):
    return {
        "code": x.get("f12"), "name": x.get("f14") or "-",
        "price": num(x.get("f2")),
        "pct": num(x.get("f3")),
        "volume": num(x.get("f5")),            # 成交量(手)
        "amount": num(x.get("f6")) or 0,       # 成交额(元)
        "turnover": num(x.get("f8")),          # 换手率%
        "vol_ratio": num(x.get("f10")),        # 量比
        "high": num(x.get("f15")),
        "low": num(x.get("f16")),
        "open": num(x.get("f17")),
        "prev_close": num(x.get("f18")),
    }


def fetch_page(pn):
    """单页拉取：双域名轮换重试，最终失败返回 None。
    注意：该接口单页实际最多返回 100 条（pz 传 500 也一样），pn 按 100 步进。"""
    path = CLIST_PATH.format(pn=pn)
    for _ in range(2):  # 4 个域名 × 2 轮 = 8 次尝试，与原 2 域名 × 4 轮同预算、覆盖更广
        for host in HOSTS:
            try:
                data = fetch_json(host + path, timeout=6)
                return data.get("data") or {}
            except Exception:
                time.sleep(0.6)
    return None


def scan_market():
    """全市场分页扫描，返回快照 dict；单页拉不到时标记 partial 而不是整体失败。"""
    with _scan_lock:
        now = time.time()
        hit = _cache.get("market")
        if hit and now - hit[0] < 60:
            return hit[1]
        t0 = time.time()
        first = fetch_page(1)
        if first is None:
            snapshot = {
                "stocks": [], "scanned": 0, "partial": True,
                "scan_seconds": round(time.time() - t0, 1),
                "fetched_at": datetime.now().strftime("%H:%M:%S"),
            }
            _cache["market"] = (time.time(), snapshot)  # 以扫描完成时刻计缓存，避免慢扫描生下来就过期
            return snapshot
        total = first.get("total") or 0
        first_diff = first.get("diff") or []
        by_code = {}

        def absorb(diff):
            for x in diff:  # 盘中价格变动会让相邻页出现个别重复，按代码去重
                s = norm_stock(x)
                by_code.setdefault(s["code"], s)

        absorb(first_diff)
        page_size = len(first_diff) or 100
        pages = (total + page_size - 1) // page_size if total else 1
        failed = []
        if pages > 1:  # 其余页并发拉取，失败页先记下来，后面串行补拉
            with ThreadPoolExecutor(max_workers=4) as ex:
                for pn, data in zip(range(2, pages + 1),
                                    ex.map(fetch_page, range(2, pages + 1))):
                    if data is None:
                        failed.append(pn)
                    else:
                        absorb(data.get("diff") or [])
        for _ in range(2):  # 502 是阵发性的，隔一会儿串行补拉失败页，大概率能补齐
            if not failed:
                break
            remain = []
            for pn in failed:
                data = fetch_page(pn)
                if data is None:
                    remain.append(pn)
                else:
                    absorb(data.get("diff") or [])
                time.sleep(0.5)
            failed = remain
        partial = bool(failed)
        stocks = list(by_code.values())
        snapshot = {
            "stocks": stocks,
            "scanned": len(stocks),
            "partial": partial,
            "scan_seconds": round(time.time() - t0, 1),
            "fetched_at": datetime.now().strftime("%H:%M:%S"),
        }
        _cache["market"] = (time.time(), snapshot)  # 以扫描完成时刻计缓存，避免慢扫描生下来就过期
        return snapshot


def fnum(q, key):
    """取数值型查询参数，非法/缺失返回 None。"""
    v = (q.get(key) or [None])[0]
    if v in (None, ""):
        return None
    try:
        return float(v)
    except ValueError:
        return None


def screen_payload(q):
    snap = scan_market()
    min_pct = fnum(q, "min_pct")
    max_pct = fnum(q, "max_pct")
    min_turnover = fnum(q, "min_turnover")
    min_vol_ratio = fnum(q, "min_vol_ratio")
    min_amount_yi = fnum(q, "min_amount_yi")
    max_price = fnum(q, "max_price")
    exclude_st = (q.get("exclude_st") or ["1"])[0] != "0"
    keyword = ((q.get("keyword") or [""])[0] or "").strip()

    def ok(s):
        if exclude_st and "ST" in s["name"].upper():
            return False
        if keyword and keyword not in s["name"] and keyword not in (s["code"] or ""):
            return False
        if min_pct is not None and (s["pct"] is None or s["pct"] < min_pct):
            return False
        if max_pct is not None and (s["pct"] is None or s["pct"] > max_pct):
            return False
        if min_turnover is not None and (s["turnover"] is None or s["turnover"] < min_turnover):
            return False
        if min_vol_ratio is not None and (s["vol_ratio"] is None or s["vol_ratio"] < min_vol_ratio):
            return False
        if min_amount_yi is not None and s["amount"] < min_amount_yi * 1e8:
            return False
        if max_price is not None and (s["price"] is None or s["price"] > max_price):
            return False
        return True

    matched = [s for s in snap["stocks"] if ok(s)]
    matched.sort(key=lambda s: -(s["pct"] if s["pct"] is not None else -999))
    out = [{
        "code": s["code"], "name": s["name"], "price": s["price"],
        "pct": s["pct"], "turnover": s["turnover"], "vol_ratio": s["vol_ratio"],
        "amount": s["amount"], "high": s["high"], "low": s["low"],
    } for s in matched[:RESULT_CAP]]
    return {
        "stocks": out,
        "total_matched": len(matched),
        "scanned": snap["scanned"],
        "partial": snap["partial"],
        "scan_seconds": snap["scan_seconds"],
        "fetched_at": snap["fetched_at"],
    }


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        u = urlparse(self.path)
        if u.path == "/api/screen":
            q = parse_qs(u.query)
            try:
                payload = screen_payload(q)
                self._send(200, json.dumps(payload, ensure_ascii=False), "application/json")
            except Exception as e:
                self._send(502, json.dumps({"error": f"数据源暂时不可用: {e}"}, ensure_ascii=False),
                           "application/json")
            return
        path = STATIC / ("index.html" if u.path in ("/", "") else u.path.lstrip("/"))
        if path.is_file() and STATIC in path.parents:
            ctype = "text/html" if path.suffix == ".html" else "application/octet-stream"
            self._send(200, path.read_bytes(), ctype)
            return
        self._send(404, "not found", "text/plain")

    def _send(self, code, body, ctype):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", f"{ctype}; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8768)
    ap.add_argument("--host", default="127.0.0.1")
    args = ap.parse_args()
    print(f"A股简易选股器已启动: http://{args.host}:{args.port}")
    ThreadingHTTPServer((args.host, args.port), Handler).serve_forever()
