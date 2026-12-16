"""抓取每日短線波段檢核資料，輸出 data/latest.json 與 data/history.json。

資料來源：TWSE、TPEx、TAIFEX、TDCC 開放資料、Yahoo Finance、FRED（皆免 API key）。
"""
import csv
import io
import json
import time
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
CONFIG = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
TW = timezone(timedelta(hours=8))
UA = {"User-Agent": "Mozilla/5.0 (tw-swing-dashboard)"}
S = requests.Session()
S.headers.update(UA)

WATCH = {c: n for grp in CONFIG["watchlist"].values() for c, n in grp}


def num(s):
    if s is None:
        return None
    s = str(s).replace(",", "").replace("%", "").strip()
    if s in ("", "-", "--", "X"):
        return None
    try:
        return float(s)
    except ValueError:
        return None


def get_json(url, pause=2.0, **kw):
    for attempt in range(3):
        try:
            r = S.get(url, timeout=30, **kw)
            r.raise_for_status()
            time.sleep(pause)  # TWSE 有頻率限制
            return r.json()
        except Exception as e:  # noqa: BLE001
            print(f"  ! {url} ({e}), retry {attempt + 1}")
            time.sleep(5)
    return None


def taifex_csv(path, data):
    for attempt in range(3):  # 期交所偶爾逾時
        try:
            r = S.post(f"https://www.taifex.com.tw/cht/3/{path}", data=data, timeout=60)
            r.raise_for_status()
            break
        except requests.RequestException as e:
            if attempt == 2:
                raise
            print(f"  ! 期交所 {path} ({e}), retry {attempt + 1}")
            time.sleep(10)
    text = r.content.decode("big5", errors="ignore")
    return list(csv.DictReader(io.StringIO(text)))


# ---------------------------------------------------------------- 台股現貨

class NoData(Exception):
    """TWSE 回應正常但當日無資料（休市或尚未公布）。"""


def twse_inst_total(d):
    j = get_json(f"https://www.twse.com.tw/rwd/zh/fund/BFI82U?type=day&dayDate={d:%Y%m%d}&response=json")
    if j is None:
        raise RuntimeError(f"TWSE 連線失敗 {d:%Y-%m-%d}")
    if j.get("stat") != "OK":
        raise NoData()
    rows = {r[0]: num(r[3]) for r in j["data"]}
    return {
        "dealer_self": rows.get("自營商(自行買賣)"),
        "dealer_hedge": rows.get("自營商(避險)"),
        "trust": rows.get("投信"),
        "foreign": rows.get("外資及陸資(不含外資自營商)"),
        "total": rows.get("合計"),
    }


def inst_by_stock(d):
    """回傳 {代號: {name, f, t, h}}，單位：股。合併上市(T86)與上櫃。"""
    out = {}
    j = get_json(f"https://www.twse.com.tw/rwd/zh/fund/T86?date={d:%Y%m%d}&selectType=ALLBUT0999&response=json")
    if j and j.get("stat") == "OK":
        for r in j["data"]:
            out[r[0].strip()] = {"name": r[1].strip(), "f": num(r[4]), "t": num(r[10]), "d": num(r[11]),
                                 "h": num(r[17]), "mkt": "上市"}
    j = get_json(f"https://www.tpex.org.tw/www/zh-tw/insti/dailyTrade?type=Daily&sect=EW&date={d:%Y/%m/%d}&response=json")
    if j and j.get("tables"):
        for r in j["tables"][0]["data"]:
            out[r[0].strip()] = {"name": r[1].strip(), "f": num(r[4]), "t": num(r[13]), "d": num(r[22]),
                                 "h": num(r[19]), "mkt": "上櫃"}
    return out


def closes(d):
    """上市櫃收盤價 {代號: 價}，用來把法人買賣超股數換算成金額。"""
    out = {}
    j = get_json(f"https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX?date={d:%Y%m%d}&type=ALLBUT0999&response=json")
    for t in (j or {}).get("tables", []):
        if "收盤價" in (t.get("fields") or []):
            i = t["fields"].index("收盤價")
            out.update({r[0].strip(): num(r[i]) for r in t["data"]})
    j = get_json(f"https://www.tpex.org.tw/www/zh-tw/afterTrading/dailyQuotes?date={d:%Y/%m/%d}&response=json")
    if j and j.get("tables"):
        out.update({r[0].strip(): num(r[2]) for r in j["tables"][0]["data"]})
    return out


def margin(d):
    j = get_json(f"https://www.twse.com.tw/rwd/zh/marginTrading/MI_MARGN?date={d:%Y%m%d}&selectType=MS&response=json")
    if not j or j.get("stat") != "OK" or not j.get("tables"):
        return None
    rows = {r[0]: r for r in j["tables"][0]["data"]}
    fin, short, amt = rows.get("融資(交易單位)"), rows.get("融券(交易單位)"), rows.get("融資金額(仟元)")
    return {
        "fin_lots": num(fin[5]), "fin_lots_prev": num(fin[4]),
        "short_lots": num(short[5]), "short_lots_prev": num(short[4]),
        "fin_amt": num(amt[5]), "fin_amt_prev": num(amt[4]),  # 仟元
    }


def sbl(d):
    """借券賣出餘額（上市），單位：股。"""
    j = get_json(f"https://www.twse.com.tw/rwd/zh/marginTrading/TWT93U?date={d:%Y%m%d}&response=json")
    if not j or j.get("stat") != "OK":
        return None
    total = prev = 0
    stocks = {}
    for r in j["data"]:
        bal, pbal = num(r[12]) or 0, num(r[8]) or 0
        total += bal
        prev += pbal
        code = r[0].strip()
        if code in WATCH:
            stocks[code] = {"bal": bal, "chg": bal - pbal}
    return {"total": total, "prev": prev, "stocks": stocks}


def market(d):
    j = get_json(f"https://www.twse.com.tw/rwd/zh/afterTrading/FMTQIK?date={d:%Y%m%d}&response=json")
    roc = f"{d.year - 1911}/{d:%m/%d}"
    row = next((r for r in (j or {}).get("data", []) if r[0] == roc), None)
    if not row:
        return None
    k = get_json(f"https://www.twse.com.tw/rwd/zh/afterTrading/BFIAMU?date={d:%Y%m%d}&response=json")
    elec = None
    if k and k.get("stat") == "OK":
        for r in k["data"]:
            if r[0].strip().startswith("電子類"):
                elec = num(r[2])
    turnover = num(row[2])
    return {
        "taiex": num(row[4]), "taiex_chg": num(row[5]), "turnover": turnover,
        "elec_share": round(elec / turnover * 100, 2) if elec and turnover else None,
    }


# ---------------------------------------------------------------- 期貨／選擇權

def futures_inst(start, end):
    rows = taifex_csv("futContractsDateDown", {
        "queryStartDate": f"{start:%Y/%m/%d}", "queryEndDate": f"{end:%Y/%m/%d}", "commodityId": "TXF"})
    out = {}
    key = {"外資及陸資": "foreign", "投信": "trust", "自營商": "dealer"}
    for r in rows:
        who = key.get((r.get("身份別") or "").strip())
        if not who:
            continue
        day = r["日期"].replace("/", "-")
        out.setdefault(day, {})[who] = num(r["多空未平倉口數淨額"])
    return out


def pc_ratio(start, end):
    rows = taifex_csv("pcRatioDown", {"queryStartDate": f"{start:%Y/%m/%d}", "queryEndDate": f"{end:%Y/%m/%d}"})
    return {r["日期"].replace("/", "-"): {"vol": num(r["買賣權成交量比率%"]), "oi": num(r["買賣權未平倉量比率%"])} for r in rows}


def night_session(start, end):
    """台指期近月盤後（夜盤）。TAIFEX 把夜盤歸到下一個交易日。"""
    rows = taifex_csv("futDataDown", {
        "down_type": "1", "commodity_id": "TX",
        "queryStartDate": f"{start:%Y/%m/%d}", "queryEndDate": f"{end:%Y/%m/%d}"})
    best = {}
    for r in rows:
        month = (r.get("到期月份(週別)") or "").strip()
        if (r.get("交易時段") or "").strip() != "盤後" or "W" in month:
            continue
        day = r["交易日期"].replace("/", "-")
        if day not in best or month < best[day]["month"]:
            best[day] = {"month": month, "close": num(r["收盤價"]), "chg": num(r["漲跌價"]),
                         "pct": num(r["漲跌%"]), "volume": num(r["成交量"])}
    if not best:
        return None
    day = max(best)
    return {"date": day, **best[day]}


# ---------------------------------------------------------------- 集保千張大戶

def tdcc_big_holders():
    r = S.get("https://opendata.tdcc.com.tw/getOD.ashx?id=1-5", timeout=120)
    r.raise_for_status()
    text = r.content.decode("utf-8-sig", errors="ignore")
    date, out = None, {}
    for row in csv.reader(io.StringIO(text)):
        if len(row) < 6 or row[2].strip() != "15":  # 第 15 級 = 1,000,001 股以上（千張）
            continue
        code = row[1].strip()
        if code in WATCH:
            date = row[0].strip()
            out[code] = num(row[5])
    return date, out


# ---------------------------------------------------------------- 美股／總經

def _yahoo_once(host, symbol):
    # 加 _=時間戳 避免拿到 CDN 快取的舊回應
    j = get_json(f"https://{host}.finance.yahoo.com/v8/finance/chart/{requests.utils.quote(symbol)}"
                 f"?range=1mo&interval=1d&_={int(time.time())}", pause=0.5)
    try:
        res = j["chart"]["result"][0]
        ts = res["timestamp"]
        closes = res["indicators"]["quote"][0]["close"]
        meta = res.get("meta", {})
    except Exception:  # noqa: BLE001
        return None
    pts = [(datetime.fromtimestamp(t, TW).strftime("%Y-%m-%d"), c) for t, c in zip(ts, closes) if c is not None]
    # K 線最後一根缺值（或還沒出現）時，用 meta 的最新成交價補上；日期以交易所當地時間比較
    rmp, rmt = meta.get("regularMarketPrice"), meta.get("regularMarketTime")
    if pts and rmp and rmt:
        ex = timezone(timedelta(seconds=meta.get("gmtoffset") or 0))
        valid_ts = [t for t, c in zip(ts, closes) if c is not None]
        last_ex = datetime.fromtimestamp(valid_ts[-1], ex).strftime("%Y-%m-%d")
        rmt_ex = datetime.fromtimestamp(rmt, ex).strftime("%Y-%m-%d")
        if rmt_ex > last_ex:
            pts.append((rmt_ex, rmp))
    if len(pts) < 2:
        return None
    return pts


def yahoo(symbol, min_date=None):
    """先問 query1；沒拿到或日期比 min_date（上一版）舊，再問 query2，取較新的。"""
    pts = _yahoo_once("query1", symbol)
    if pts is None or (min_date and pts[-1][0] < min_date):
        alt = _yahoo_once("query2", symbol)
        if alt and (pts is None or alt[-1][0] > pts[-1][0]):
            print(f"  · {symbol} 改用 query2（{pts[-1][0] if pts else '無資料'} → {alt[-1][0]}）")
            pts = alt
    if pts is None:
        return None
    last, prev = pts[-1][1], pts[-2][1]
    return {"date": pts[-1][0], "close": round(last, 4), "chg": round(last - prev, 4),
            "pct": round((last / prev - 1) * 100, 2), "series": [round(c, 4) for _, c in pts]}


def fred(ids):
    for attempt in range(3):
        try:
            r = requests.get(f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={','.join(ids)}",
                             headers={"User-Agent": "curl/8.7.1"}, timeout=90)
            r.raise_for_status()
            break
        except requests.RequestException:
            if attempt == 2:
                raise
            time.sleep(10)
    rows = list(csv.DictReader(io.StringIO(r.text)))
    out = {}
    for sid in ids:
        pts = [(row["observation_date"], num(row[sid])) for row in rows if num(row.get(sid)) is not None]
        out[sid] = pts
    return out


def treasury(now):
    """美國財政部官方每日殖利率曲線（美東收盤後公布）。"""
    years = [now.year - 1, now.year] if now.month == 1 else [now.year]
    rows = []
    for y in years:
        r = S.get("https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/"
                  f"{y}/all?type=daily_treasury_yield_curve&field_tdr_date_value={y}", timeout=60)
        r.raise_for_status()
        rows += list(csv.DictReader(io.StringIO(r.text)))
    rows.sort(key=lambda r: datetime.strptime(r["Date"], "%m/%d/%Y"))
    rows = rows[-22:]  # 約一個月
    out = {"date": datetime.strptime(rows[-1]["Date"], "%m/%d/%Y").strftime("%Y-%m-%d"), "tenors": {}}
    for col, _ in CONFIG["treasury_tenors"]:
        series = [num(r.get(col)) for r in rows]
        last, prev = series[-1], series[-2]
        out["tenors"][col] = {"value": last, "chg_bp": round((last - prev) * 100, 1) if None not in (last, prev) else None,
                              "series": series}
    t = out["tenors"]
    if "10 Yr" in t and "2 Yr" in t:
        out["spread_10_2"] = {"series": [None if None in (a, b) else round((a - b) * 100, 1)
                                         for a, b in zip(t["10 Yr"]["series"], t["2 Yr"]["series"])]}
        out["spread_10_2"]["value"] = out["spread_10_2"]["series"][-1]
    return out


def macro():
    s = fred(["CPIAUCSL", "CPILFESL", "PAYEMS", "UNRATE"])

    def yoy(pts):
        (d, v), base = pts[-1], pts[-13][1]
        return {"date": d, "value": round((v / base - 1) * 100, 2)}

    pay = s["PAYEMS"]
    return {
        "cpi_yoy": yoy(s["CPIAUCSL"]),
        "core_cpi_yoy": yoy(s["CPILFESL"]),
        "nfp_change": {"date": pay[-1][0], "value": round(pay[-1][1] - pay[-2][1])},  # 千人
        "unrate": {"date": s["UNRATE"][-1][0], "value": s["UNRATE"][-1][1]},
    }


# ---------------------------------------------------------------- 訊號判讀

def streak(values):
    """由新到舊連續同號天數，正數＝連買，負數＝連賣。"""
    n, sign = 0, 0
    for v in values:
        if v is None or v == 0:
            break
        s = 1 if v > 0 else -1
        if sign and s != sign:
            break
        sign, n = s, n + 1
    return n * sign


def signals(today, prev, fut, pc, us, night, tw_days, tw_date):
    out = []

    def add(level, text):
        out.append({"level": level, "text": text})

    inst = today["inst"]
    f_streak = streak([tw_days[d]["inst"]["foreign"] for d in sorted(tw_days, reverse=True)])
    if f_streak >= 3:
        add("bull", f"外資現貨連續 {f_streak} 日買超，非一日行情")
    elif f_streak <= -3:
        add("bear", f"外資現貨連續 {-f_streak} 日賣超")

    dates = sorted(fut)
    if len(dates) >= 2:
        d_oi = fut[dates[-1]]["foreign"] - fut[dates[-2]]["foreign"]
        if inst["foreign"] > 0 and d_oi > 0:
            add("bull", f"期現同步作多：外資現貨買超，台指期淨部位增加 {d_oi:+,.0f} 口")
        elif inst["foreign"] > 0 and d_oi < -2000:
            add("warn", f"外資現貨買超但期貨淨空單擴大 {d_oi:+,.0f} 口，偏避險，波段空間受限")
        elif inst["foreign"] < 0 and d_oi < 0:
            add("bear", f"期現同步偏空：外資現貨賣超、期貨淨部位 {d_oi:+,.0f} 口")

    pdates = sorted(pc)
    if pdates:
        oi = pc[pdates[-1]]["oi"]
        prev_oi = pc[pdates[-2]]["oi"] if len(pdates) > 1 else None
        if oi >= 100:
            add("bull", f"P/C 未平倉比 {oi:.1f}%，莊家偏多、下檔有撐")
        elif prev_oi and prev_oi >= 100:
            add("bear", f"P/C 未平倉比跌破 100%（{prev_oi:.1f}% → {oi:.1f}%）")
        else:
            add("warn", f"P/C 未平倉比 {oi:.1f}%，低於 100%")

    m = today.get("margin")
    if m and today.get("market"):
        d_amt = (m["fin_amt"] - m["fin_amt_prev"]) / 1e5  # 仟元 → 億
        up = (today["market"]["taiex_chg"] or 0) > 0
        if up and d_amt > 30 and inst["total"] < 0:
            add("bear", f"指數漲但融資增 {d_amt:+.1f} 億、三大法人賣超：籌碼流向散戶")
        elif d_amt < -50 and not up:
            add("warn", f"指數下跌且融資減 {-d_amt:.1f} 億，留意斷頭賣壓後的急彈")

    if prev:
        h0, h1 = inst["dealer_hedge"], prev["inst"]["dealer_hedge"]
        if h1 > 2e9 and h0 < -2e9:
            add("bear", "自營商避險由大買轉大賣，短線急跌加速器")
        elif h0 > 3e9:
            add("bull", f"自營商避險大買 {h0 / 1e8:.0f} 億，追價意願強")

    twd = us.get("TWD=X")
    if twd:
        if twd["chg"] < 0:
            add("bull", f"新台幣升值（{twd['close']:.3f}），外資資金偏流入")
        elif twd["chg"] > 0:
            add("warn", f"新台幣貶值（{twd['close']:.3f}），外資資金偏流出")

    # 只有夜盤屬於下一個交易日（尚未開日盤）時才提示跳空
    if night and night["date"] > tw_date and night.get("pct") is not None and abs(night["pct"]) >= 1:
        lvl = "bull" if night["pct"] > 0 else "bear"
        add(lvl, f"台指期夜盤 {night['pct']:+.2f}%（{night['chg']:+,.0f} 點），開盤可能跳空")

    for code, name in CONFIG["watchlist"]["small"]:
        st = streak([tw_days[d]["stocks"].get(code, {}).get("t") for d in sorted(tw_days, reverse=True)])
        if st >= 3:
            add("bull", f"投信連 {st} 日買超 {name}({code})")
    return out


# ---------------------------------------------------------------- 主流程

def tw_day(d):
    inst = twse_inst_total(d)
    print(f"  · {d:%Y-%m-%d} 抓取個股法人、融資、借券、成交")
    stocks = inst_by_stock(d)
    return {
        "inst": inst,
        "stocks": {c: {k: v for k, v in stocks[c].items() if k in ("f", "t", "h")} for c in WATCH if c in stocks},
        "all_stocks": stocks,  # 只留在記憶體中算排行
        "margin": margin(d),
        "sbl": sbl(d),
        "market": market(d),
    }


def top(stocks, px, key, n=15, buy=True):
    """依買賣超金額排序（排除 ETF）；無收盤價時退回用股數。"""
    rows = []
    for c, v in stocks.items():
        if v.get(key) is None or c.startswith("0") or v[key] == 0:
            continue
        amt = v[key] * px[c] if px.get(c) else None
        rows.append({"code": c, "name": v["name"], "mkt": v["mkt"], "lots": round(v[key] / 1000),
                     "amt": round(amt / 1e8, 2) if amt is not None else None, "_k": amt if amt is not None else v[key]})
    rows.sort(key=lambda r: r["_k"], reverse=buy)
    rows = [r for r in rows if (r["_k"] > 0) == buy][:n]
    for r in rows:
        r.pop("_k")
    return rows


def active_etfs(px):
    """主動式 ETF 持股進出。來源：nctuwanglin.github.io/active-etf（彙整各投信官網每日 PCF）。

    使用 adjusted_shares_delta（已扣除申購買回造成的股數變化）。
    """
    j = get_json("https://nctuwanglin.github.io/active-etf/active.json", pause=0)
    if not j:
        return None
    to_date = max((e["to_date"] for v in j["etfs"].values() for e in v["events"]), default=None)
    agg, etf_rows = {}, []
    for code, v in j["etfs"].items():
        if v.get("status") == "unsupported":
            continue
        evs = [e for e in v["events"] if e["to_date"] == to_date]
        etf_rows.append({
            "code": code, "name": v["name"], "issuer": v["issuer"], "scale": round((v["scale"] or 0) / 1e8, 1),
            "data_date": v["data_date"], "status": v["status"], "premium": v["premium_pct"],
            "events": [{"code": e["code"], "name": e["name"], "type": e["type"],
                        "lots": round(e["adjusted_shares_delta"] / 1000)} for e in evs],
        })
        for e in evs:
            a = agg.setdefault(e["code"], {"code": e["code"], "name": e["name"].strip(), "shares": 0,
                                            "buy": [], "sell": [], "types": set()})
            a["shares"] += e["adjusted_shares_delta"]
            (a["buy"] if e["adjusted_shares_delta"] > 0 else a["sell"]).append(code)
            a["types"].add(e["type"])
    stocks = []
    for a in agg.values():
        price = px.get(a["code"]) or (j["stocks"].get(a["code"]) or {}).get("close")
        stocks.append({
            "code": a["code"], "name": a["name"], "lots": round(a["shares"] / 1000),
            "amt": round(a["shares"] * price / 1e8, 2) if price else None,
            "buy": a["buy"], "sell": a["sell"],
            "new": "ADD" in a["types"], "exit": "REMOVE" in a["types"],
        })
    key = lambda s: s["amt"] if s["amt"] is not None else 0  # noqa: E731
    holders = {c: {"etfs": s["etf_count"], "weight": s["total_weight"]} for c, s in j["stocks"].items() if c in WATCH}
    return {
        "to_date": to_date, "updated": j.get("updated"),
        "increase": sorted([s for s in stocks if s["lots"] > 0], key=key, reverse=True)[:15],
        "decrease": sorted([s for s in stocks if s["lots"] < 0], key=key)[:15],
        "new": [s for s in stocks if s["new"]], "exit": [s for s in stocks if s["exit"]],
        "etfs": sorted(etf_rows, key=lambda r: -r["scale"]),
        "watch_holders": holders,
    }


def main():
    DATA.mkdir(exist_ok=True)
    hist_path = DATA / "history.json"
    hist = json.loads(hist_path.read_text(encoding="utf-8")) if hist_path.exists() else {}
    tw_days = hist.get("tw", {})
    closed = set(hist.get("closed", []))
    tdcc_hist = hist.get("tdcc", {})

    now = datetime.now(TW)
    print("台股：尋找最近交易日並回補歷史")
    latest_full = None  # 最近交易日一律重抓（融資、借券等晚間才公布）
    d = now.date()
    need = CONFIG["history_days"]
    have = 0
    for _ in range(need * 2 + 10):
        key = d.isoformat()
        if key not in closed:
            if key in tw_days and latest_full is not None:
                have += 1
            else:
                try:
                    rec = tw_day(datetime.combine(d, datetime.min.time()))
                except NoData:
                    rec = None
                    if d < now.date():
                        closed.add(key)
                except RuntimeError as e:  # 證交所連線失敗：沿用已存的那天資料
                    print(f"  ! {e}")
                    rec = None
                    if key in tw_days:
                        have += 1
                if rec:
                    latest_full = latest_full or rec
                    tw_days[key] = {k: v for k, v in rec.items() if k != "all_stocks"}
                    have += 1
        if have >= need:
            break
        d -= timedelta(days=1)

    keep = sorted(tw_days)[-need:]
    tw_days = {k: tw_days[k] for k in keep}
    latest_date = keep[-1]
    today = tw_days[latest_date]
    prev = tw_days[keep[-2]] if len(keep) > 1 else None

    print("期貨／選擇權")
    start, end = datetime.fromisoformat(keep[0]), datetime.fromisoformat(latest_date)
    # 單一來源失敗時沿用上次的資料，不讓整次更新失敗
    prev_path = DATA / "latest.json"
    last_out = json.loads(prev_path.read_text(encoding="utf-8")) if prev_path.exists() else {}

    def safe(name, fn, fallback):
        try:
            return fn()
        except Exception as e:  # noqa: BLE001
            print(f"  ! {name} 失敗，沿用上次資料：{e}")
            return fallback

    fut = safe("期貨法人", lambda: futures_inst(start, end), last_out.get("futures", {}))  # 結束日不可晚於最近交易日
    pc = safe("P/C ratio", lambda: pc_ratio(start, end), last_out.get("pc", {}))
    if not fut or not pc:
        print(f"  ! 期交所資料為空：futures={len(fut)} pc={len(pc)}")
    night = safe("夜盤", lambda: night_session(now - timedelta(days=7), now + timedelta(days=4)), last_out.get("night"))

    print("集保千張大戶")
    try:
        tdcc_date, tdcc = tdcc_big_holders()
        if tdcc_date:
            tdcc_hist[tdcc_date] = tdcc
            tdcc_hist = {k: tdcc_hist[k] for k in sorted(tdcc_hist)[-8:]}
    except Exception as e:  # noqa: BLE001
        print(f"  ! TDCC 失敗：{e}")

    print("美股／總經")
    us = {}
    prev_us = last_out.get("us") or {}
    for sym, _ in CONFIG["us_symbols"]:
        old = prev_us.get(sym)
        q = yahoo(sym, old["date"] if old else None)
        if not q:
            if old:
                print(f"  ! {sym} 抓不到，沿用上次 {old['date']}")
                us[sym] = old
            continue
        if old and q["date"] < old["date"]:
            print(f"  ! {sym} 新資料 {q['date']} 比上次 {old['date']} 舊，沿用上次")
            us[sym] = old
        else:
            us[sym] = q
    print(f"  美股日期：{dict(sorted(Counter(v['date'] for v in us.values()).items()))}")
    try:
        ust = treasury(now)
    except Exception as e:  # noqa: BLE001
        print(f"  ! 美國財政部殖利率失敗：{e}")
        ust = hist.get("treasury")
    try:
        mac = macro()
    except Exception as e:  # noqa: BLE001
        print(f"  ! FRED 失敗：{e}")
        mac = hist.get("macro")

    print("收盤價與主動式 ETF")
    allst = latest_full["all_stocks"] if latest_full else {}
    px = safe("收盤價", lambda: closes(datetime.fromisoformat(latest_date)), {})
    etf = safe("主動式 ETF", lambda: active_etfs(px), last_out.get("etf"))
    latest = {
        "generated_at": now.isoformat(timespec="minutes"),
        "tw_date": latest_date,
        "config": CONFIG,
        "us": us,
        "macro": mac,
        "treasury": ust,
        "night": night,
        "tw": tw_days,
        "futures": fut,
        "pc": pc,
        "tdcc": tdcc_hist,
        "tops": ({k: {"buy": top(allst, px, k), "sell": top(allst, px, k, buy=False)} for k in ("f", "t", "d")}
                 if allst else last_out.get("tops")),
        "etf": etf,
        "watch_info": ({c: {"mkt": allst.get(c, {}).get("mkt"), "close": px.get(c)} for c in WATCH}
                       if allst else last_out.get("watch_info")),
        "signals": signals(today, prev, fut, pc, us, night, tw_days, latest_date),
    }
    if etf:
        for s in etf["increase"] + etf["decrease"]:
            n, side = (len(s["buy"]), "加碼") if s["lots"] > 0 else (len(s["sell"]), "減碼")
            if n >= 3 or (n >= 2 and s["code"] in WATCH):
                latest["signals"].append({"level": "bull" if s["lots"] > 0 else "bear",
                                          "text": f"主動式 ETF 共識{side} {s['name']}({s['code']})：{n} 檔、{s['lots']:+,} 張"})
    (DATA / "latest.json").write_text(json.dumps(latest, ensure_ascii=False, indent=1), encoding="utf-8")
    hist_path.write_text(json.dumps({"tw": tw_days, "closed": sorted(closed)[-60:], "tdcc": tdcc_hist, "macro": mac, "treasury": ust},
                                    ensure_ascii=False), encoding="utf-8")
    print(f"完成：台股 {latest_date}，訊號 {len(latest['signals'])} 則")


if __name__ == "__main__":
    main()
