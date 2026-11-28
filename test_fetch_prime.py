import glob
import json
import math
import os
import tempfile
import time
from datetime import datetime, timezone, timedelta
import pandas as pd
import yfinance as yf

# None の場合はリポジトリ直下の .xlsx（なければ .xmlx）ファイルを自動で探します
EXCEL_FILE = None
DATA_VERSION = "1.0.0"
MAX_STOCKS = 100
CHUNK_SIZE = 20


def is_finite_number(val) -> bool:
    try:
        return math.isfinite(float(val))
    except (TypeError, ValueError):
        return False


def configure_yf_cache() -> None:
    cache_dir = os.path.join(tempfile.gettempdir(), "yf_prime_test_cache")
    os.makedirs(cache_dir, exist_ok=True)
    try:
        yf.set_tz_cache_location(cache_dir)
    except Exception:
        pass


def resolve_excel_path() -> str | None:
    if EXCEL_FILE:
        return EXCEL_FILE if os.path.exists(EXCEL_FILE) else None

    xlsx_files = sorted(glob.glob("*.xlsx"))
    if xlsx_files:
        return xlsx_files[0]

    xmlx_files = sorted(glob.glob("*.xmlx"))
    if xmlx_files:
        return xmlx_files[0]

    return None


def find_col(columns, candidates: list[str], fallback_idx: int | None = None) -> str | None:
    normalized = {str(c).strip().replace(" ", ""): c for c in columns}
    for cand in candidates:
        nc = cand.strip().replace(" ", "")
        if nc in normalized:
            return normalized[nc]
    for c in columns:
        sc = str(c).strip()
        for cand in candidates:
            if cand in sc:
                return c
    if fallback_idx is not None and 0 <= fallback_idx < len(columns):
        return columns[fallback_idx]
    return None


def load_prime_stocks_from_excel(excel_path: str) -> list[dict]:
    df = pd.read_excel(excel_path, engine="openpyxl")

    code_col = find_col(df.columns, ["コード", "銘柄コード", "code", "ticker"], fallback_idx=1)
    name_col = find_col(df.columns, ["銘柄名", "名称", "name"], fallback_idx=2)
    market_col = find_col(df.columns, ["市場・商品区分", "市場区分", "市場", "商品区分", "market"], fallback_idx=None)
    sector_col = find_col(df.columns, ["33業種区分", "業種区分", "業種", "sector"], fallback_idx=None)

    if code_col is None:
        return []

    target_df = df
    if market_col is not None:
        prime_mask = df[market_col].astype(str).str.contains("プライム", case=False, na=False)
        target_df = df[prime_mask]

    stocks = []
    for _, row in target_df.iterrows():
        raw_code_val = row[code_col]
        if pd.isna(raw_code_val):
            continue

        raw_code = str(raw_code_val).strip()
        if raw_code.endswith(".0"):
            raw_code = raw_code[:-2]

        if not raw_code or raw_code.lower() == "nan" or len(raw_code) > 6 or not raw_code.isalnum():
            continue

        name_val = row[name_col] if (name_col is not None and pd.notna(row[name_col])) else raw_code
        name = str(name_val).strip() or raw_code

        if sector_col is not None and pd.notna(row[sector_col]):
            sector = str(row[sector_col]).strip()
        elif market_col is not None and pd.notna(row[market_col]):
            sector = str(row[market_col]).strip()
        else:
            sector = "その他"

        stocks.append({
            "code": raw_code,
            "name": name,
            "short": name[:6],
            "sector": sector,
        })

    deduped = {}
    for s in stocks:
        deduped[s["code"]] = s
    return list(deduped.values())[:MAX_STOCKS]


def download_chunk(tickers: list[str], retries: int = 2):
    for attempt in range(retries + 1):
        try:
            df = yf.download(
                tickers,
                period="5d",
                interval="1d",
                group_by="ticker",
                progress=False,
                threads=False,
            )
            if df is not None and not df.empty:
                return df
        except Exception as e:
            print(f"[WARN] download failed (attempt {attempt + 1}/{retries + 1}): {e}")
        time.sleep(1.5)
    return None


def extract_record(stock: dict, df) -> dict | None:
    ticker = f"{stock['code']}.T"
    try:
        if getattr(df.columns, "nlevels", 1) > 1:
            if ticker not in df.columns.get_level_values(0):
                return None
            stock_df = df[ticker]
        else:
            stock_df = df

        if stock_df is None or stock_df.empty or "Close" not in stock_df.columns:
            return None

        closes = [float(x) for x in stock_df["Close"].tolist() if is_finite_number(x)]
        if len(closes) >= 2:
            prev_close = closes[-2]
            last_close = closes[-1]
            price = round(last_close, 1)
            chg = round(((last_close - prev_close) / prev_close) * 100, 2) if prev_close > 0 else 0.0
        elif len(closes) == 1:
            price = round(closes[-1], 1)
            chg = 0.0
        else:
            return None

        if not (is_finite_number(price) and is_finite_number(chg)):
            return None

        return {
            "code": stock["code"],
            "name": stock["name"],
            "short": stock["short"],
            "sector": stock["sector"],
            "price": price,
            "chg": chg,
        }
    except Exception:
        return None


def main():
    start_ts = time.time()
    configure_yf_cache()

    excel_path = resolve_excel_path()
    if not excel_path:
        print("[ERROR] .xlsx / .xmlx file not found in repository root.")
        return

    print(f"[TEST] Loading up to {MAX_STOCKS} Prime stocks from Excel: {excel_path}")
    stocks = load_prime_stocks_from_excel(excel_path)
    print(f"[TEST] Target Prime stocks: {len(stocks)} (max {MAX_STOCKS})")

    if not stocks:
        print("[ERROR] 0 Prime stocks extracted. Please check column names.")
        return

    results = []
    retry_stocks = []
    skipped = []

    for i in range(0, len(stocks), CHUNK_SIZE):
        chunk = stocks[i : i + CHUNK_SIZE]
        tickers = [f"{s['code']}.T" for s in chunk]
        df = download_chunk(tickers)
        if df is None:
            retry_stocks.extend(chunk)
            continue

        for s in chunk:
            rec = extract_record(s, df)
            if rec is not None:
                results.append(rec)
            else:
                retry_stocks.append(s)
        time.sleep(0.5)

    for s in retry_stocks:
        df_single = download_chunk([f"{s['code']}.T"], retries=2)
        rec = extract_record(s, df_single) if df_single is not None else None
        if rec is not None:
            results.append(rec)
        else:
            skipped.append(f"{s['code']}.T")
        time.sleep(0.3)

    jst = timezone(timedelta(hours=9))
    now_jst = datetime.now(jst)
    data_date = now_jst.strftime("%Y-%m-%d")
    updated_at = now_jst.strftime("%Y-%m-%d %H:%M JST")
    elapsed = round(time.time() - start_ts, 1)

    payload = {
        "version": DATA_VERSION,
        "data_date": data_date,
        "updated_at": updated_at,
        "mode": "prime_100_test",
        "source_file": excel_path,
        "max_stocks": MAX_STOCKS,
        "target_count": len(stocks),
        "count": len(results),
        "skipped_count": len(skipped),
        "elapsed_sec": elapsed,
        "stocks": results,
    }

    out_path = "test_jp_prime.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2, allow_nan=False)

    print(f"Saved {out_path} [v{DATA_VERSION} / {updated_at}]: {len(results)}/{len(stocks)} stocks in {elapsed}s")
    if skipped:
        print("Skipped:", skipped)


if __name__ == "__main__":
    main()
