import glob
import json
import math
import os
import tempfile
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta
import yfinance as yf

# 特定のXMLファイル名を指定したい場合は "example.xml" のように書き換えてください。
# None の場合はリポジトリ直下の最初の .xml ファイルを自動で読み込みます。
XML_FILE = None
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


def resolve_xml_path() -> str | None:
    if XML_FILE:
        return XML_FILE if os.path.exists(XML_FILE) else None
    xml_files = sorted(glob.glob("*.xml"))
    return xml_files[0] if xml_files else None


def normalize_tag(tag: str) -> str:
    # 名前空間 {http://...}tag や大文字小文字を正規化
    if "}" in tag:
        tag = tag.split("}", 1)[1]
    return tag.strip().lower()


def extract_fields_from_element(elem: ET.Element) -> dict[str, str]:
    fields: dict[str, str] = {}

    # 属性から取得
    for k, v in elem.attrib.items():
        nk = normalize_tag(k)
        if v and v.strip():
            fields[nk] = v.strip()

    # 子要素テキストから取得
    for child in elem:
        nk = normalize_tag(child.tag)
        text = "".join(child.itertext()).strip()
        if text:
            fields[nk] = text

    return fields


def pick_first_value(fields: dict[str, str], keys: list[str]) -> str:
    for k in keys:
        if k in fields and fields[k]:
            return fields[k]
    return ""


def load_prime_stocks_from_xml(xml_path: str) -> list[dict]:
    tree = ET.parse(xml_path)
    root = tree.getroot()

    code_keys = ["code", "stock_code", "ticker", "symbol", "銘柄コード", "コード"]
    name_keys = ["name", "stock_name", "title", "銘柄名", "名称"]
    market_keys = ["market", "market_name", "section", "category", "市場", "市場区分", "市場・商品区分", "商品区分"]
    sector_keys = ["sector", "sector_name", "industry", "33業種区分", "業種", "業種区分"]

    candidates = []
    for elem in root.iter():
        fields = extract_fields_from_element(elem)
        raw_code = pick_first_value(fields, code_keys)
        if not raw_code:
            continue

        code = raw_code.replace(".T", "").strip()
        if code.endswith(".0"):
            code = code[:-2]

        # 証券コード（4桁英数字など）として妥当か簡易チェック
        if not code or len(code) > 6 or not code.isalnum():
            continue

        market = pick_first_value(fields, market_keys)
        # 市場情報がある場合は「プライム」を含むものに絞る
        if market and "プライム" not in market and "prime" not in market.lower():
            continue

        name = pick_first_value(fields, name_keys) or code
        sector = pick_first_value(fields, sector_keys) or (market if market else "その他")

        candidates.append({
            "code": code,
            "name": name,
            "short": name[:6],
            "sector": sector,
        })

    # コード重複を除去
    deduped = {}
    for s in candidates:
        deduped[s["code"]] = s
    return list(deduped.values())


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

    xml_path = resolve_xml_path()
    if not xml_path:
        print("[ERROR] XML file not found in repository root.")
        return

    print(f"[TEST] Loading Prime stocks from XML: {xml_path}")
    stocks = load_prime_stocks_from_xml(xml_path)
    print(f"[TEST] Extracted {len(stocks)} Prime stocks from XML.")

    if not stocks:
        print("[ERROR] 0 Prime stocks extracted. Please check XML tag names.")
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
    updated_at = datetime.now(jst).strftime("%Y-%m-%d %H:%M JST")
    elapsed = round(time.time() - start_ts, 1)

    payload = {
        "updated_at": updated_at,
        "mode": "xml_prime_test",
        "source_xml": xml_path,
        "extracted_count": len(stocks),
        "count": len(results),
        "skipped_count": len(skipped),
        "elapsed_sec": elapsed,
        "stocks": results,
    }

    out_path = "test_jp_prime.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2, allow_nan=False)

    print(f"Saved {out_path}: {len(results)}/{len(stocks)} stocks in {elapsed}s ({updated_at})")
    if skipped:
        print("Skipped:", skipped)


if __name__ == "__main__":
    main()
