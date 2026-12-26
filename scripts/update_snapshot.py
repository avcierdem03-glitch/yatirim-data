import csv
import io
import json
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

TZ_TR = timezone(timedelta(hours=3))
SNAPSHOT_PATH = Path("market_snapshot.json")
TROY_OUNCE_GRAMS = 31.1034768
REQUEST_TIMEOUT_SEC = 15


def fetch_json(url: str) -> dict[str, Any] | None:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (compatible; YatirimDataUpdater/1.0)",
            "Accept": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT_SEC) as resp:
            raw = resp.read().decode("utf-8")
            parsed = json.loads(raw)
            return parsed if isinstance(parsed, dict) else None
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, ValueError) as exc:
        print(f"Uyari: {url} alinamadi ({exc})")
        return None


def fetch_xau_usd_stooq() -> float | None:
    url = "https://stooq.com/q/l/?s=xauusd&f=sd2t2ohlcv&h&e=csv"
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0 (compatible; YatirimDataUpdater/1.0)"},
    )
    try:
        with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT_SEC) as resp:
            text = resp.read().decode("utf-8", errors="replace")
        rows = list(csv.DictReader(io.StringIO(text)))
        if not rows:
            return None
        close_val = rows[0].get("Close")
        if close_val and close_val not in ("N/D", ""):
            val = float(close_val)
            return val if val > 0 else None
    except (urllib.error.URLError, TimeoutError, ValueError) as exc:
        print(f"Uyari: Stooq XAU/USD alinamadi ({exc})")
    return None


def fetch_fx_and_gold(today_str: str) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    rates_try: dict[str, float] = {}
    source_labels: list[str] = []
    as_of_date = today_str

    er_data = fetch_json("https://open.er-api.com/v6/latest/TRY")
    if er_data and er_data.get("result") == "success":
        raw_rates = er_data.get("rates") or {}
        for code in ("USD", "EUR", "GBP", "XAU"):
            val = raw_rates.get(code)
            if isinstance(val, (int, float)) and val > 0:
                rates_try[code] = round(1.0 / float(val), 6)
        if rates_try:
            source_labels.append("open.er-api.com")
        utc_update = er_data.get("time_last_update_utc")
        if isinstance(utc_update, str) and len(utc_update) >= 16:
            try:
                parsed_dt = datetime.strptime(utc_update[:16], "%a, %d %b %Y")
                as_of_date = parsed_dt.strftime("%Y-%m-%d")
            except ValueError:
                pass

    needed_fx = [c for c in ("USD", "EUR", "GBP") if c not in rates_try]
    if needed_fx:
        symbols = ",".join(needed_fx)
        fx_data = fetch_json(f"https://api.frankfurter.app/latest?from=TRY&to={symbols}")
        if fx_data and isinstance(fx_data.get("rates"), dict):
            for code, val in fx_data["rates"].items():
                if isinstance(val, (int, float)) and val > 0:
                    rates_try[code] = round(1.0 / float(val), 6)
            if fx_data.get("date"):
                as_of_date = str(fx_data["date"])
            source_labels.append("frankfurter.app")

    fx_entries: list[dict[str, Any]] = []
    for pair_code, code in (("USD/TRY", "USD"), ("EUR/TRY", "EUR"), ("GBP/TRY", "GBP")):
        mid = rates_try.get(code)
        if mid is not None:
            fx_entries.append(
                {
                    "pair": pair_code,
                    "code": code,
                    "rate_try": round(mid, 4),
                    "buy_try": round(mid * 0.996, 4),
                    "sell_try": round(mid * 1.004, 4),
                    "spread_pct": 0.8,
                    "source": " + ".join(dict.fromkeys(source_labels)) or "FX API",
                    "as_of_date": as_of_date,
                }
            )

    gold_patch: dict[str, Any] | None = None
    usd_try = rates_try.get("USD")
    xau_try = rates_try.get("XAU")

    if xau_try is not None and xau_try > 0:
        ounce_usd = round(xau_try / usd_try, 2) if (usd_try and usd_try > 0) else None
        gram_mid = xau_try / TROY_OUNCE_GRAMS
        gold_patch = {
            "gram_try": round(gram_mid, 2),
            "gram_buy_try": round(gram_mid * 0.992, 2),
            "gram_sell_try": round(gram_mid * 1.008, 2),
            "spread_pct": 1.6,
            "ounce_usd": ounce_usd,
            "source": " + ".join(dict.fromkeys(source_labels)) or "Gold/FX API",
            "as_of_date": as_of_date,
        }
    else:
        ounce_usd = fetch_xau_usd_stooq()
        if ounce_usd is not None and usd_try is not None and usd_try > 0:
            gram_mid = (ounce_usd * usd_try) / TROY_OUNCE_GRAMS
            gold_sources = list(dict.fromkeys(source_labels + ["stooq.com"]))
            gold_patch = {
                "gram_try": round(gram_mid, 2),
                "gram_buy_try": round(gram_mid * 0.992, 2),
                "gram_sell_try": round(gram_mid * 1.008, 2),
                "spread_pct": 1.6,
                "ounce_usd": round(ounce_usd, 2),
                "source": " + ".join(gold_sources),
                "as_of_date": as_of_date,
            }

    return fx_entries, gold_patch


def compute_missing_fields(data: dict[str, Any]) -> list[str]:
    missing: list[str] = []

    macro = data.get("macro") or {}
    if macro.get("policy_rate_pct") is None or macro.get("cpi_yoy_pct") is None:
        missing.append("macro")

    if not data.get("bist_equities"):
        missing.append("bist_equities")

    if not data.get("tefas_funds"):
        missing.append("tefas_funds")

    gold = data.get("gold") or {}
    if gold.get("gram_try") is None or gold.get("ounce_usd") is None:
        missing.append("gold")

    if not data.get("fx"):
        missing.append("fx")

    if not data.get("time_deposits"):
        missing.append("time_deposits")

    return missing


def main() -> None:
    now = datetime.now(TZ_TR)
    today_str = now.strftime("%Y-%m-%d")

    if SNAPSHOT_PATH.exists():
        with SNAPSHOT_PATH.open("r", encoding="utf-8") as f:
            data = json.load(f)
    else:
        data = {
            "schema_version": "1.0.0",
            "currency_base": "TRY",
            "macro": {
                "policy_rate_pct": None,
                "cpi_yoy_pct": None,
                "core_cpi_yoy_pct": None,
                "source": "TCMB / TÜİK",
                "as_of_date": today_str,
            },
            "bist_equities": [],
            "tefas_funds": [],
            "gold": {
                "gram_try": None,
                "gram_buy_try": None,
                "gram_sell_try": None,
                "spread_pct": None,
                "ounce_usd": None,
                "bank_gold_spread_pct": None,
                "gold_fund_ref_code": None,
                "source": "Piyasa Beslemesi",
                "as_of_date": today_str,
            },
            "fx": [],
            "time_deposits": [],
        }

    data["schema_version"] = data.get("schema_version") or "1.0.0"
    data["currency_base"] = "TRY"
    data["snapshot_period"] = now.strftime("%Y-%m")
    data["generated_at"] = now.isoformat(timespec="seconds")

    fx_entries, gold_patch = fetch_fx_and_gold(today_str)

    if fx_entries:
        data["fx"] = fx_entries

    if gold_patch:
        existing_gold = data.get("gold") if isinstance(data.get("gold"), dict) else {}
        data["gold"] = {
            **existing_gold,
            **gold_patch,
        }

    missing = compute_missing_fields(data)
    warnings: list[str] = []
    if missing:
        warnings.append(
            "Eksik veri alanları nedeniyle güvenli mod aktif; canlı kaynak bağlanana kadar kesin alım sinyali üretilmemelidir."
        )

    data["data_quality"] = {
        "is_complete": len(missing) == 0,
        "missing_fields": missing,
        "warnings": warnings,
    }

    with SNAPSHOT_PATH.open("w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")

    print(
        f"Guncellendi: period={data['snapshot_period']} "
        f"fx_count={len(data.get('fx') or [])} "
        f"gold_gram_try={(data.get('gold') or {}).get('gram_try')} "
        f"is_complete={data['data_quality']['is_complete']} "
        f"missing={missing}"
    )


if __name__ == "__main__":
    main()
