import io
import json
import math
import time
from datetime import datetime, timezone, timedelta
import pandas as pd
import requests
import yfinance as yf

JPX_XLS_URL = "https://www.jpx.co.jp/markets/statistics-equities/misc/tvdivq0000001vg2-att/data_j.xlsx"
CHUNK_SIZE = 50  # 一度にダウンロードする銘柄数（大きすぎる一括取得を避けるための分割単位）


def is_finite_number(val) -> bool:
    try:
        return math.isfinite(float(val))
    except (TypeError, ValueError):
        return False


def fetch_jpx_prime_stocks() -> list[dict]:
    resp = requests.get(JPX_XLS_URL, timeout=30)
    resp.raise_for_status()

    # .xls / .xlsx 両対応で読み込み
    bio = io.BytesIO(resp.content)
    try:
        df = pd.read_excel(bio)
    except Exception:
        bio.seek(0)
        df = pd.read_excel(bio, engine="openpyxl")

    # 列名の揺れに対応（コード、銘柄名、市場・商品区分、33業種区分）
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
        # 4桁英数字コード（または5桁等で末尾0等）の整形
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

    # 重複コードを除去
    deduped = {}
    for s in stocks:
        deduped[s["code"]] = s
    return list(deduped.values())


def download_chunk_with_retry(tickers: list[str], retries: int = 2) -> pd.DataFrame | None:
    for attempt in range(retries + 1):
        try:
            df = yf.download(
                tickers,
                period="5d",
                interval="1d",
                group_by="ticker",
                progress=False,
                threads=True,
            )
            if df is not None and not df.empty:
                return df
        except Exception as e:
            print(f"  [WARN] chunk download error (attempt {attempt + 1}): {e}")
        if attempt < retries:
            time.sleep(2)
    return None


def main():
    start_ts = time.time()
    print("[TEST-ALL] Fetching JPX Prime list...")
    prime_stocks = fetch_jpx_prime_stocks()
    total_target = len(prime_stocks)
    print(f"[TEST-ALL] Loaded {total_target} JPX Prime stocks.")

    if total_target == 0:
        print("[ERROR] No Prime stocks found.")
        return

    results = []
    skipped = []

    for idx in range(0, total_target, CHUNK_SIZE):
        chunk = prime_stocks[idx : idx + CHUNK_SIZE]
        tickers = [f"{s['code']}.T" for s in chunk]
        chunk_no = (idx // CHUNK_SIZE) + 1
        total_chunks = math.ceil(total_target / CHUNK_SIZE)
        print(f"[TEST-ALL] Chunk {chunk_no}/{total_chunks} ({len(tickers)} tickers)...")

        df = download_chunk_with_retry(tickers)
        if df is None or df.empty:
            for s in chunk:
                skipped.append((f"{s['code']}.T", "chunk download empty"))
            continue

        for s in chunk:
            code = s["code"]
            ticker = f"{code}.T"
            try:
                if getattr(df.columns, "nlevels", 1) > 1:
                    if ticker not in df.columns.get_level_values(0):
                        skipped.append((ticker, "ticker column missing"))
                        continue
                    stock_df = df[ticker]
                else:
                    stock_df = df

                if "Close" not in stock_df.columns:
                    skipped.append((ticker, "Close column missing"))
                    continue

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
                    skipped.append((ticker, "no finite Close values"))
                    continue

                if not (is_finite_number(price) and is_finite_number(chg)):
                    skipped.append((ticker, "non-finite price/chg"))
                    continue

                results.append({
                    "code": code,
                    "name": s["name"],
                    "short": s["short"],
                    "sector": s["sector"],
                    "price": price,
                    "chg": chg,
                })
            except Exception as e:
                skipped.append((ticker, str(e)))

        # 連続リクエストによる負荷軽減のための短い待機
        time.sleep(0.5)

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
