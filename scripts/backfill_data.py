#!/usr/bin/env python3
"""
ETF 份额历史数据回填脚本
从上海证券交易所和深圳证券交易所获取历史 ETF 份额数据，
先按基金代码保存原始明细，再生成指数汇总和质量状态。
"""

import json
import os
import sys
import datetime
import time
import traceback

import akshare as ak
import pandas as pd

# 导入 fetch_data 的核心逻辑
import importlib.util
spec = importlib.util.spec_from_file_location(
    "fetch_data",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "fetch_data.py")
)
fetch_data_mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fetch_data_mod)

match_target = fetch_data_mod.match_target
aggregate_by_target = fetch_data_mod.aggregate_by_target
shares_to_yi = fetch_data_mod.shares_to_yi
fetch_szse_data = fetch_data_mod.fetch_szse_data
load_data = fetch_data_mod.load_data
save_data = fetch_data_mod.save_data
fetch_target_nav_history = fetch_data_mod.fetch_target_nav_history
fetch_fund_nav_history = fetch_data_mod.fetch_fund_nav_history
fetch_core_funds = fetch_data_mod.extract_core_funds
extract_fund_records_from_frame = fetch_data_mod.extract_fund_records_from_frame
aggregate_targets_from_fund_records = fetch_data_mod.aggregate_targets_from_fund_records
extract_core_funds_from_records = fetch_data_mod.extract_core_funds_from_records
build_fund_quality = fetch_data_mod.build_fund_quality
merge_fund_record_sets = fetch_data_mod.merge_fund_record_sets
CORE_ETFS = fetch_data_mod.CORE_ETFS
CORE_SHARE_ADJUSTMENTS = fetch_data_mod.CORE_SHARE_ADJUSTMENTS
TARGET_KEYWORDS = fetch_data_mod.TARGET_KEYWORDS
EXCLUDE_KEYWORDS = fetch_data_mod.EXCLUDE_KEYWORDS


def normalize_date(value: str) -> str:
    """将 YYYY-MM-DD 或 YYYYMMDD 日期统一成交易所 API 所需格式。"""
    for date_format in ("%Y-%m-%d", "%Y%m%d"):
        try:
            return datetime.datetime.strptime(value, date_format).strftime("%Y%m%d")
        except ValueError:
            continue
    raise ValueError(f"无效日期 {value!r}，请使用 YYYY-MM-DD 或 YYYYMMDD 格式")


def backfill_szse(start_date: str, end_date: str) -> dict[str, dict[str, float]]:
    """
    回填深交所历史数据。
    start_date/end_date: YYYYMMDD 格式
    深交所API限制每次查询不超过6个月；采用90天分段，降低单次响应过大的风险。
    返回基金级明细和未匹配清单，指数聚合稍后由基金级明细生成。
    """
    funds = {}
    unmatched = {}

    start = datetime.datetime.strptime(start_date, "%Y%m%d")
    end = datetime.datetime.strptime(end_date, "%Y%m%d")

    chunk_start = start
    while chunk_start <= end:
        chunk_end = min(chunk_start + datetime.timedelta(days=89), end)
        chunk_start_str = chunk_start.strftime("%Y%m%d")
        chunk_end_str = chunk_end.strftime("%Y%m%d")

        print(f"正在回填深交所数据: {chunk_start_str} ~ {chunk_end_str}")

        try:
            df = ak.fund_scale_daily_szse(
                start_date=chunk_start_str,
                end_date=chunk_end_str,
                symbol="ETF"
            )
            if df is not None and len(df) > 0:
                for date_val, group in df.groupby("日期"):
                    date_key = pd.Timestamp(date_val).strftime("%Y-%m-%d")
                    day_funds, day_unmatched = extract_fund_records_from_frame("SZSE", group)
                    if day_funds:
                        funds[date_key] = day_funds
                    if day_unmatched:
                        unmatched[date_key] = day_unmatched
                print(f"  获取到 {len(df)} 条数据，覆盖 {len(funds)} 个日期")
            else:
                print("  未获取到数据")
        except Exception as e:
            print(f"  回填失败: {e}")

        chunk_start = chunk_end + datetime.timedelta(days=1)
        time.sleep(1)

    return {"funds": funds, "unmatched": unmatched}


def backfill_sse(start_date: str, end_date: str) -> dict[str, dict[str, float]]:
    """
    回填上交所历史数据。
    上交所API只支持单日查询，需要逐日循环。
    start_date/end_date: YYYYMMDD 格式
    返回基金级明细和未匹配清单，指数聚合稍后由基金级明细生成。
    """
    funds = {}
    unmatched = {}

    start = datetime.datetime.strptime(start_date, "%Y%m%d")
    end = datetime.datetime.strptime(end_date, "%Y%m%d")

    current = start
    total_days = (end - start).days + 1
    processed = 0

    while current <= end:
        processed += 1
        # 跳过周末
        if current.weekday() >= 5:
            current += datetime.timedelta(days=1)
            continue

        date_api = current.strftime("%Y%m%d")
        date_key = current.strftime("%Y-%m-%d")

        if processed % 10 == 0:
            print(f"  [{processed}/{total_days}] 正在回填上交所数据: {date_api}")

        df = pd.DataFrame(columns=["基金代码", "基金简称", "基金份额"])
        for attempt in range(3):
            try:
                raw_df = ak.fund_etf_scale_sse(date=date_api)
                if raw_df is not None and len(raw_df) > 0:
                    df = raw_df[["基金代码", "基金简称", "基金份额"]].copy()
                break
            except Exception as e:
                error_text = str(e)
                # AkShare 将休市/无日报日期解析为空表时会抛列名错误；这类日期无需重试。
                if "are in the [columns]" in error_text:
                    break
                if attempt < 2:
                    print(f"  [warn] 上交所 {date_api} 请求失败，{attempt + 1}/2 次重试: {e}")
                    time.sleep(1.5 * (attempt + 1))
                else:
                    print(f"  [warn] 上交所 {date_api} 重试后仍失败，跳过: {e}")

        if len(df) > 0:
            day_funds, day_unmatched = extract_fund_records_from_frame("SSE", df)
            if day_funds:
                funds[date_key] = day_funds
            if day_unmatched:
                unmatched[date_key] = day_unmatched

        current += datetime.timedelta(days=1)
        time.sleep(0.3)

    return {"funds": funds, "unmatched": unmatched}


def backfill_all(start_date: str, end_date: str, filepath: str = None):
    """
    回填所有历史数据，合并深交所和上交所。
    """
    start_date = normalize_date(start_date)
    end_date = normalize_date(end_date)
    if start_date > end_date:
        raise ValueError("开始日期不能晚于结束日期")

    if filepath is None:
        filepath = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "docs", "data", "etf_shares.json"
        )

    print(f"开始回填历史数据: {start_date} ~ {end_date}")
    print("=" * 50)

    # 先回填深交所
    print("\n[1/2] 回填深交所数据...")
    szse_result = backfill_szse(start_date, end_date)
    szse_data = szse_result["funds"]
    print(f"深交所回填完成，获取 {len(szse_data)} 个日期的基金明细")

    # 再回填上交所
    print("\n[2/2] 回填上交所数据...")
    sse_result = backfill_sse(start_date, end_date)
    sse_data = sse_result["funds"]
    print(f"上交所回填完成，获取 {len(sse_data)} 个日期的基金明细")

    # 仅在两个交易所均返回数据时覆盖聚合份额，修正简称漏匹配造成的历史偏差。
    print("\n合并数据...")
    data = load_data(filepath)
    # 两个交易所都返回的交易日才可用于覆盖原始汇总，避免把单所数据当全市场。
    complete_dates = sorted(set(szse_data) & set(sse_data))
    existing_dates = set(data["records"])
    new_dates = 0

    fund_records = data.setdefault("fund_records", {})
    core_records = data.setdefault("core_fund_records", {})
    quality_records = data.setdefault("fund_quality", {})
    for date_key in complete_dates:
        merged_funds, conflicts = merge_fund_record_sets(
            szse_data.get(date_key, {}),
            sse_data.get(date_key, {}),
        )
        fund_records[date_key] = merged_funds

        date_record = aggregate_targets_from_fund_records(merged_funds)
        old_record = data["records"].get(date_key, {})
        for special_target in ("白银",):
            if special_target not in date_record and isinstance(old_record.get(special_target), dict):
                date_record[special_target] = dict(old_record[special_target])
        if date_key not in existing_dates:
            new_dates += 1
        data["records"][date_key] = date_record
        core_records[date_key] = extract_core_funds_from_records(merged_funds)

    # 逐基金一次获取整段历史净值，再回填到其出现过的日期，避免代表基金净值
    # 被套到同一指数下其他产品上。
    date_keys_to_refresh = complete_dates
    unique_codes = sorted({
        code
        for date_key in date_keys_to_refresh
        for code in fund_records.get(date_key, {})
    })
    print(f"\n回填 {len(unique_codes)} 只 ETF 的产品级历史净值...")
    for code in unique_codes:
        definition = CORE_ETFS.get(code, {})
        label = definition.get("name") or code
        nav_history = fetch_fund_nav_history(code, date_keys_to_refresh, label=label)
        for date_key, nav in nav_history.items():
            fund = fund_records.get(date_key, {}).get(code)
            if fund is not None:
                fund["nav"] = round(nav, 4)
                fund["aum"] = round(fund["shares"] * fund["nav"], 2)

    # 净值补齐后重算指数汇总和核心明细，AUM 由各基金 AUM 求和。
    for date_key in complete_dates:
        merged_funds = fund_records.get(date_key, {})
        date_record = aggregate_targets_from_fund_records(merged_funds)
        old_record = data["records"].get(date_key, {})
        for special_target in ("白银",):
            if special_target not in date_record and isinstance(old_record.get(special_target), dict):
                date_record[special_target] = dict(old_record[special_target])
        data["records"][date_key] = date_record
        core_records[date_key] = extract_core_funds_from_records(merged_funds)

        day_unmatched = []
        for exchange in ("SSE", "SZSE"):
            day_unmatched.extend(
                (sse_result if exchange == "SSE" else szse_result)
                .get("unmatched", {})
                .get(date_key, [])
            )
        quality_records[date_key] = build_fund_quality(
            date_key,
            {
                "SSE": date_key in sse_data,
                "SZSE": date_key in szse_data,
            },
            merged_funds,
            date_record,
            day_unmatched,
        )

    all_targets = {
        target
        for date_data in data["records"].values()
        for target in date_data
    }

    # 按日期排序
    sorted_records = dict(sorted(data["records"].items()))
    data["records"] = sorted_records
    data["fund_records"] = dict(sorted(fund_records.items()))
    data["core_fund_records"] = dict(sorted(core_records.items()))
    data["fund_quality"] = dict(sorted(quality_records.items()))
    meta = data.setdefault("_meta", {})
    meta["data_model"] = "fund-detail-v1"
    meta["core_funds"] = sorted(CORE_ETFS)
    meta["share_adjustments"] = CORE_SHARE_ADJUSTMENTS
    data["last_update"] = fetch_data_mod.beijing_now().strftime("%Y-%m-%d %H:%M:%S")

    total_dates = len(data["records"])

    print(f"\n回填完成！")
    print(f"  总日期数: {total_dates}")
    print(f"  校正交易日: {len(complete_dates)}")
    print(f"  新增日期: {new_dates}")
    print(f"  基金级明细日期: {len(fund_records)}")
    print(f"  核心ETF明细日期: {len(core_records)}")
    print(f"  覆盖标的: {sorted(all_targets)}")

    save_data(filepath, data)
    print(f"数据已保存到 {filepath}")


if __name__ == "__main__":
    if len(sys.argv) == 3:
        start, end = sys.argv[1], sys.argv[2]
    elif len(sys.argv) == 1:
        end = datetime.datetime.now().strftime("%Y%m%d")
        start_dt = datetime.datetime.now() - datetime.timedelta(days=90)
        start = start_dt.strftime("%Y%m%d")
        print(f"未指定日期范围，默认回填最近3个月: {start} ~ {end}")
    else:
        print("用法: python scripts/backfill_data.py <开始日期> <结束日期>")
        print("日期格式: YYYY-MM-DD 或 YYYYMMDD")
        sys.exit(2)

    try:
        backfill_all(start, end)
    except ValueError as e:
        print(f"日期参数错误: {e}")
        sys.exit(2)
