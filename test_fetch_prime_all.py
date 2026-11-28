import io
import json
import math
import os
import tempfile
import time
from datetime import datetime, timezone, timedelta
import pandas as pd
import requests
import yfinance as yf

JPX_XLSX_URL = "https://www.jpx.co.jp/markets/statistics-equities/misc/tvdivq0000001vg2-att/data_j.xlsx"
CHUNK_SIZE = 40  # 一括取得の負荷を避けるための分割数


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


def fetch_jpx_prime_stocks() -> list[dict]:
    resp = requests.get(JPX_XLSX_URL, timeout=30)
    resp.raise_for_status()

    bio = io.BytesIO(resp.content)
    df = pd.read_excel(bio, engine="openpyxl")

    code_col = "コード" if "コード" in df.columns else df.columns[1]
    name_col = "銘柄名" if "銘柄名" in df.columns else df.columns[2]
    mkt_col = "市場・商品区分" if "市場・商品区分" in df.columns else None
    sector_col = "33業種区分" if "33業種区分" in df.columns else None

    if mkt_col:
        prime_df = df[df[mkt_col].astype(str).str.contains("プライム", na=False)]
    else:
        prime_df = df

    stocks = []
    for _, row in prime_df.iterrows():
        raw_code = str(row[code_col]).strip()
        if raw_code.endswith(".0"):
            raw_code = raw_code[:-2]
        if not raw_code or raw_code.lower() == "nan":
            continue

        name = str(row[name_col]).strip() if pd.notna(row[name_col]) else raw_code
        sector = str(row[sector_col]).strip() if (sector_col and pd.notna(row[sector_col])) else "その他"

        stocks.append({
            "code": raw_code,
            "name": name,
            "short": name[:6],
            "sector": sector,
        })

    deduped = {}
    for s in stocks:
        deduped[s["code"]] = s
    return list(deduped.values())


def download_with_retry(tickers: list[str], retries: int = 3, threads: bool = False) -> pd.DataFrame | None:
    for attempt in range(retries + 1):
        try:
            df = yf.download(
                tickers,
                period="5d",
                interval="1d",
                group_by="ticker",
                progress=False,
                threads=threads,
            )
            if df is not None and not df.empty:
                return df
        except Exception as e:
            print(f"  [WARN] download error (attempt {attempt + 1}/{retries + 1}): {e}")
        time.sleep(1.5 * (attempt + 1))
    return None


def extract_stock_record(stock: dict, df: pd.DataFrame) -> tuple[dict | None, str | None]:
    code = stock["code"]
    ticker = f"{code}.T"
    try:
        if getattr(df.columns, "nlevels", 1) > 1:
            if ticker not in df.columns.get_level_values(0):
                return None, "ticker column missing"
            stock_df = df[ticker]
        else:
            stock_df = df

        if stock_df is None or stock_df.empty or "Close" not in stock_df.columns:
            return None, "Close column missing"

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
            return None, "no finite Close values"

        if not (is_finite_number(price) and is_finite_number(chg)):
            return None, "non-finite price/chg"

        return {
            "code": code,
            "name": stock["name"],
            "short": stock["short"],
            "sector": stock["sector"],
            "price": price,
            "chg": chg,
        }, None
    except Exception as e:
        return None, str(e)


def main():
    start_ts = time.time()
    configure_yf_cache()

    print("[TEST-ALL] Fetching JPX Prime list from data_j.xlsx...")
    prime_stocks = fetch_jpx_prime_stocks()
    total_target = len(prime_stocks)
    print(f"[TEST-ALL] Loaded {total_target} JPX Prime stocks.")

    if total_target == 0:
        print("[ERROR] No Prime stocks found.")
        return

    results = []
    retry_needed = []
    skipped = []

    total_chunks = math.ceil(total_target / CHUNK_SIZE)
    for idx in range(0, total_target, CHUNK_SIZE):
        chunk = prime_stocks[idx : idx + CHUNK_SIZE]
        tickers = [f"{s['code']}.T" for s in chunk]
        chunk_no = (idx // CHUNK_SIZE) + 1
        print(f"[TEST-ALL] Chunk {chunk_no}/{total_chunks} ({len(tickers)} tickers)...")

        df = download_with_retry(tickers, retries=2, threads=False)
        if df is None or df.empty:
            retry_needed.extend(chunk)
            time.sleep(1.0)
            continue

        for s in chunk:
            rec, reason = extract_stock_record(s, df)
            if rec is not None:
                results.append(rec)
            else:
                retry_needed.append(s)

        time.sleep(0.8)

    if retry_needed:
        print(f"[TEST-ALL] Retrying {len(retry_needed)} remaining tickers individually...")
        for s in retry_needed:
            ticker = f"{s['code']}.T"
            df_single = download_with_retry([ticker], retries=3, threads=False)
            if df_single is None or df_single.empty:
                skipped.append((ticker, "single download empty"))
                continue
            rec, reason = extract_stock_record(s, df_single)
            if rec is not None:
                results.append(rec)
            else:
                skipped.append((ticker, reason or "unknown error"))
            time.sleep(0.4)

    jst = timezone(timedelta(hours=9))
    updated_at = datetime.now(jst).strftime("%Y-%m-%d %H:%M JST")
    elapsed = round(time.time() - start_ts, 1)

    output = {
        "updated_at": updated_at,
        "market": "jp_prime_all_test",
        "target_count": total_target,
        "count": len(results),
        "skipped_count": len(skipped),
        "elapsed_sec": elapsed,
        "stocks": results,
    }

    out_path = "test_jp_prime_all.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2, allow_nan=False)

    print(f"[TEST-ALL] Saved {out_path} in {elapsed}s at {updated_at}")
    print(f"[TEST-ALL] Success: {len(results)} / {total_target} stocks, Skipped: {len(skipped)}")
    for t_code, reason in skipped[:15]:
        print("  SKIP:", t_code, "->", reason)


if __name__ == "__main__":
    main()
