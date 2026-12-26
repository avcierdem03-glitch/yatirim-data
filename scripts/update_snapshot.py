import csv, io, json, urllib.error, urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

TZ_TR, SNAPSHOT_PATH, TROY_OUNCE_GRAMS, REQUEST_TIMEOUT_SEC = timezone(timedelta(hours=3)), Path("market_snapshot.json"), 31.1034768, 15

def fetch_json(url: str) -> dict[str, Any] | None:
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; YatirimDataUpdater/1.0)", "Accept": "application/json"}), timeout=REQUEST_TIMEOUT_SEC) as r:
            p = json.loads(r.read().decode("utf-8")); return p if isinstance(p, dict) else None
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, ValueError) as e:
        print(f"Uyari: {url} alinamadi ({e})"); return None

def fetch_gold_ounce_usd() -> tuple[float | None, str | None]:
    yf = fetch_json("https://query1.finance.yahoo.com/v8/finance/chart/GC=F?range=1d&interval=1d")
    if yf:
        try:
            px = yf["chart"]["result"][0]["meta"].get("regularMarketPrice")
            if isinstance(px, (int, float)) and px > 0: return float(px), "yahoo-gc-f"
        except (KeyError, IndexError, TypeError): pass
    cg = fetch_json("https://api.coingecko.com/api/v3/simple/price?ids=pax-gold&vs_currencies=usd")
    if cg:
        try:
            px = cg["pax-gold"]["usd"]
            if isinstance(px, (int, float)) and px > 0: return float(px), "coingecko-paxg"
        except (KeyError, TypeError): pass
    return None, None

def fetch_fx_and_gold(today_str: str) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    rates_try, srcs, as_of = {}, [], today_str
    er = fetch_json("https://open.er-api.com/v6/latest/TRY")
    if er and er.get("result") == "success":
        raw = er.get("rates") or {}
        for c in ("USD", "EUR", "GBP", "XAU"):
            v = raw.get(c)
            if isinstance(v, (int, float)) and v > 0: rates_try[c] = round(1.0 / float(v), 6)
        if rates_try: srcs.append("open.er-api.com")
        u = er.get("time_last_update_utc")
        if isinstance(u, str) and len(u) >= 16:
            try: as_of = datetime.strptime(u[:16], "%a, %d %b %Y").strftime("%Y-%m-%d")
            except ValueError: pass
    need = [c for c in ("USD", "EUR", "GBP") if c not in rates_try]
    if need:
        fx = fetch_json(f"https://api.frankfurter.app/latest?from=TRY&to={','.join(need)}")
        if fx and isinstance(fx.get("rates"), dict):
            for c, v in fx["rates"].items():
                if isinstance(v, (int, float)) and v > 0: rates_try[c] = round(1.0 / float(v), 6)
            if fx.get("date"): as_of = str(fx["date"])
            srcs.append("frankfurter.app")
    fx_entries = [{"pair": p, "code": c, "rate_try": round(rates_try[c], 4), "buy_try": round(rates_try[c] * 0.996, 4), "sell_try": round(rates_try[c] * 1.004, 4), "spread_pct": 0.8, "source": " + ".join(dict.fromkeys(srcs)) or "FX API", "as_of_date": as_of} for p, c in (("USD/TRY", "USD"), ("EUR/TRY", "EUR"), ("GBP/TRY", "GBP")) if c in rates_try]
    usd_try, xau_try, gold_patch = rates_try.get("USD"), rates_try.get("XAU"), None
    if xau_try and xau_try > 0:
        oz, gm = round(xau_try / usd_try, 2) if (usd_try and usd_try > 0) else None, xau_try / TROY_OUNCE_GRAMS
        gold_patch = {"gram_try": round(gm, 2), "gram_buy_try": round(gm * 0.992, 2), "gram_sell_try": round(gm * 1.008, 2), "spread_pct": 1.6, "ounce_usd": oz, "source": " + ".join(dict.fromkeys(srcs)) or "Gold/FX API", "as_of_date": as_of}
    else:
        oz, gsrc = fetch_gold_ounce_usd()
        if oz and usd_try and usd_try > 0:
            gm = (oz * usd_try) / TROY_OUNCE_GRAMS
            gold_patch = {"gram_try": round(gm, 2), "gram_buy_try": round(gm * 0.992, 2), "gram_sell_try": round(gm * 1.008, 2), "spread_pct": 1.6, "ounce_usd": round(oz, 2), "source": " + ".join(dict.fromkeys(srcs + ([gsrc] if gsrc else []))) or "Gold API", "as_of_date": as_of}
    return fx_entries, gold_patch

def compute_missing_fields(d: dict[str, Any]) -> list[str]:
    m, macro, gold = [], d.get("macro") or {}, d.get("gold") or {}
    if macro.get("policy_rate_pct") is None or macro.get("cpi_yoy_pct") is None: m.append("macro")
    if not d.get("bist_equities"): m.append("bist_equities")
    if not d.get("tefas_funds"): m.append("tefas_funds")
    if gold.get("gram_try") is None or gold.get("ounce_usd") is None: m.append("gold")
    if not d.get("fx"): m.append("fx")
    if not d.get("time_deposits"): m.append("time_deposits")
    return m

def main() -> None:
    now, today = datetime.now(TZ_TR), datetime.now(TZ_TR).strftime("%Y-%m-%d")
    data = json.loads(SNAPSHOT_PATH.read_text(encoding="utf-8")) if SNAPSHOT_PATH.exists() else {"schema_version": "1.0.0", "currency_base": "TRY", "macro": {"policy_rate_pct": None, "cpi_yoy_pct": None, "core_cpi_yoy_pct": None, "source": "TCMB / TÜİK", "as_of_date": today}, "bist_equities": [], "tefas_funds": [], "gold": {"gram_try": None, "gram_buy_try": None, "gram_sell_try": None, "spread_pct": None, "ounce_usd": None, "bank_gold_spread_pct": None, "gold_fund_ref_code": None, "source": "Piyasa Beslemesi", "as_of_date": today}, "fx": [], "time_deposits": []}
    data.update({"schema_version": data.get("schema_version") or "1.0.0", "currency_base": "TRY", "snapshot_period": now.strftime("%Y-%m"), "generated_at": now.isoformat(timespec="seconds")})
    fx_entries, gold_patch = fetch_fx_and_gold(today)
    if fx_entries: data["fx"] = fx_entries
    if gold_patch: data["gold"] = {**(data.get("gold") if isinstance(data.get("gold"), dict) else {}), **gold_patch}
    missing = compute_missing_fields(data)
    data["data_quality"] = {"is_complete": len(missing) == 0, "missing_fields": missing, "warnings": ["Eksik veri alanları nedeniyle güvenli mod aktif; canlı kaynak bağlanana kadar kesin alım sinyali üretilmemelidir."] if missing else []}
    SNAPSHOT_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Guncellendi: period={data['snapshot_period']} fx_count={len(data.get('fx') or [])} gold_gram_try={(data.get('gold') or {}).get('gram_try')} is_complete={data['data_quality']['is_complete']} missing={missing}")

if __name__ == "__main__": main()
