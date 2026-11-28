#!/usr/bin/env python3
"""审计并升级 ETF 数据文件的数据质量结构。"""

import importlib.util
import json
import os
import sys


def load_fetch_data_module():
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fetch_data.py")
    spec = importlib.util.spec_from_file_location("fetch_data_audit", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def data_path():
    return os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "docs",
        "data",
        "etf_shares.json",
    )


def upgrade_data(filepath: str = None) -> dict:
    module = load_fetch_data_module()
    filepath = filepath or data_path()
    with open(filepath, "r", encoding="utf-8") as handle:
        data = json.load(handle)

    data.setdefault("records", {})
    data.setdefault("core_fund_records", {})
    data.setdefault("fund_records", {})
    data.setdefault("fund_quality", {})
    meta = data.setdefault("_meta", {})

    converted_dates = 0
    for date_key, core_funds in data["core_fund_records"].items():
        if date_key in data["fund_records"]:
            continue
        fund_records = {}
        for code, fund in core_funds.items():
            fund_records[code] = {
                "code": code,
                "name": fund.get("name", module.CORE_ETFS.get(code, {}).get("name", code)),
                "exchange": module.exchange_for_code(code),
                "shares": fund.get("shares"),
                "target": fund.get("target") or module.CORE_ETFS.get(code, {}).get("target"),
                "match_source": "code",
                "nav": fund.get("nav"),
                "aum": fund.get("aum"),
            }
        data["fund_records"][date_key] = fund_records
        converted_dates += 1

    for date_key, core_funds in data["core_fund_records"].items():
        fund_records = data["fund_records"].get(date_key, {})
        exchanges = {"SSE": False, "SZSE": False}
        for fund in fund_records.values():
            exchange = fund.get("exchange")
            if exchange in exchanges:
                exchanges[exchange] = True
        data["fund_quality"][date_key] = module.build_fund_quality(
            date_key,
            exchanges,
            fund_records,
            data["records"].get(date_key, {}),
            [],
        )

    data["fund_records"] = dict(sorted(data["fund_records"].items()))
    data["fund_quality"] = dict(sorted(data["fund_quality"].items()))
    meta["data_model"] = "fund-detail-v1"
    meta["core_funds"] = sorted(module.CORE_ETFS)
    meta["share_adjustments"] = module.CORE_SHARE_ADJUSTMENTS
    meta["raw_detail_scope"] = meta.get("raw_detail_scope") or "core_only_upgrade"

    with open(filepath, "w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2, allow_nan=False)

    return {
        "file": filepath,
        "core_dates": len(data["core_fund_records"]),
        "converted_dates": converted_dates,
        "fund_dates": len(data["fund_records"]),
        "quality_dates": len(data["fund_quality"]),
    }


def audit_data(filepath: str = None) -> dict:
    module = load_fetch_data_module()
    filepath = filepath or data_path()
    with open(filepath, "r", encoding="utf-8") as handle:
        data = json.load(handle)

    core_records = data.get("core_fund_records", {})
    fund_records = data.get("fund_records", {})
    quality = data.get("fund_quality", {})
    incomplete_dates = []
    missing_codes = {}
    nav_missing_codes = {}

    for date_key, funds in core_records.items():
        missing = sorted(set(module.CORE_ETFS) - set(funds))
        nav_missing = sorted(
            code
            for code in module.CORE_ETFS
            if code in funds and funds[code].get("nav") is None
        )
        if missing or nav_missing:
            incomplete_dates.append(date_key)
        if missing:
            missing_codes[date_key] = missing
        if nav_missing:
            nav_missing_codes[date_key] = nav_missing

    latest_core_date = max(core_records, default=None)
    latest_core = core_records.get(latest_core_date, {}) if latest_core_date else {}
    latest_targets = data.get("records", {}).get(latest_core_date, {})
    consistency_issues = []
    for code, definition in module.CORE_ETFS.items():
        fund = latest_core.get(code)
        target = latest_targets.get(definition["target"])
        if fund and target and target.get("shares") is not None and fund.get("shares") is not None:
            if float(target["shares"]) + 1e-6 < float(fund["shares"]):
                consistency_issues.append(code)

    latest_complete = latest_core_date in core_records and not missing_codes.get(latest_core_date) and not nav_missing_codes.get(latest_core_date)
    news_comparison = calculate_news_comparison(core_records, module)
    report = {
        "last_update": data.get("last_update"),
        "core_dates": len(core_records),
        "fund_detail_dates": len(fund_records),
        "quality_dates": len(quality),
        "latest_core_date": latest_core_date,
        "latest_core_complete": latest_complete,
        "latest_core_missing": missing_codes.get(latest_core_date, []),
        "latest_core_nav_missing": nav_missing_codes.get(latest_core_date, []),
        "incomplete_date_count": len(incomplete_dates),
        "incomplete_dates": incomplete_dates[-20:],
        "510500_latest_shares": latest_core.get("510500", {}).get("shares"),
        "中证500_latest_shares": latest_targets.get("中证500", {}).get("shares"),
        "index_consistency_issues": consistency_issues,
        "news_comparison": news_comparison,
        "unmatched_latest": data.get("_meta", {}).get("last_unmatched"),
    }

    print("ETF 数据审计")
    print("=" * 50)
    for key, value in report.items():
        if key not in ("incomplete_dates", "unmatched_latest"):
            print(f"{key}: {value}")
    print(f"最近不完整日期: {', '.join(report['incomplete_dates']) or '无'}")
    comparison = report["news_comparison"]
    if comparison.get("available"):
        print(
            f"新闻口径: {comparison['start']} ~ {comparison['end']}，"
            f"份额变化 {comparison['share_change']} 亿份（报道约 2241，"
            f"差 {comparison['share_diff']}），"
            f"净申购估算 {comparison['amount_estimate']} 亿元（报道 6759.6，"
            f"差 {comparison['amount_diff']}）"
        )
    return report


def calculate_news_comparison(core_records: dict, module) -> dict:
    """按财联社 2026-09-01 至 2026-11-26 的 57 日口径复核核心样本。"""
    dates = sorted(core_records)
    try:
        start_index = next(i for i, value in enumerate(dates) if value >= "2026-09-01")
        end_index = dates.index("2026-11-26")
    except (StopIteration, ValueError):
        return {"available": False}

    if start_index == 0:
        return {"available": False}

    share_change = 0.0
    amount = 0.0
    aum_change = 0.0
    for index in range(start_index, end_index + 1):
        previous = core_records[dates[index - 1]]
        current = core_records[dates[index]]
        for code in module.CORE_ETFS:
            prev_fund = previous.get(code)
            current_fund = current.get(code)
            if not prev_fund or not current_fund:
                return {"available": False}
            prev_shares = prev_fund.get("shares")
            current_shares = current_fund.get("shares")
            nav = current_fund.get("nav")
            if prev_shares is None or current_shares is None or nav is None:
                return {"available": False}
            daily_share = float(current_shares) - float(prev_shares)
            share_change += daily_share
            amount += daily_share * float(nav)
            aum_change += float(current_fund.get("aum") or 0) - float(prev_fund.get("aum") or 0)

    return {
        "available": True,
        "start": dates[start_index],
        "baseline": dates[start_index - 1],
        "end": dates[end_index],
        "trading_days": end_index - start_index + 1,
        "share_change": round(share_change, 4),
        "amount_estimate": round(amount, 2),
        "aum_change": round(aum_change, 2),
        "news_share_target": 2241.0,
        "news_amount_target": 6759.6,
        "share_diff": round(share_change - 2241.0, 4),
        "amount_diff": round(amount - 6759.6, 2),
    }


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "audit"
    if mode == "upgrade":
        result = upgrade_data()
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        audit_data()
