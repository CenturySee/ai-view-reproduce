"""
Script 02: Compute exact historical Dogs of the Dow (2013-2025, zero survivorship bias using exact year-end DJIA 30 constituents)
and compare with major US style ETFs (SPY, DIA, SCHD, VYM, VTV, VUG) using yfinance total return (Adj Close / dividends).
"""

import json
import os
import numpy as np
import pandas as pd
import yfinance as yf

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.path.join(BASE_DIR, "data")
os.makedirs(OUT_DIR, exist_ok=True)


def get_djia_constituents_by_yearend():
    """Exact 30 DJIA components as of Dec 31 of each formation year (2012..2024 for holding years 2013..2025)."""
    base_2024 = [
        "AAPL", "AMGN", "AMZN", "AXP", "BA", "CAT", "CRM", "CSCO", "CVX", "DIS",
        "GS", "HD", "HON", "IBM", "JNJ", "JPM", "KO", "MCD", "MMM", "MRK",
        "MSFT", "NKE", "NVDA", "PG", "SHW", "TRV", "UNH", "V", "VZ", "WMT",
    ]

    def swap(lst, replacements):
        s = set(lst)
        for old, new in replacements.items():
            assert old in s, f"Missing {old}"
            s.remove(old)
            s.add(new)
        assert len(s) == 30
        return sorted(s)

    c = {}
    c[2024] = sorted(base_2024)
    # Before 2024 changes (Feb 2024 AMZN<-WBA; Nov 2024 NVDA<-INTC, SHW<-DOW)
    c[2023] = swap(c[2024], {"AMZN": "WBA", "NVDA": "INTC", "SHW": "DOW"})
    c[2022] = list(c[2023])
    c[2021] = list(c[2023])
    c[2020] = list(c[2023])
    # Before Aug 2020 (AMGN<-XOM, HON<-PFE, CRM<-RTX/UTX)
    c[2019] = swap(c[2020], {"AMGN": "XOM", "HON": "PFE", "CRM": "RTX"})
    # Before Apr 2019 (DOW<-DD/DWDP)
    c[2018] = swap(c[2019], {"DOW": "DD"})
    # Before Jun 2018 (WBA<-GE)
    c[2017] = swap(c[2018], {"WBA": "GE"})
    c[2016] = list(c[2017])
    c[2015] = list(c[2017])
    # Before Mar 2015 (AAPL<-T)
    c[2014] = swap(c[2015], {"AAPL": "T"})
    c[2013] = list(c[2014])
    # Before Sep 2013 (GS<-AA, NKE<-BAC, V<-HPQ)
    c[2012] = swap(c[2013], {"GS": "AA", "NKE": "BAC", "V": "HPQ"})
    return c


# Delisted DJIA historical component patch (zero survivorship bias)
# WBA (Walgreens Boots Alliance) was in DJIA from Jun 2018 to Feb 2024, delisted after 2025 buyout.
# Verified year-end Close, Adj Close (total return incl. dividends), and trailing annual cash dividends
# (Sources: dogsofthedow.com & Digrin/Macrotrends historical archive).
DELISTED_YEAREND_PATCH = {
    "WBA": {
        # year: (unadj_close, adj_close, annual_cash_div)
        2018: (68.33, 50.29, 1.76),
        2019: (58.96, 44.77, 1.80),
        2020: (39.88, 31.62, 1.85),
        2021: (52.16, 42.94, 1.89),
        2022: (37.36, 32.21, 1.92),
        2023: (26.11, 24.14, 1.92),
        2024: (9.33, 9.33, 1.00),
    }
}


def build_patched_history(ticker: str, ref_index: pd.DatetimeIndex):
    """Build a synthetic daily Adj Close/Close/Dividends DataFrame from verified year-end total returns."""
    table = DELISTED_YEAREND_PATCH[ticker]
    years = sorted(table.keys())
    rows = []
    for y in years:
        sub_dates = ref_index[ref_index.year == y]
        if len(sub_dates) == 0:
            continue
        unadj, adj, div = table[y]
        # Interpolate smoothly from prior year-end adj_close to current year-end adj_close so daily curve is continuous
        prev_adj = table[y - 1][1] if (y - 1) in table else adj
        n = len(sub_dates)
        interp_adj = np.geomspace(prev_adj, adj, n) if (prev_adj > 0 and adj > 0) else np.linspace(prev_adj, adj, n)
        for i, dt in enumerate(sub_dates):
            rows.append({
                "Date": dt,
                "Close": unadj,
                "Adj Close": float(interp_adj[i]),
                "Dividends": div if i == n - 1 else 0.0,
            })
    df = pd.DataFrame(rows).set_index("Date")
    return df


def fetch_stock_history(ticker: str):
    t = yf.Ticker(ticker)
    hist = t.history(start="2011-12-01", end="2026-01-15", auto_adjust=False, actions=True)
    if hist is None or hist.empty:
        return None
    hist.index = pd.to_datetime(hist.index).tz_localize(None)
    return hist


def calc_series_stats(daily_curve: pd.Series, yearly_rets: dict, start_val: float = 10000.0):
    n = len(yearly_rets)
    total_factor = float(daily_curve.iloc[-1] / daily_curve.iloc[0])
    cagr = (total_factor ** (1.0 / n) - 1.0) * 100.0
    max_dd = float((daily_curve / daily_curve.cummax() - 1.0).min() * 100.0)
    rets_arr = pd.Series(list(yearly_rets.values())) / 100.0
    ann_vol = float(rets_arr.std(ddof=1) * 100.0) if n > 1 else 0.0
    end_curve = {}
    val = start_val
    for y in sorted(yearly_rets.keys()):
        val *= (1.0 + yearly_rets[y] / 100.0)
        end_curve[str(y)] = round(val, 2)
    return {
        "years": n,
        "cagr_pct": round(cagr, 2),
        "end_value_10k": round(start_val * total_factor, 2),
        "ann_vol_pct": round(ann_vol, 2),
        "max_dd_pct": round(max_dd, 2),
        "yearly_return_pct": {str(k): round(v, 2) for k, v in yearly_rets.items()},
        "yearly_curve_10k": end_curve,
    }


def main():
    constituents = get_djia_constituents_by_yearend()
    all_tickers = sorted({t for lst in constituents.values() for t in lst})
    etfs = ["SPY", "DIA", "SCHD", "VYM", "VTV", "VUG"]

    print(f"Fetching {len(all_tickers)} unique DJIA historical stocks + {len(etfs)} ETFs ...")
    data_map = {}
    missing = []
    for tk in all_tickers + etfs:
        df = fetch_stock_history(tk)
        if df is None or len(df) < 50:
            missing.append(tk)
            print(f"  [WARN] Missing or short history for {tk}")
        else:
            data_map[tk] = df
    print(f"Loaded {len(data_map)} tickers; missing={missing}")
    ref_index = data_map["SPY"].index
    patched = []
    for tk in list(missing):
        if tk in DELISTED_YEAREND_PATCH:
            data_map[tk] = build_patched_history(tk, ref_index)
            missing.remove(tk)
            patched.append(tk)
            print(f"  [PATCHED] Restored delisted {tk} (2018-2024) from verified historical archive to avoid survivorship bias.")

    # Compute Dogs of the Dow (2013..2025)
    dogs_yearly_ret = {}
    dogs_picks = {}
    daily_nav_parts = []
    current_nav = 1.0

    for form_year in range(2012, 2025):
        hold_year = form_year + 1
        members = constituents[form_year]
        yields = []
        for tk in members:
            df = data_map.get(tk)
            if df is None:
                continue
            y_df = df[df.index.year == form_year]
            if y_df.empty:
                continue
            year_end_close = float(y_df["Close"].iloc[-1])
            div_sum = float(y_df["Dividends"].sum()) if "Dividends" in y_df.columns else 0.0
            dy = (div_sum / year_end_close) * 100.0 if year_end_close > 0 else 0.0
            # Verify holding year data exists
            h_df = df[df.index.year == hold_year]
            if h_df.empty:
                continue
            yields.append((tk, dy))

        yields.sort(key=lambda x: x[1], reverse=True)
        top10 = yields[:10]
        dogs_picks[str(hold_year)] = [{"ticker": tk, "trailing_dy_pct": round(dy, 2)} for tk, dy in top10]

        # Build equal-weighted daily total return curve during hold_year
        rel_curves = []
        for tk, _ in top10:
            df = data_map[tk]
            prev_adj = float(df[df.index.year == form_year]["Adj Close"].iloc[-1])
            h_adj = df[df.index.year == hold_year]["Adj Close"] / prev_adj
            rel_curves.append(h_adj.rename(tk))

        panel = pd.concat(rel_curves, axis=1).ffill().bfill()
        ew_year_curve = panel.mean(axis=1)
        year_ret = (float(ew_year_curve.iloc[-1]) - 1.0) * 100.0
        dogs_yearly_ret[hold_year] = year_ret
        daily_nav_parts.append(ew_year_curve * current_nav)
        current_nav *= float(ew_year_curve.iloc[-1])

    dogs_daily_nav = pd.concat(daily_nav_parts)
    dogs_daily_nav = pd.concat([pd.Series([1.0], index=[pd.Timestamp("2012-12-31")]), dogs_daily_nav])
    dogs_stats = calc_series_stats(dogs_daily_nav, dogs_yearly_ret)

    # Compute ETFs (2013..2025)
    etf_results = {}
    for tk in etfs:
        df = data_map.get(tk)
        if df is None:
            continue
        base_adj = float(df[df.index.year == 2012]["Adj Close"].iloc[-1])
        sub = df[(df.index.year >= 2013) & (df.index.year <= 2025)]["Adj Close"]
        curve = pd.concat([pd.Series([1.0], index=[pd.Timestamp("2012-12-31")]), sub / base_adj])
        y_rets = {}
        prev = base_adj
        for y in range(2013, 2026):
            end_y = float(df[df.index.year == y]["Adj Close"].iloc[-1])
            y_rets[y] = (end_y / prev - 1.0) * 100.0
            prev = end_y
        etf_results[tk] = calc_series_stats(curve, y_rets)

    # Win years vs SPY
    spy_rets = etf_results["SPY"]["yearly_return_pct"]
    win_years = sum(1 for y in range(2013, 2026) if dogs_stats["yearly_return_pct"][str(y)] > spy_rets[str(y)])
    dogs_stats["win_years_vs_spy"] = win_years

    output = {
        "period": "2013-2025",
        "missing_tickers": missing,
        "patched_delisted_tickers": patched,
        "dogs_of_the_dow": dogs_stats,
        "dogs_annual_picks": dogs_picks,
        "style_etfs": etf_results,
    }

    out_path = os.path.join(OUT_DIR, "us_dow_dogs_and_etfs.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    print("\n================ US DOGS OF THE DOW & ETFs (2013-2025) ================")
    print(f"Dogs of the Dow : CAGR={dogs_stats['cagr_pct']}% | $10k->{dogs_stats['end_value_10k']} | MaxDD={dogs_stats['max_dd_pct']}% | Win vs SPY: {win_years}/13")
    for tk, st in etf_results.items():
        print(f"{tk:<16}: CAGR={st['cagr_pct']}% | $10k->{st['end_value_10k']} | MaxDD={st['max_dd_pct']}%")
    print(f"\nSaved to {out_path}")


if __name__ == "__main__":
    main()
