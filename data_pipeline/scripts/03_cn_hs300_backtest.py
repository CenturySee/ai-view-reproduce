"""
Script 03 (Fast Parallel Edition): Zero-survivorship-bias A-share HS300 2013-2025 backtest
- Uses Baostock `query_hs300_stocks(date=YYYY-12-31)` for exact historical constituents at each year-end (2012..2024).
- Uses 8 parallel Baostock worker processes:
  - Monthly back-adjusted prices (`frequency="m"`, `adjustflag="1"`) for exact total return (dividends reinvested) & monthly Max Drawdown (matching Kenneth French monthly MDD convention).
  - Year-end 15-day daily window (`YYYY-12-15..YYYY-12-31`, `adjustflag="3"`) for exact year-end unadjusted close, `peTTM`, and `pbMRQ`.
  - Exact annual cash dividend (`query_dividend_data(..., yearType="operate")`) for trailing 12-month cash dividend yield.
- Uses AkShare for official CSI Total Return benchmarks: H00300 (沪深300全收益), H00922 (中证红利全收益), 000300 (沪深300价格指数).
- Extracts real historical "High Dividend Trap" cases with official Baostock annual profit/cashflow/growth fundamentals.
"""

import json
import os
import time
from multiprocessing import Pool
import numpy as np
import pandas as pd
import baostock as bs
import akshare as ak

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE_DIR = os.path.join(BASE_DIR, "data", "cache_cn_fast")
OLD_CACHE = os.path.join(BASE_DIR, "data", "cache_cn")
OUT_DIR = os.path.join(BASE_DIR, "data")
os.makedirs(CACHE_DIR, exist_ok=True)
os.makedirs(OUT_DIR, exist_ok=True)


def bs_to_df(rs):
    rows = []
    while rs.error_code == "0" and rs.next():
        rows.append(rs.get_row_data())
    return pd.DataFrame(rows, columns=rs.fields) if rows else pd.DataFrame(columns=rs.fields)


def worker_fetch_chunk(args):
    """Worker process with its own Baostock login session."""
    worker_id, stock_tasks, stock_cache_dir = args
    lg = bs.login()
    if lg.error_code != "0":
        return {"worker": worker_id, "error": lg.error_msg, "count": 0}

    done = 0
    try:
        for code, form_years in stock_tasks:
            out_path = os.path.join(stock_cache_dir, f"{code}.json")
            if os.path.exists(out_path):
                done += 1
                continue

            # 1. Monthly back-adjusted close (2012-12 to 2025-12)
            df_m = bs_to_df(
                bs.query_history_k_data_plus(
                    code, "date,close",
                    start_date="2012-12-01", end_date="2025-12-31",
                    frequency="m", adjustflag="1"
                )
            )
            monthly_adj = {}
            if not df_m.empty:
                for _, r in df_m.iterrows():
                    try:
                        v = float(r["close"])
                        if v > 0:
                            monthly_adj[r["date"][:7]] = v  # YYYY-MM -> back-adj close
                    except Exception:
                        pass

            # 2. For each formation year this stock was in HS300, get year-end unadj close, peTTM, pbMRQ, and cash dividend
            yearend = {}
            for y in form_years:
                df_ye = bs_to_df(
                    bs.query_history_k_data_plus(
                        code, "date,close,peTTM,pbMRQ",
                        start_date=f"{y}-12-10", end_date=f"{y}-12-31",
                        frequency="d", adjustflag="3"
                    )
                )
                unadj_close = None
                pe_ttm = None
                pb_mrq = None
                if not df_ye.empty:
                    # Take last non-empty row
                    for idx_r in range(len(df_ye) - 1, -1, -1):
                        row = df_ye.iloc[idx_r]
                        try:
                            c_val = float(row["close"])
                            if c_val > 0:
                                unadj_close = c_val
                                pe_ttm = float(row["peTTM"]) if row["peTTM"] not in ("", None) else None
                                pb_mrq = float(row["pbMRQ"]) if row["pbMRQ"] not in ("", None) else None
                                break
                        except Exception:
                            continue

                # Cash dividend paid in calendar year y
                df_div = bs_to_df(bs.query_dividend_data(code=code, year=str(y), yearType="operate"))
                cash_div = 0.0
                if not df_div.empty and "dividCashPsBeforeTax" in df_div.columns:
                    vals = pd.to_numeric(df_div["dividCashPsBeforeTax"], errors="coerce").dropna()
                    cash_div = float(vals.sum())

                yearend[str(y)] = {
                    "unadj_close": unadj_close,
                    "pe_ttm": pe_ttm,
                    "pb_mrq": pb_mrq,
                    "cash_div": round(cash_div, 6),
                }

            rec = {"code": code, "monthly_adj": monthly_adj, "yearend": yearend}
            with open(out_path, "w", encoding="utf-8") as f:
                json.dump(rec, f, ensure_ascii=False)
            done += 1
            if done % 25 == 0:
                print(f"  [Worker {worker_id}] {done}/{len(stock_tasks)} stocks done", flush=True)
    finally:
        bs.logout()
    return {"worker": worker_id, "error": None, "count": done}


def get_historical_hs300():
    # Reuse already cached hs300_members_2012_2024.json if present
    for path in [
        os.path.join(OLD_CACHE, "hs300_members_2012_2024.json"),
        os.path.join(CACHE_DIR, "hs300_members_2012_2024.json"),
    ]:
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)

    lg = bs.login()
    assert lg.error_code == "0"
    members = {}
    try:
        for y in range(2012, 2025):
            df = bs_to_df(bs.query_hs300_stocks(date=f"{y}-12-31"))
            if df.empty:
                df = bs_to_df(bs.query_hs300_stocks(date=f"{y}-12-25"))
            members[str(y)] = [{"code": r["code"], "name": r["code_name"]} for _, r in df.iterrows()]
    finally:
        bs.logout()
    with open(os.path.join(CACHE_DIR, "hs300_members_2012_2024.json"), "w", encoding="utf-8") as f:
        json.dump(members, f, ensure_ascii=False, indent=2)
    return members


def fetch_akshare_benchmarks():
    cache_path = os.path.join(CACHE_DIR, "csi_benchmarks.json")
    if os.path.exists(cache_path):
        with open(cache_path, "r", encoding="utf-8") as f:
            return json.load(f)

    results = {}
    targets = [
        ("H00300", "沪深300全收益"),
        ("H00922", "中证红利全收益"),
        ("000300", "沪深300价格指数"),
        ("000922", "中证红利价格指数"),
    ]
    for sym, label in targets:
        try:
            df = ak.index_hist_csindex(symbol=sym, start_date="20121201", end_date="20251231")
            date_col = [c for c in df.columns if "日期" in c][0]
            close_col = [c for c in df.columns if "收盘" in c][0]
            df = df[[date_col, close_col]].copy()
            df.columns = ["date", "close"]
            df["date"] = pd.to_datetime(df["date"])
            df["close"] = pd.to_numeric(df["close"], errors="coerce")
            df = df.dropna().sort_values("date").set_index("date")

            base = float(df[df.index.year == 2012]["close"].iloc[-1])
            sub = df[(df.index.year >= 2013) & (df.index.year <= 2025)]["close"]
            curve_d = pd.concat([pd.Series([1.0], index=[pd.Timestamp("2012-12-31")]), sub / base])
            # Also monthly curve for apples-to-apples monthly MDD
            m_end = sub.resample("ME").last().dropna()
            curve_m = pd.concat([pd.Series([1.0], index=[pd.Timestamp("2012-12-31")]), m_end / base])

            y_rets = {}
            prev = base
            for y in range(2013, 2026):
                y_sub = df[df.index.year == y]["close"]
                if y_sub.empty:
                    continue
                end_v = float(y_sub.iloc[-1])
                y_rets[y] = (end_v / prev - 1.0) * 100.0
                prev = end_v

            n = len(y_rets)
            total_factor = float(curve_d.iloc[-1] / curve_d.iloc[0])
            cagr = (total_factor ** (1.0 / n) - 1.0) * 100.0
            max_dd_daily = float((curve_d / curve_d.cummax() - 1.0).min() * 100.0)
            max_dd_monthly = float((curve_m / curve_m.cummax() - 1.0).min() * 100.0)
            end_curve = {}
            v = 10000.0
            for y in sorted(y_rets.keys()):
                v *= (1.0 + y_rets[y] / 100.0)
                end_curve[str(y)] = round(v, 2)

            results[sym] = {
                "name": label,
                "years": n,
                "cagr_pct": round(cagr, 2),
                "end_value_10k": round(10000.0 * total_factor, 2),
                "max_dd_monthly_pct": round(max_dd_monthly, 2),
                "max_dd_daily_pct": round(max_dd_daily, 2),
                "yearly_return_pct": {str(k): round(val, 2) for k, val in y_rets.items()},
                "yearly_curve_10k": end_curve,
            }
            print(f"  [CSI] {sym} ({label}): CAGR={results[sym]['cagr_pct']}%, MaxDD(M)={results[sym]['max_dd_monthly_pct']}%", flush=True)
        except Exception as e:
            print(f"  [WARN] Failed to fetch CSI {sym}: {e}", flush=True)

    with open(cache_path, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)
    return results


def summarize_monthly_portfolio(monthly_nav_parts, yearly_rets, benchmark_yearly_rets=None, start_val=10000.0):
    nav = pd.concat([pd.Series([1.0], index=["2012-12"])] + monthly_nav_parts)
    n = len(yearly_rets)
    total_factor = float(nav.iloc[-1] / nav.iloc[0])
    cagr = (total_factor ** (1.0 / n) - 1.0) * 100.0
    max_dd = float((nav / nav.cummax() - 1.0).min() * 100.0)
    rets_s = pd.Series(list(yearly_rets.values())) / 100.0
    ann_vol = float(rets_s.std(ddof=1) * 100.0) if n > 1 else 0.0
    end_curve = {}
    v = start_val
    for y in sorted(yearly_rets.keys()):
        v *= (1.0 + yearly_rets[y] / 100.0)
        end_curve[str(y)] = round(v, 2)
    out = {
        "years": n,
        "cagr_pct": round(cagr, 2),
        "end_value_10k": round(start_val * total_factor, 2),
        "ann_vol_pct": round(ann_vol, 2),
        "max_dd_monthly_pct": round(max_dd, 2),
        "yearly_return_pct": {str(k): round(val, 2) for k, val in yearly_rets.items()},
        "yearly_curve_10k": end_curve,
    }
    if benchmark_yearly_rets:
        wins = sum(1 for y in yearly_rets if str(y) in benchmark_yearly_rets and yearly_rets[y] > benchmark_yearly_rets[str(y)])
        out["win_years_vs_hs300tr"] = wins
    return out


def fetch_trap_fundamentals(candidates):
    lg = bs.login()
    assert lg.error_code == "0"
    enriched = []
    try:
        for cand in candidates:
            code = cand["code"]
            form_y = cand["form_year"]
            hold_y = cand["hold_year"]
            fin = {}
            for y in [form_y - 1, form_y, hold_y]:
                p_df = bs_to_df(bs.query_profit_data(code=code, year=y, quarter=4))
                c_df = bs_to_df(bs.query_cash_flow_data(code=code, year=y, quarter=4))
                g_df = bs_to_df(bs.query_growth_data(code=code, year=y, quarter=4))
                fin[str(y)] = {
                    "netProfit": p_df["netProfit"].iloc[-1] if not p_df.empty and "netProfit" in p_df.columns else None,
                    "MBRevenue": p_df["MBRevenue"].iloc[-1] if not p_df.empty and "MBRevenue" in p_df.columns else None,
                    "roeAvg": p_df["roeAvg"].iloc[-1] if not p_df.empty and "roeAvg" in p_df.columns else None,
                    "CFOToNP": c_df["CFOToNP"].iloc[-1] if not c_df.empty and "CFOToNP" in c_df.columns else None,
                    "YOYNI": g_df["YOYNI"].iloc[-1] if not g_df.empty and "YOYNI" in g_df.columns else None,
                }
            cand_copy = dict(cand)
            cand_copy["annual_fundamentals"] = fin
            enriched.append(cand_copy)
    finally:
        bs.logout()
    return enriched


def main():
    t0 = time.time()
    members = get_historical_hs300()
    # Map each unique stock to the list of formation years it was in HS300
    stock_years = {}
    for y_str, lst in members.items():
        y = int(y_str)
        for rec in lst:
            stock_years.setdefault(rec["code"], []).append(y)

    all_tasks = sorted((c, sorted(ys)) for c, ys in stock_years.items())
    print(f"Total unique HS300 stocks (2012-2024): {len(all_tasks)}", flush=True)

    stock_cache_dir = os.path.join(CACHE_DIR, "stocks")
    os.makedirs(stock_cache_dir, exist_ok=True)

    # Filter uncached tasks so all workers split remaining work evenly (Baostock allows ~4 concurrent connections)
    pending_tasks = [t for t in all_tasks if not os.path.exists(os.path.join(stock_cache_dir, f"{t[0]}.json"))]
    print(f"Already cached: {len(all_tasks) - len(pending_tasks)}/{len(all_tasks)}, remaining: {len(pending_tasks)}", flush=True)
    if pending_tasks:
        n_workers = 4
        chunks = [pending_tasks[i::n_workers] for i in range(n_workers)]
        worker_args = [(i, chunks[i], stock_cache_dir) for i in range(n_workers) if chunks[i]]

        print(f"Fetching remaining stocks across {len(worker_args)} parallel Baostock workers ...", flush=True)
        with Pool(processes=len(worker_args)) as pool:
            res = pool.map(worker_fetch_chunk, worker_args)
        print(f"Worker results ({time.time()-t0:.1f}s): {res}", flush=True)

    # Load all stock caches
    stock_data = {}
    for code, _ in all_tasks:
        p = os.path.join(stock_cache_dir, f"{code}.json")
        if os.path.exists(p):
            with open(p, "r", encoding="utf-8") as f:
                stock_data[code] = json.load(f)

    # Sanity check ICBC & Moutai 2023 DY
    for tc, tn in [("sh.601398", "工商银行"), ("sh.600519", "贵州茅台")]:
        ye = stock_data.get(tc, {}).get("yearend", {}).get("2023", {})
        c_div = ye.get("cash_div", 0.0)
        c_px = ye.get("unadj_close")
        dy = c_div / c_px * 100.0 if c_px else 0.0
        print(f"[DY Sanity 2023] {tn} ({tc}): cashDiv={c_div}, unadjClose={c_px}, DY={dy:.2f}%, peTTM={ye.get('pe_ttm')}", flush=True)

    # Fetch CSI official benchmarks via AkShare
    csi_bench = fetch_akshare_benchmarks()
    hs300tr_yearly = csi_bench.get("H00300", {}).get("yearly_return_pct", {})

    portfolios = {
        "dy_Q1_lowest": ([], {}, 1.0),
        "dy_Q2": ([], {}, 1.0),
        "dy_Q3": ([], {}, 1.0),
        "dy_Q4": ([], {}, 1.0),
        "dy_Q5_highest": ([], {}, 1.0),
        "pe_Q1_lowest": ([], {}, 1.0),
        "pe_Q2": ([], {}, 1.0),
        "pe_Q3": ([], {}, 1.0),
        "pe_Q4": ([], {}, 1.0),
        "pe_Q5_highest": ([], {}, 1.0),
        "hs300_dogs_top10": ([], {}, 1.0),
        "hs300_ew_all": ([], {}, 1.0),
    }
    dogs_picks = {}
    trap_candidates = []

    for form_year in range(2012, 2025):
        hold_year = form_year + 1
        hold_months = [f"{hold_year}-{m:02d}" for m in range(1, 13)]
        prev_month = f"{form_year}-12"

        rows = []
        for rec in members[str(form_year)]:
            code = rec["code"]
            name = rec["name"]
            sd = stock_data.get(code)
            if not sd:
                continue
            m_adj = sd["monthly_adj"]
            base_adj = m_adj.get(prev_month)
            if base_adj is None or base_adj <= 0:
                # Fallback to Nov if suspended in Dec
                base_adj = m_adj.get(f"{form_year}-11")
            if base_adj is None or base_adj <= 0:
                continue

            # Build 12-month relative total return series
            m_vals = []
            last_v = base_adj
            has_any = False
            for ym in hold_months:
                v = m_adj.get(ym)
                if v is not None and v > 0:
                    last_v = v
                    has_any = True
                m_vals.append(last_v / base_adj)
            if not has_any:
                continue

            next_yr_ret = (m_vals[-1] - 1.0) * 100.0
            if next_yr_ret < -98.0 or next_yr_ret > 1500.0:
                continue

            ye = sd["yearend"].get(str(form_year), {})
            unadj_px = ye.get("unadj_close")
            cash_div = ye.get("cash_div", 0.0) or 0.0
            pe_ttm = ye.get("pe_ttm")
            dy = (cash_div / unadj_px) * 100.0 if (unadj_px and unadj_px > 0) else 0.0

            rows.append({
                "code": code,
                "name": name,
                "dy": dy,
                "pe_ttm": pe_ttm if (pe_ttm is not None and not np.isnan(pe_ttm)) else np.nan,
                "cash_div": cash_div,
                "unadj_px": unadj_px,
                "next_yr_ret": next_yr_ret,
                "rel_curve": pd.Series(m_vals, index=hold_months),
            })

        sdf = pd.DataFrame(rows)
        print(f"  Hold {hold_year}: valid={len(sdf)}/300, pos_pe={int((sdf['pe_ttm']>0).sum())}, pos_dy={int((sdf['dy']>0).sum())}", flush=True)

        def add_group(key, sub_df):
            parts, yrets, cur_nav = portfolios[key]
            panel = pd.concat([r["rel_curve"].rename(r["code"]) for _, r in sub_df.iterrows()], axis=1)
            ew = panel.mean(axis=1)
            yr_ret = (float(ew.iloc[-1]) - 1.0) * 100.0
            parts.append(ew * cur_nav)
            yrets[hold_year] = yr_ret
            portfolios[key] = (parts, yrets, cur_nav * float(ew.iloc[-1]))

        add_group("hs300_ew_all", sdf)

        # Dividend yield 5 quintiles
        dy_sorted = sdf.sort_values(["dy", "code"], ascending=[True, True]).reset_index(drop=True)
        n_all = len(dy_sorted)
        for q_idx, q_key in enumerate(["dy_Q1_lowest", "dy_Q2", "dy_Q3", "dy_Q4", "dy_Q5_highest"]):
            lo = int(round(q_idx * n_all / 5))
            hi = int(round((q_idx + 1) * n_all / 5))
            add_group(q_key, dy_sorted.iloc[lo:hi])

        # HS300 Dogs Top 10
        dogs_df = sdf.sort_values(["dy", "code"], ascending=[False, True]).head(10)
        add_group("hs300_dogs_top10", dogs_df)
        dogs_picks[str(hold_year)] = [
            {
                "code": r["code"],
                "name": r["name"],
                "trailing_dy_pct": round(float(r["dy"]), 2),
                "pe_ttm": round(float(r["pe_ttm"]), 2) if pd.notna(r["pe_ttm"]) else None,
                "hold_yr_ret_pct": round(float(r["next_yr_ret"]), 2),
            }
            for _, r in dogs_df.iterrows()
        ]

        # Collect real historical dividend trap candidates from Dogs Top 10 (2015..2024)
        if 2015 <= hold_year <= 2024:
            for _, r in dogs_df.iterrows():
                if r["dy"] >= 5.0 and r["next_yr_ret"] <= -20.0:
                    trap_candidates.append({
                        "code": r["code"],
                        "name": r["name"],
                        "form_year": form_year,
                        "hold_year": hold_year,
                        "trailing_dy_pct": round(float(r["dy"]), 2),
                        "pe_ttm": round(float(r["pe_ttm"]), 2) if pd.notna(r["pe_ttm"]) else None,
                        "hold_yr_ret_pct": round(float(r["next_yr_ret"]), 2),
                    })

        # PE-TTM 5 quintiles (positive PE only)
        pe_pos = sdf[sdf["pe_ttm"] > 0].sort_values(["pe_ttm", "code"], ascending=[True, True]).reset_index(drop=True)
        n_pe = len(pe_pos)
        for q_idx, q_key in enumerate(["pe_Q1_lowest", "pe_Q2", "pe_Q3", "pe_Q4", "pe_Q5_highest"]):
            lo = int(round(q_idx * n_pe / 5))
            hi = int(round((q_idx + 1) * n_pe / 5))
            add_group(q_key, pe_pos.iloc[lo:hi])

    summary = {k: summarize_monthly_portfolio(parts, yrets, hs300tr_yearly) for k, (parts, yrets, _) in portfolios.items()}
    trap_candidates.sort(key=lambda x: x["hold_yr_ret_pct"])
    traps_path = os.path.join(OUT_DIR, "dividend_trap_cases.json")
    if os.path.exists(traps_path):
        with open(traps_path, "r", encoding="utf-8") as f:
            enriched_traps = json.load(f).get("candidates", [])
    else:
        enriched_traps = fetch_trap_fundamentals(trap_candidates[:10])
        with open(traps_path, "w", encoding="utf-8") as f:
            json.dump({"candidates": enriched_traps}, f, ensure_ascii=False, indent=2)

    output = {
        "period": "2013-2025",
        "source": "Baostock (historical HS300 constituents, monthly back-adjusted close, year-end peTTM & cash dividends) + AkShare CSI Total Return Benchmarks",
        "csi_benchmarks": csi_bench,
        "hs300_portfolios": summary,
        "hs300_dogs_annual_picks": dogs_picks,
    }
    out_path = os.path.join(OUT_DIR, "cn_hs300_quintiles.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    print(f"\n================ A-SHARE HS300 SUMMARY (2013-2025) [{time.time()-t0:.1f}s] ================", flush=True)
    for sym in ["H00300", "H00922", "000300", "000922"]:
        if sym in csi_bench:
            b = csi_bench[sym]
            print(f"  Benchmark {sym} ({b['name']}): CAGR={b['cagr_pct']}% | 10k->{b['end_value_10k']} | MaxDD(M)={b['max_dd_monthly_pct']}%", flush=True)
    print("\n  Dividend Yield 5 Quintiles (Equal-Weighted):", flush=True)
    for k in ["dy_Q1_lowest", "dy_Q2", "dy_Q3", "dy_Q4", "dy_Q5_highest"]:
        s = summary[k]
        print(f"    {k:<16}: CAGR={s['cagr_pct']}% | 10k->{s['end_value_10k']} | MaxDD(M)={s['max_dd_monthly_pct']}% | Win vs H00300: {s.get('win_years_vs_hs300tr')}/13", flush=True)
    print("\n  PE-TTM 5 Quintiles (Equal-Weighted, PE > 0):", flush=True)
    for k in ["pe_Q1_lowest", "pe_Q2", "pe_Q3", "pe_Q4", "pe_Q5_highest"]:
        s = summary[k]
        print(f"    {k:<16}: CAGR={s['cagr_pct']}% | 10k->{s['end_value_10k']} | MaxDD(M)={s['max_dd_monthly_pct']}% | Win vs H00300: {s.get('win_years_vs_hs300tr')}/13", flush=True)
    print("\n  Dogs & EW All:", flush=True)
    for k in ["hs300_dogs_top10", "hs300_ew_all"]:
        s = summary[k]
        print(f"    {k:<16}: CAGR={s['cagr_pct']}% | 10k->{s['end_value_10k']} | MaxDD(M)={s['max_dd_monthly_pct']}% | Win vs H00300: {s.get('win_years_vs_hs300tr')}/13", flush=True)
    print(f"\n  Dividend-trap candidates found: {len(trap_candidates)}; top {len(enriched_traps)} saved to {traps_path}", flush=True)


if __name__ == "__main__":
    main()
