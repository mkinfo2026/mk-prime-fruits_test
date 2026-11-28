import json
import math
from datetime import datetime, timezone, timedelta
import yfinance as yf

# 東証プライム主要80銘柄テストリスト[cite: 27]
TEST_STOCKS = [
    # 半導体・電機[cite: 27]
    {"code": "8035", "name": "東京エレクトロン", "short": "東京エレク", "sector": "半導体・電機"},
    {"code": "6920", "name": "レーザーテック", "short": "レーザーテック", "sector": "半導体・電機"},
    {"code": "6857", "name": "アドバンテスト", "short": "アドバンテスト", "sector": "半導体・電機"},
    {"code": "6146", "name": "ディスコ", "short": "ディスコ", "sector": "半導体・電機"},
    {"code": "6758", "name": "ソニーグループ", "short": "ソニーG", "sector": "半導体・電機"},
    {"code": "6501", "name": "日立製作所", "short": "日立", "sector": "半導体・電機"},
    {"code": "6861", "name": "キーエンス", "short": "キーエンス", "sector": "半導体・電機"},
    {"code": "6723", "name": "ルネサスエレクトロニクス", "short": "ルネサス", "sector": "半導体・電機"},
    {"code": "6981", "name": "村田製作所", "short": "村田製作", "sector": "半導体・電機"},
    {"code": "6762", "name": "TDK", "short": "TDK", "sector": "半導体・電機"},
    {"code": "6702", "name": "富士通", "short": "富士通", "sector": "半導体・電機"},
    {"code": "6701", "name": "NEC", "short": "NEC", "sector": "半導体・電機"},
    {"code": "6503", "name": "三菱電機", "short": "三菱電機", "sector": "半導体・電機"},
    {"code": "6752", "name": "パナソニックHD", "short": "パナHD", "sector": "半導体・電機"},
    {"code": "6594", "name": "ニデック", "short": "ニデック", "sector": "半導体・電機"},
    {"code": "7751", "name": "キヤノン", "short": "キヤノン", "sector": "半導体・電機"},
    # 自動車・機械[cite: 27]
    {"code": "7203", "name": "トヨタ自動車", "short": "トヨタ", "sector": "自動車・機械"},
    {"code": "7267", "name": "本田技研工業", "short": "ホンダ", "sector": "自動車・機械"},
    {"code": "7201", "name": "日産自動車", "short": "日産自", "sector": "自動車・機械"},
    {"code": "7269", "name": "スズキ", "short": "スズキ", "sector": "自動車・機械"},
    {"code": "7270", "name": "SUBARU", "short": "SUBARU", "sector": "自動車・機械"},
    {"code": "6902", "name": "デンソー", "short": "デンソー", "sector": "自動車・機械"},
    {"code": "7011", "name": "三菱重工業", "short": "三菱重工", "sector": "自動車・機械"},
    {"code": "7012", "name": "川崎重工業", "short": "川崎重工", "sector": "自動車・機械"},
    {"code": "7013", "name": "IHI", "short": "IHI", "sector": "自動車・機械"},
    {"code": "6301", "name": "小松製作所", "short": "コマツ", "sector": "自動車・機械"},
    {"code": "6367", "name": "ダイキン工業", "short": "ダイキン", "sector": "自動車・機械"},
    {"code": "6954", "name": "ファナック", "short": "ファナック", "sector": "自動車・機械"},
    {"code": "6273", "name": "SMC", "short": "SMC", "sector": "自動車・機械"},
    {"code": "5108", "name": "ブリヂストン", "short": "ブリヂストン", "sector": "自動車・機械"},
    # 銀行・金融[cite: 27]
    {"code": "8306", "name": "三菱UFJフィナンシャルG", "short": "三菱UFJ", "sector": "銀行・金融"},
    {"code": "8316", "name": "三井住友フィナンシャルG", "short": "三井住友", "sector": "銀行・金融"},
    {"code": "8411", "name": "みずほフィナンシャルG", "short": "みずほFG", "sector": "銀行・金融"},
    {"code": "8766", "name": "東京海上HD", "short": "東京海上", "sector": "銀行・金融"},
    {"code": "8725", "name": "MS&ADインシュアランス", "short": "MS&AD", "sector": "銀行・金融"},
    {"code": "8750", "name": "第一生命HD", "short": "第一生命", "sector": "銀行・金融"},
    {"code": "8604", "name": "野村HD", "short": "野村HD", "sector": "銀行・金融"},
    {"code": "8591", "name": "オリックス", "short": "オリックス", "sector": "銀行・金融"},
    {"code": "7182", "name": "ゆうちょ銀行", "short": "ゆうちょ銀", "sector": "銀行・金融"},
    {"code": "8308", "name": "りそなHD", "short": "りそなHD", "sector": "銀行・金融"},
    # IT・通信・ゲーム[cite: 27]
    {"code": "9984", "name": "ソフトバンクグループ", "short": "ソフトバンクG", "sector": "IT・通信・ゲーム"},
    {"code": "9432", "name": "日本電信電話", "short": "NTT", "sector": "IT・通信・ゲーム"},
    {"code": "9433", "name": "KDDI", "short": "KDDI", "sector": "IT・通信・ゲーム"},
    {"code": "9434", "name": "ソフトバンク", "short": "ソフトバンク", "sector": "IT・通信・ゲーム"},
    {"code": "7974", "name": "任天堂", "short": "任天堂", "sector": "IT・通信・ゲーム"},
    {"code": "6098", "name": "リクルートHD", "short": "リクルート", "sector": "IT・通信・ゲーム"},
    {"code": "4755", "name": "楽天グループ", "short": "楽天G", "sector": "IT・通信・ゲーム"},
    {"code": "4661", "name": "オリエンタルランド", "short": "OLC", "sector": "IT・通信・ゲーム"},
    {"code": "7832", "name": "バンダイナムコHD", "short": "バンナム", "sector": "IT・通信・ゲーム"},
    {"code": "9697", "name": "カプコン", "short": "カプコン", "sector": "IT・通信・ゲーム"},
    {"code": "9766", "name": "コナミグループ", "short": "コナミG", "sector": "IT・通信・ゲーム"},
    {"code": "4385", "name": "メルカリ", "short": "メルカリ", "sector": "IT・通信・ゲーム"},
    {"code": "4689", "name": "LINEヤフー", "short": "LINEヤフー", "sector": "IT・通信・ゲーム"},
    # 商社・素材[cite: 27]
    {"code": "8058", "name": "三菱商事", "short": "三菱商事", "sector": "商社・素材"},
    {"code": "8031", "name": "三井物産", "short": "三井物産", "sector": "商社・素材"},
    {"code": "8001", "name": "伊藤忠商事", "short": "伊藤忠", "sector": "商社・素材"},
    {"code": "8002", "name": "丸紅", "short": "丸紅", "sector": "商社・素材"},
    {"code": "8053", "name": "住友商事", "short": "住友商事", "sector": "商社・素材"},
    {"code": "4063", "name": "信越化学工業", "short": "信越化学", "sector": "商社・素材"},
    {"code": "5401", "name": "日本製鉄", "short": "日本製鉄", "sector": "商社・素材"},
    {"code": "1605", "name": "INPEX", "short": "INPEX", "sector": "商社・素材"},
    {"code": "5020", "name": "ENEOS HD", "short": "ENEOS", "sector": "商社・素材"},
    {"code": "5803", "name": "フジクラ", "short": "フジクラ", "sector": "商社・素材"},
    {"code": "5802", "name": "住友電気工業", "short": "住友電工", "sector": "商社・素材"},
    {"code": "3407", "name": "旭化成", "short": "旭化成", "sector": "商社・素材"},
    # 医薬・小売・運輸[cite: 27]
    {"code": "9983", "name": "ファーストリテイリング", "short": "ファストリ", "sector": "医薬・小売・運輸"},
    {"code": "3382", "name": "セブン＆アイHD", "short": "セブン＆アイ", "sector": "医薬・小売・運輸"},
    {"code": "8267", "name": "イオン", "short": "イオン", "sector": "医薬・小売・運輸"},
    {"code": "9843", "name": "ニトリHD", "short": "ニトリHD", "sector": "医薬・小売・運輸"},
    {"code": "4519", "name": "中外製薬", "short": "中外製薬", "sector": "医薬・小売・運輸"},
    {"code": "4568", "name": "第一三共", "short": "第一三共", "sector": "医薬・小売・運輸"},
    {"code": "4502", "name": "武田薬品工業", "short": "武田薬品", "sector": "医薬・小売・運輸"},
    {"code": "4503", "name": "アステラス製薬", "short": "アステラス", "sector": "医薬・小売・運輸"},
    {"code": "2914", "name": "JT", "short": "JT", "sector": "医薬・小売・運輸"},
    {"code": "2502", "name": "アサヒグループHD", "short": "アサヒ", "sector": "医薬・小売・運輸"},
    {"code": "9101", "name": "日本郵船", "short": "日本郵船", "sector": "医薬・小売・運輸"},
    {"code": "9104", "name": "商船三井", "short": "商船三井", "sector": "医薬・小売・運輸"},
    {"code": "9020", "name": "JR東日本", "short": "JR東日本", "sector": "医薬・小売・運輸"},
    {"code": "9202", "name": "ANA HD", "short": "ANA", "sector": "医薬・小売・運輸"},
    {"code": "8801", "name": "三井不動産", "short": "三井不動", "sector": "医薬・小売・運輸"},
]


def is_finite_number(val) -> bool:
    try:
        return math.isfinite(float(val))
    except (TypeError, ValueError):
        return False


def main():
    tickers = [f"{s['code']}.T" for s in TEST_STOCKS]
    print(f"[TEST] Downloading {len(tickers)} tickers via yfinance...")

    df = yf.download(
        tickers,
        period="5d",
        interval="1d",
        group_by="ticker",
        progress=False,
        threads=True,
    )

    if df is None or df.empty:
        print("[ERROR] Downloaded DataFrame is empty.")
        return

    results = []
    skipped = []

    for s in TEST_STOCKS:
        code = s["code"]
        ticker = f"{code}.T"
        try:
            if isinstance(df.columns, tuple) or getattr(df.columns, "nlevels", 1) > 1:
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

    jst = timezone(timedelta(hours=9))
    updated_at = datetime.now(jst).strftime("%Y-%m-%d %H:%M JST")
    output = {
        "updated_at": updated_at,
        "market": "jp_prime_test",
        "count": len(results),
        "stocks": results,
    }

    out_path = "test_jp_prime.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2, allow_nan=False)

    print(f"[TEST] Saved {out_path} at {updated_at}")
    print(f"[TEST] Success: {len(results)} / {len(TEST_STOCKS)} stocks, Skipped: {len(skipped)}")
    for item in results[:5]:
        print("  SAMPLE:", item)
    for t_code, reason in skipped[:10]:
        print("  SKIP:", t_code, "->", reason)


if __name__ == "__main__":
    main()
