"""
Script 05: Build real historical financial dataset for the Act 6 Interactive Financial Audit Dashboard.
- Reads already-cached 709 HS300 stocks (2012-2024) from `data/cache_cn_fast/`.
- For each formation year 2013..2024, takes Top 25 highest trailing-DY HS300 stocks and fetches real Baostock
  Q4 annual fundamentals (MBRevenue, netProfit, roeAvg, CFOToNP, YOYNI) across 4 parallel workers.
- Outputs `dashboard/dashboard_data.json` and `dashboard/dashboard_data.js` (zero-CORS double-click support!).
"""

import json
import os
import time
from multiprocessing import Pool
import numpy as np
import pandas as pd
import baostock as bs

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJECT_ROOT = os.path.dirname(BASE_DIR)
CACHE_FAST = os.path.join(BASE_DIR, "data", "cache_cn_fast")
OLD_CACHE = os.path.join(BASE_DIR, "data", "cache_cn")
FIN_CACHE_DIR = os.path.join(CACHE_FAST, "annual_fin")
DASH_DIR = os.path.join(PROJECT_ROOT, "dashboard")
os.makedirs(FIN_CACHE_DIR, exist_ok=True)
os.makedirs(DASH_DIR, exist_ok=True)


def bs_to_df(rs):
    rows = []
    while rs.error_code == "0" and rs.next():
        rows.append(rs.get_row_data())
    return pd.DataFrame(rows, columns=rs.fields) if rows else pd.DataFrame(columns=rs.fields)


def worker_fetch_fin(args):
    worker_id, pairs, cache_dir = args
    lg = bs.login()
    if lg.error_code != "0":
        return {"worker": worker_id, "error": lg.error_msg, "count": 0}
    done = 0
    try:
        for code, y in pairs:
            out_path = os.path.join(cache_dir, f"{code}_{y}.json")
            if os.path.exists(out_path):
                done += 1
                continue
            p_df = bs_to_df(bs.query_profit_data(code=code, year=y, quarter=4))
            c_df = bs_to_df(bs.query_cash_flow_data(code=code, year=y, quarter=4))
            g_df = bs_to_df(bs.query_growth_data(code=code, year=y, quarter=4))

            def pick(df, col):
                if df.empty or col not in df.columns:
                    return None
                v = df[col].iloc[-1]
                if v in ("", None):
                    return None
                try:
                    return float(v)
                except Exception:
                    return None

            rec = {
                "code": code,
                "year": y,
                "net_profit": pick(p_df, "netProfit"),
                "revenue": pick(p_df, "MBRevenue"),
                "roe": pick(p_df, "roeAvg"),
                "cfo_to_np": pick(c_df, "CFOToNP"),
                "yoy_ni": pick(g_df, "YOYNI"),
                "yoy_asset": pick(g_df, "YOYAsset"),
            }
            with open(out_path, "w", encoding="utf-8") as f:
                json.dump(rec, f, ensure_ascii=False)
            done += 1
            if done % 20 == 0:
                print(f"  [Fin Worker {worker_id}] {done}/{len(pairs)} done", flush=True)
    finally:
        bs.logout()
    return {"worker": worker_id, "error": None, "count": done}


def main():
    t0 = time.time()
    members_path = os.path.join(OLD_CACHE, "hs300_members_2012_2024.json")
    if not os.path.exists(members_path):
        members_path = os.path.join(CACHE_FAST, "hs300_members_2012_2024.json")
    with open(members_path, "r", encoding="utf-8") as f:
        members = json.load(f)

    stock_dir = os.path.join(CACHE_FAST, "stocks")
    stock_cache = {}
    for fname in os.listdir(stock_dir):
        if fname.endswith(".json"):
            with open(os.path.join(stock_dir, fname), "r", encoding="utf-8") as f:
                sd = json.load(f)
                stock_cache[sd["code"]] = sd

    # Build year-by-year ranked lists (2015..2024 — 10 full recent years, top 25 high-DY stocks per year!)
    years_to_build = list(range(2015, 2025))
    year_top_rows = {}
    fin_pairs = set()

    for form_year in years_to_build:
        hold_year = form_year + 1
        prev_ym = f"{form_year}-12"
        end_ym = f"{hold_year}-12"

        rows = []
        for rec in members[str(form_year)]:
            code = rec["code"]
            name = rec["name"]
            sd = stock_cache.get(code)
            if not sd:
                continue
            m_adj = sd["monthly_adj"]
            base_v = m_adj.get(prev_ym) or m_adj.get(f"{form_year}-11")
            # find last available month in hold_year
            end_v = None
            for m in range(12, 0, -1):
                v = m_adj.get(f"{hold_year}-{m:02d}")
                if v and v > 0:
                    end_v = v
                    break
            if not base_v or not end_v:
                continue
            next_ret = (end_v / base_v - 1.0) * 100.0
            if next_ret < -98 or next_ret > 1500:
                continue

            ye = sd["yearend"].get(str(form_year), {})
            unadj = ye.get("unadj_close")
            cash_div = ye.get("cash_div", 0.0) or 0.0
            pe_ttm = ye.get("pe_ttm")
            pb_mrq = ye.get("pb_mrq")
            dy = (cash_div / unadj) * 100.0 if (unadj and unadj > 0) else 0.0

            rows.append({
                "code": code,
                "ticker": code.replace("sh.", "").replace("sz.", ""),
                "name": name,
                "form_year": form_year,
                "hold_year": hold_year,
                "unadj_close": round(float(unadj), 2) if unadj else None,
                "cash_div": round(float(cash_div), 3),
                "dy_pct": round(float(dy), 2),
                "pe_ttm": round(float(pe_ttm), 2) if (pe_ttm is not None and not np.isnan(pe_ttm)) else None,
                "pb_mrq": round(float(pb_mrq), 2) if (pb_mrq is not None and not np.isnan(pb_mrq)) else None,
                "next_yr_ret_pct": round(float(next_ret), 2),
            })

        rows.sort(key=lambda r: r["dy_pct"], reverse=True)
        top25 = rows[:25]
        # Rank within year
        for i, r in enumerate(top25, 1):
            r["dy_rank"] = i
            r["is_dogs_top10"] = i <= 10
            # Fetch formation year and previous year fundamentals
            fin_pairs.add((r["code"], form_year))
            fin_pairs.add((r["code"], form_year - 1))

        year_top_rows[str(form_year)] = top25

    pending = sorted(p for p in fin_pairs if not os.path.exists(os.path.join(FIN_CACHE_DIR, f"{p[0]}_{p[1]}.json")))
    print(f"Dashboard fundamentals needed: {len(fin_pairs)} total, {len(pending)} pending ...", flush=True)
    if pending:
        n_workers = 4
        chunks = [pending[i::n_workers] for i in range(n_workers)]
        worker_args = [(i, chunks[i], FIN_CACHE_DIR) for i in range(n_workers) if chunks[i]]
        with Pool(processes=len(worker_args)) as pool:
            res = pool.map(worker_fetch_fin, worker_args)
        print(f"Fin fetch done ({time.time()-t0:.1f}s): {res}", flush=True)

    # Merge fundamentals into rows
    for y_str, rows in year_top_rows.items():
        y = int(y_str)
        for r in rows:
            cur_p = os.path.join(FIN_CACHE_DIR, f"{r['code']}_{y}.json")
            prev_p = os.path.join(FIN_CACHE_DIR, f"{r['code']}_{y - 1}.json")
            cur_f = json.load(open(cur_p, encoding="utf-8")) if os.path.exists(cur_p) else {}
            prev_f = json.load(open(prev_p, encoding="utf-8")) if os.path.exists(prev_p) else {}

            r["revenue_yi"] = round(cur_f["revenue"] / 1e8, 2) if cur_f.get("revenue") is not None else None
            r["net_profit_yi"] = round(cur_f["net_profit"] / 1e8, 2) if cur_f.get("net_profit") is not None else None
            r["roe_pct"] = round(cur_f["roe"] * 100.0, 2) if cur_f.get("roe") is not None else None
            r["cfo_to_np"] = round(cur_f["cfo_to_np"], 2) if cur_f.get("cfo_to_np") is not None else None
            r["yoy_ni_pct"] = round(cur_f["yoy_ni"] * 100.0, 2) if cur_f.get("yoy_ni") is not None else None

            r["prev_net_profit_yi"] = round(prev_f["net_profit"] / 1e8, 2) if prev_f.get("net_profit") is not None else None
            r["prev_cfo_to_np"] = round(prev_f["cfo_to_np"], 2) if prev_f.get("cfo_to_np") is not None else None
            r["prev_yoy_ni_pct"] = round(prev_f["yoy_ni"] * 100.0, 2) if prev_f.get("yoy_ni") is not None else None

    payload = {
        "meta": {
            "title": "沪深 300 历史高股息财报整理与异常标红看板（2015–2024）",
            "source": "Baostock 历年真实沪深 300 成分股、后复权收益及公开年报（Q4）财务字段",
            "years": [str(y) for y in years_to_build],
            "default_year": "2020",
            "compliance_notice": "历史数据回溯演示 · 不构成任何投资建议 · 工具仅作财务整理",
        },
        "by_year": year_top_rows,
    }

    json_path = os.path.join(DASH_DIR, "dashboard_data.json")
    js_path = os.path.join(DASH_DIR, "dashboard_data.js")
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    with open(js_path, "w", encoding="utf-8") as f:
        f.write("window.__DASHBOARD_DATA__ = ")
        json.dump(payload, f, ensure_ascii=False)
        f.write(";\n")

    print(f"Saved dashboard dataset ({len(years_to_build)} years x Top 25 stocks) to {json_path} and {js_path} [{time.time()-t0:.1f}s]", flush=True)


if __name__ == "__main__":
    main()
