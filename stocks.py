"""주식 비교 대시보드 생성기.

tickers.txt 의 종목들을 Yahoo Finance에서 일봉으로 받아
dashboard.html 하나로 만듭니다. (외부 라이브러리 필요 없음)
실행:  python stocks.py   또는 update.bat 더블클릭
"""
import json
import sys
import time
import urllib.request
from datetime import datetime, timezone, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
TICKERS_FILE = HERE / "tickers.txt"
TEMPLATE_FILE = HERE / "template.html"
OUT_FILE = HERE / "dashboard.html"
RANGE = "10y"
MAX_TICKERS = 10  # 기준 1개 + 색상 9개
FX_TICKER = "KRW=X"  # 원/달러 환율


KNAMES = {}  # 티커 → 한글 이름 (tickers.txt 에서 티커 뒤에 적은 이름)


def read_tickers():
    out = []
    for line in TICKERS_FILE.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split(None, 1)          # "AAPL 애플" → 티커, 한글 이름
        t = parts[0].upper()
        if t not in out:
            out.append(t)
            if len(parts) > 1:
                KNAMES[t] = parts[1].strip()
    return out[:MAX_TICKERS]


UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")


def _get_chart(ticker):
    """query1/query2 두 서버를 번갈아 최대 6번 시도 (클라우드에서 일시 차단 대비)."""
    last_err = None
    for attempt in range(6):
        host = ("query1", "query2")[attempt % 2]
        url = (f"https://{host}.finance.yahoo.com/v8/finance/chart/{ticker}"
               f"?range={RANGE}&interval=1d&events=div")
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)["chart"]["result"][0]
        except Exception as e:  # noqa: BLE001
            last_err = e
            time.sleep(2 + attempt * 3)
    raise last_err


def fetch(ticker):
    res = _get_chart(ticker)
    ts = res.get("timestamp") or []
    q = res["indicators"]["quote"][0]
    adj = res["indicators"].get("adjclose", [{}])[0].get("adjclose") or q["close"]
    meta = res["meta"]
    tz = timezone(timedelta(seconds=meta.get("gmtoffset", -18000)))  # 거래소 현지 날짜
    rows = {}
    for i, t in enumerate(ts):
        c, a = q["close"][i], adj[i]
        if c is None or a is None:
            continue
        d = datetime.fromtimestamp(t, tz).strftime("%Y-%m-%d")
        rows[d] = [round(c, 4), round(a, 4)]
    return {
        "name": meta.get("longName") or meta.get("shortName") or ticker,
        "currency": meta.get("currency", "USD"),
        "rows": rows,
    }


def main():
    tickers = read_tickers()
    if not tickers:
        print("tickers.txt 에 종목이 없습니다.")
        return 1
    series, failed = {}, []
    for t in tickers:
        try:
            series[t] = fetch(t)
            print(f"  {t}: {len(series[t]['rows'])}일")
        except Exception as e:  # noqa: BLE001
            failed.append(t)
            print(f"  {t}: 실패 ({e})")
    if not series:
        return 1
    dates = sorted({d for s in series.values() for d in s["rows"]})
    # 원/달러 환율 (주식 거래일에 맞춰 직전 값으로 채움)
    fx = []
    try:
        fxr = fetch(FX_TICKER)["rows"]
        print(f"  환율 {FX_TICKER}: {len(fxr)}일")
        fx_dates, j, last = sorted(fxr), 0, None
        for d in dates:
            while j < len(fx_dates) and fx_dates[j] <= d:
                last = fxr[fx_dates[j]][0]
                j += 1
            fx.append(last)
    except Exception as e:  # noqa: BLE001
        print(f"  환율: 실패 ({e})")
    data = {
        "fx": fx,
        # 클라우드(UTC)에서 돌아도 한국 시간으로 표시
        "generated": datetime.now(timezone(timedelta(hours=9))).strftime("%Y-%m-%d %H:%M"),
        "dates": dates,
        "tickers": list(series),
        "failed": failed,
        "series": {
            t: {
                "name": s["name"],
                "kname": KNAMES.get(t, ""),
                "close": [s["rows"].get(d, [None, None])[0] for d in dates],
                "adj": [s["rows"].get(d, [None, None])[1] for d in dates],
            }
            for t, s in series.items()
        },
    }
    html = TEMPLATE_FILE.read_text(encoding="utf-8")
    html = html.replace("/*__DATA__*/null", json.dumps(data, separators=(",", ":")))
    OUT_FILE.write_text(html, encoding="utf-8")
    # 웹 링크(Claude 아티팩트)용: 문서 뼈대 태그를 뺀 버전
    body = html.split("<!--ARTIFACT-START-->", 1)[1]
    for tag in ("</head>", "<body>", "</body>", "</html>"):
        body = body.replace(tag, "")
    (HERE / "artifact.html").write_text(body.strip() + "\n", encoding="utf-8")
    print(f"완료 → {OUT_FILE.name}  (기준일 {dates[-1]})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
