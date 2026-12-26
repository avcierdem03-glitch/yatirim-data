import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

TZ_TR = timezone(timedelta(hours=3))
SNAPSHOT_PATH = Path("market_snapshot.json")


def compute_missing_fields(data: dict) -> list[str]:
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
        f"Güncellendi: period={data['snapshot_period']} "
        f"generated_at={data['generated_at']} "
        f"is_complete={data['data_quality']['is_complete']} "
        f"missing={missing}"
    )


if __name__ == "__main__":
    main()
