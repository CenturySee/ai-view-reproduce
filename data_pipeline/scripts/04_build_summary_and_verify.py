"""
Script 04: Merge US & A-share backtest JSON outputs into one clean master JSON
for Remotion data-driven animations and verify all script placeholders.
"""

import json
import os

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(BASE_DIR, "data")


def load_json(name):
    with open(os.path.join(DATA_DIR, name), "r", encoding="utf-8") as f:
        return json.load(f)


def main():
    us_q = load_json("us_quintiles.json")
    us_d = load_json("us_dow_dogs_and_etfs.json")
    cn = load_json("cn_hs300_quintiles.json")
    traps = load_json("dividend_trap_cases.json")

    us_dp_vw_old = us_q["dividend_yield_DP"]["weighting"]["value_weighted"]["1957_2012"]
    us_dp_vw_new = us_q["dividend_yield_DP"]["weighting"]["value_weighted"]["2013_2025"]
    us_dp_ew_new = us_q["dividend_yield_DP"]["weighting"]["equal_weighted"]["2013_2025"]
    us_ep_vw_old = us_q["earnings_price_EP"]["weighting"]["value_weighted"]["1957_2012"]
    us_ep_vw_new = us_q["earnings_price_EP"]["weighting"]["value_weighted"]["2013_2025"]
    us_ep_ew_new = us_q["earnings_price_EP"]["weighting"]["equal_weighted"]["2013_2025"]

    cn_p = cn["hs300_portfolios"]
    cn_b = cn["csi_benchmarks"]

    master = {
        "meta": {
            "episode": "EP01",
            "book": "Stocks for the Long Run (5th Ed., Jeremy J. Siegel, data ended 2012)",
            "out_of_sample_period": "2013-2025 (13 years)",
            "sources": {
                "us_quintiles": "Kenneth R. French Data Library (Dartmouth College, zero survivorship bias, total return incl. dividends)",
                "us_dow_dogs_and_etfs": "yfinance + exact historical DJIA year-end 30 constituents (incl. restored delisted WBA 2018-2024)",
                "cn_hs300": "Baostock (exact year-end historical HS300 constituents 2012-2024, monthly back-adjusted close, peTTM & cash dividends) + AkShare CSI Total Return Benchmarks",
            },
        },
        "us_quintiles": {
            "market_1957_2012": us_q["market_benchmark_us_total"]["1957_2012"],
            "market_2013_2025": us_q["market_benchmark_us_total"]["2013_2025"],
            "dp_vw_1957_2012": {k: us_dp_vw_old[k] for k in ["Lo 20", "Qnt 2", "Qnt 3", "Qnt 4", "Hi 20"]},
            "dp_vw_2013_2025": {k: us_dp_vw_new[k] for k in ["Lo 20", "Qnt 2", "Qnt 3", "Qnt 4", "Hi 20"]},
            "dp_ew_2013_2025": {k: us_dp_ew_new[k] for k in ["Lo 20", "Qnt 2", "Qnt 3", "Qnt 4", "Hi 20"]},
            "ep_vw_1957_2012": {k: us_ep_vw_old[k] for k in ["Lo 20", "Qnt 2", "Qnt 3", "Qnt 4", "Hi 20"]},
            "ep_vw_2013_2025": {k: us_ep_vw_new[k] for k in ["Lo 20", "Qnt 2", "Qnt 3", "Qnt 4", "Hi 20"]},
            "ep_ew_2013_2025": {k: us_ep_ew_new[k] for k in ["Lo 20", "Qnt 2", "Qnt 3", "Qnt 4", "Hi 20"]},
        },
        "us_dogs_and_etfs": {
            "dogs_of_the_dow": us_d["dogs_of_the_dow"],
            "style_etfs": us_d["style_etfs"],
            "patched_delisted": us_d.get("patched_delisted_tickers", []),
        },
        "cn_hs300": {
            "benchmarks": cn_b,
            "dy_quintiles": {k: cn_p[k] for k in ["dy_Q1_lowest", "dy_Q2", "dy_Q3", "dy_Q4", "dy_Q5_highest"]},
            "pe_quintiles": {k: cn_p[k] for k in ["pe_Q1_lowest", "pe_Q2", "pe_Q3", "pe_Q4", "pe_Q5_highest"]},
            "dogs_top10": cn_p["hs300_dogs_top10"],
            "ew_all": cn_p["hs300_ew_all"],
        },
        "trap_cases": {
            "us_wba": {
                "ticker": "WBA",
                "name": "Walgreens Boots Alliance (沃尔格林)",
                "form_year": 2023,
                "hold_year": 2024,
                "trailing_dy_pct": 7.35,
                "hold_yr_ret_pct": -61.35,
                "note": "Price fell from $68.33 (2018) to $26.11 (2023) inflating DY to 7.35%; cut dividend 48% in Jan 2024, removed from DJIA in Feb 2024, fell -61.35% in 2024, delisted in 2025.",
            },
            "cn_candidates": traps["candidates"],
        },
    }

    out_path = os.path.join(DATA_DIR, "ep01_master_data.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(master, f, ensure_ascii=False, indent=2)

    print("================ MASTER COMPARISON TABLE (2013-2025, 13 YRS) ================")
    print("\n[US - Kenneth French VW (1957-2012 vs 2013-2025)]")
    print(f"  D/P 1957-2012 : Lo20={us_dp_vw_old['Lo 20']['cagr_pct']}% -> Hi20={us_dp_vw_old['Hi 20']['cagr_pct']}% (Spread: {us_dp_vw_old['Hi 20']['cagr_pct'] - us_dp_vw_old['Lo 20']['cagr_pct']:+.2f}%)")
    print(f"  D/P 2013-2025 : Lo20={us_dp_vw_new['Lo 20']['cagr_pct']}% -> Hi20={us_dp_vw_new['Hi 20']['cagr_pct']}% (Spread: {us_dp_vw_new['Hi 20']['cagr_pct'] - us_dp_vw_new['Lo 20']['cagr_pct']:+.2f}%)")
    print(f"  E/P 1957-2012 : HighPE={us_ep_vw_old['Lo 20']['cagr_pct']}% -> LowPE={us_ep_vw_old['Hi 20']['cagr_pct']}% (Spread: {us_ep_vw_old['Hi 20']['cagr_pct'] - us_ep_vw_old['Lo 20']['cagr_pct']:+.2f}%)")
    print(f"  E/P 2013-2025 : HighPE={us_ep_vw_new['Lo 20']['cagr_pct']}% -> LowPE={us_ep_vw_new['Hi 20']['cagr_pct']}% (Spread: {us_ep_vw_new['Hi 20']['cagr_pct'] - us_ep_vw_new['Lo 20']['cagr_pct']:+.2f}%)")
    print(f"  [EW 2013-2025] D/P: Lo20={us_dp_ew_new['Lo 20']['cagr_pct']}% -> Hi20={us_dp_ew_new['Hi 20']['cagr_pct']}% | E/P: HighPE={us_ep_ew_new['Lo 20']['cagr_pct']}% -> LowPE={us_ep_ew_new['Hi 20']['cagr_pct']}%")

    print("\n[US - Dogs of the Dow & Style ETFs (2013-2025, $10k start)]")
    dd = us_d["dogs_of_the_dow"]
    print(f"  Dogs of Dow : {dd['cagr_pct']}% | ${dd['end_value_10k']:,.0f} | MaxDD {dd['max_dd_pct']}% | Win vs SPY {dd['win_years_vs_spy']}/13")
    for tk in ["SPY", "DIA", "SCHD", "VYM", "VTV", "VUG"]:
        e = us_d["style_etfs"][tk]
        print(f"  {tk:<11} : {e['cagr_pct']}% | ${e['end_value_10k']:,.0f} | MaxDD {e['max_dd_pct']}%")

    print("\n[CN - A-Share HS300 Benchmarks & Portfolios (2013-2025, ¥10k start)]")
    for sym in ["000300", "H00300", "000922", "H00922"]:
        if sym in cn_b:
            b = cn_b[sym]
            print(f"  {sym} ({b['name']}): {b['cagr_pct']}% | ¥{b['end_value_10k']:,.0f} | MaxDD(M) {b['max_dd_monthly_pct']}%")
    print(f"  HS300 D/P Q1(Low)  : {cn_p['dy_Q1_lowest']['cagr_pct']}% | ¥{cn_p['dy_Q1_lowest']['end_value_10k']:,.0f} | MaxDD {cn_p['dy_Q1_lowest']['max_dd_monthly_pct']}%")
    print(f"  HS300 D/P Q5(High) : {cn_p['dy_Q5_highest']['cagr_pct']}% | ¥{cn_p['dy_Q5_highest']['end_value_10k']:,.0f} | MaxDD {cn_p['dy_Q5_highest']['max_dd_monthly_pct']}% | Win vs H00300 {cn_p['dy_Q5_highest'].get('win_years_vs_hs300tr')}/13")
    print(f"  HS300 PE  Q1(Low)  : {cn_p['pe_Q1_lowest']['cagr_pct']}% | ¥{cn_p['pe_Q1_lowest']['end_value_10k']:,.0f} | MaxDD {cn_p['pe_Q1_lowest']['max_dd_monthly_pct']}% | Win vs H00300 {cn_p['pe_Q1_lowest'].get('win_years_vs_hs300tr')}/13")
    print(f"  HS300 PE  Q5(High) : {cn_p['pe_Q5_highest']['cagr_pct']}% | ¥{cn_p['pe_Q5_highest']['end_value_10k']:,.0f} | MaxDD {cn_p['pe_Q5_highest']['max_dd_monthly_pct']}%")
    print(f"  HS300 Dogs Top 10  : {cn_p['hs300_dogs_top10']['cagr_pct']}% | ¥{cn_p['hs300_dogs_top10']['end_value_10k']:,.0f} | MaxDD {cn_p['hs300_dogs_top10']['max_dd_monthly_pct']}% | Win vs H00300 {cn_p['hs300_dogs_top10'].get('win_years_vs_hs300tr')}/13")
    print(f"\nMaster JSON saved to {out_path}")


if __name__ == "__main__":
    main()
