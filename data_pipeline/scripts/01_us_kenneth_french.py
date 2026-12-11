"""
Script 01: Fetch & analyze US Dividend Yield (D/P) and Earnings/Price (E/P) 5-quintile portfolios
from Kenneth R. French Data Library (Dartmouth College, zero survivorship bias, total return incl. dividends).

Compares:
- Siegel 5th Edition period: 1957-2012
- Out-of-sample period: 2013-2025
"""

import io
import json
import os
import re
import zipfile
import numpy as np
import pandas as pd
import requests

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW_DIR = os.path.join(BASE_DIR, "data", "raw")
OUT_DIR = os.path.join(BASE_DIR, "data")
os.makedirs(RAW_DIR, exist_ok=True)
os.makedirs(OUT_DIR, exist_ok=True)

URLS = {
    "DP": "https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/Portfolios_Formed_on_D-P_CSV.zip",
    "EP": "https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/Portfolios_Formed_on_E-P_CSV.zip",
    "FF": "https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/F-F_Research_Data_Factors_CSV.zip",
}


def download_csv_text(key: str, url: str) -> str:
    local_path = os.path.join(RAW_DIR, f"kf_{key}.csv")
    if os.path.exists(local_path):
        with open(local_path, "r", encoding="utf-8", errors="ignore", newline="") as f:
            return f.read()
    print(f"Downloading {key} from {url} ...")
    resp = requests.get(url, timeout=60)
    resp.raise_for_status()
    with zipfile.ZipFile(io.BytesIO(resp.content)) as z:
        csv_names = [n for n in z.namelist() if n.lower().endswith(".csv")]
        text = z.read(csv_names[0]).decode("utf-8", errors="ignore")
    with open(local_path, "w", encoding="utf-8", newline="") as f:
        f.write(text)
    return text


def parse_kf_sections(text: str):
    """Parse all named tables inside a Kenneth French CSV file."""
    # Older Windows caches may contain doubled carriage returns.
    lines = text.replace("\r\r\n", "\r\n").splitlines()
    sections = []
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        # Look for header line followed by YYYYMM or YYYY data rows
        if "," in line and i + 1 < len(lines):
            next_first = lines[i + 1].split(",")[0].strip()
            if re.match(r"^\d{4}(\d{2})?$", next_first):
                # Capture section title from preceding non-empty lines
                title = ""
                for back in range(1, 5):
                    if i - back >= 0 and lines[i - back].strip():
                        title = lines[i - back].strip()
                        break
                headers = [c.strip() for c in line.split(",")]
                if headers[0] == "":
                    headers[0] = "Date"
                rows = []
                j = i + 1
                while j < len(lines):
                    r = lines[j].strip()
                    if not r:
                        break
                    parts = [p.strip() for p in r.split(",")]
                    if not re.match(r"^\d{4}(\d{2})?$", parts[0]):
                        break
                    rows.append(parts[: len(headers)])
                    j += 1
                df = pd.DataFrame(rows, columns=headers)
                for col in df.columns[1:]:
                    df[col] = pd.to_numeric(df[col], errors="coerce")
                    df.loc[df[col] <= -99.0, col] = np.nan
                sections.append({"title": title, "freq": "monthly" if len(rows[0][0]) == 6 else "annual", "df": df})
                i = j
                continue
        i += 1
    return sections


def compute_stats(annual_pct: pd.Series, monthly_pct: pd.Series | None = None, start_val: float = 10000.0):
    s = annual_pct.dropna() / 100.0
    n = len(s)
    if n == 0:
        return None
    growth = (1.0 + s).cumprod()
    total_factor = float(growth.iloc[-1])
    cagr = (total_factor ** (1.0 / n) - 1.0) * 100.0
    end_val = start_val * total_factor
    ann_vol = float(s.std(ddof=1) * 100.0) if n > 1 else 0.0

    # Max drawdown from monthly if available, else annual
    if monthly_pct is not None and len(monthly_pct.dropna()) > 0:
        ms = monthly_pct.dropna() / 100.0
        m_curve = (1.0 + ms).cumprod()
        m_dd = (m_curve / m_curve.cummax() - 1.0).min() * 100.0
        max_dd = float(m_dd)
    else:
        a_dd = (growth / growth.cummax() - 1.0).min() * 100.0
        max_dd = float(a_dd)

    yearly_curve = {str(idx): round(float(val * start_val), 2) for idx, val in growth.items()}
    yearly_ret = {str(idx): round(float(val * 100.0), 2) for idx, val in s.items()}
    return {
        "years": n,
        "cagr_pct": round(cagr, 2),
        "end_value_10k": round(end_val, 2),
        "end_value_1k": round(end_val / 10.0, 2),
        "ann_vol_pct": round(ann_vol, 2),
        "max_dd_pct": round(max_dd, 2),
        "yearly_return_pct": yearly_ret,
        "yearly_curve_10k": yearly_curve,
    }


def extract_quintile_analysis(text: str, metric_name: str):
    sections = parse_kf_sections(text)
    print(f"\n[{metric_name}] Found {len(sections)} tables:")
    for idx, s in enumerate(sections):
        print(f"  {idx}: ({s['freq']}) {s['title']} | rows={len(s['df'])} | cols={list(s['df'].columns[:12])}")

    # Standard KF layout:
    # 0: Value Weight Monthly, 1: Equal Weight Monthly, 2: Value Weight Annual, 3: Equal Weight Annual
    vw_m = sections[0]["df"].copy()
    ew_m = sections[1]["df"].copy()
    vw_a = sections[2]["df"].copy()
    ew_a = sections[3]["df"].copy()

    for df in (vw_m, ew_m):
        df["Year"] = df["Date"].str[:4].astype(int)
    for df in (vw_a, ew_a):
        df["Year"] = df["Date"].astype(int)

    quintile_cols = ["Lo 20", "Qnt 2", "Qnt 3", "Qnt 4", "Hi 20"]
    extra_col = "<= 0" if "<= 0" in vw_a.columns else None

    result = {"source": f"Kenneth R. French Data Library ({metric_name})", "weighting": {}}
    for w_name, df_a, df_m in [("equal_weighted", ew_a, ew_m), ("value_weighted", vw_a, vw_m)]:
        periods = {}
        for p_name, y0, y1 in [("1957_2012", 1957, 2012), ("2013_2025", 2013, 2025)]:
            sub_a = df_a[(df_a["Year"] >= y0) & (df_a["Year"] <= y1)].set_index("Year")
            sub_m = df_m[(df_m["Year"] >= y0) & (df_m["Year"] <= y1)]
            p_dict = {}
            cols_to_run = quintile_cols + ([extra_col] if extra_col else [])
            for col in cols_to_run:
                if col in sub_a.columns:
                    p_dict[col] = compute_stats(sub_a[col], sub_m[col])
            periods[p_name] = p_dict
        result["weighting"][w_name] = periods
    return result


def extract_market_benchmark(text: str):
    sections = parse_kf_sections(text)
    m_df = sections[0]["df"].copy()
    a_df = sections[1]["df"].copy()
    m_df["Year"] = m_df["Date"].str[:4].astype(int)
    a_df["Year"] = a_df["Date"].astype(int)
    m_df["Mkt"] = m_df["Mkt-RF"] + m_df["RF"]
    a_df["Mkt"] = a_df["Mkt-RF"] + a_df["RF"]

    out = {}
    for p_name, y0, y1 in [("1957_2012", 1957, 2012), ("2013_2025", 2013, 2025)]:
        sub_a = a_df[(a_df["Year"] >= y0) & (a_df["Year"] <= y1)].set_index("Year")
        sub_m = m_df[(m_df["Year"] >= y0) & (m_df["Year"] <= y1)]
        out[p_name] = compute_stats(sub_a["Mkt"], sub_m["Mkt"])
    return out


def main():
    dp_text = download_csv_text("DP", URLS["DP"])
    ep_text = download_csv_text("EP", URLS["EP"])
    ff_text = download_csv_text("FF", URLS["FF"])

    output = {
        "market_benchmark_us_total": extract_market_benchmark(ff_text),
        "dividend_yield_DP": extract_quintile_analysis(dp_text, "Dividend Yield (D/P)"),
        "earnings_price_EP": extract_quintile_analysis(ep_text, "Earnings/Price (E/P, Hi 20 = Lowest PE)"),
    }

    out_path = os.path.join(OUT_DIR, "us_quintiles.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    print("\n================ US QUINTILES SUMMARY ================")
    for p in ["1957_2012", "2013_2025"]:
        mkt = output["market_benchmark_us_total"][p]
        print(f"\n--- Period {p} (US Total Market: CAGR {mkt['cagr_pct']}%, MaxDD {mkt['max_dd_pct']}%) ---")
        for metric_key, label in [("dividend_yield_DP", "Dividend Yield (D/P)"), ("earnings_price_EP", "E/P (Hi 20 = Lowest PE)")]:
            for w in ["value_weighted", "equal_weighted"]:
                d = output[metric_key]["weighting"][w][p]
                row = " | ".join(f"{k}: {d[k]['cagr_pct']}%" for k in ["Lo 20", "Qnt 2", "Qnt 3", "Qnt 4", "Hi 20"] if k in d and d[k])
                print(f"  {label} [{w}]: {row}")
    print(f"\nSaved to {out_path}")


if __name__ == "__main__":
    main()
