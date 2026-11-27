#!/usr/bin/env python3
"""
ETF 份额历史数据回填脚本
从上海证券交易所和深圳证券交易所获取历史 ETF 份额数据，
按标的汇总，建立初始数据文件。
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
    返回: {date_key(YYYY-MM-DD): {target: shares_yi}}
    """
    result = {}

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
                    aggregated = aggregate_by_target(group)
                    yi_data = {t: shares_to_yi(s) for t, s in aggregated.items()}
                    if yi_data:
                        result[date_key] = yi_data
                print(f"  获取到 {len(df)} 条数据，覆盖 {len(result)} 个日期")
            else:
                print("  未获取到数据")
        except Exception as e:
            print(f"  回填失败: {e}")

        chunk_start = chunk_end + datetime.timedelta(days=1)
        time.sleep(1)

    return result


def backfill_sse(start_date: str, end_date: str) -> dict[str, dict[str, float]]:
    """
    回填上交所历史数据。
    上交所API只支持单日查询，需要逐日循环。
    start_date/end_date: YYYYMMDD 格式
    返回: {date_key(YYYY-MM-DD): {target: shares_yi}}
    """
    result = {}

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
            aggregated = aggregate_by_target(df)
            yi_data = {t: shares_to_yi(s) for t, s in aggregated.items()}
            if yi_data:
                result[date_key] = yi_data

        current += datetime.timedelta(days=1)
        time.sleep(0.3)

    return result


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
    szse_data = backfill_szse(start_date, end_date)
    print(f"深交所回填完成，获取 {len(szse_data)} 个日期的数据")

    # 再回填上交所
    print("\n[2/2] 回填上交所数据...")
    sse_data = backfill_sse(start_date, end_date)
    print(f"上交所回填完成，获取 {len(sse_data)} 个日期的数据")

    # 合并数据。已存在日期的份额已经是两所合计值，重跑时保留已有标的，
    # 只补充记录中尚未出现的标的，避免重复累加历史份额。
    print("\n合并数据...")
    data = load_data(filepath)
    source_dates = sorted(set(szse_data) | set(sse_data))
    existing_dates = set(data["records"])
    new_dates = 0

    for date_key in source_dates:
        combined_targets = set(szse_data.get(date_key, {})) | set(sse_data.get(date_key, {}))
        date_record = data["records"].setdefault(date_key, {})
        if date_key not in existing_dates:
            new_dates += 1
        for target in combined_targets:
            if target in date_record:
                continue
            shares = szse_data.get(date_key, {}).get(target, 0) + sse_data.get(date_key, {}).get(target, 0)
            date_record[target] = {"shares": shares, "nav": None, "aum": None}

    # 用代表 ETF 的历史净值填补/校正所选日期的净值，避免把当前净值
    # 错误地套到所有历史日期。已存在的份额保持不变。
    date_keys_to_refresh = [date_key for date_key in source_dates if date_key in data["records"]]
    targets_to_refresh = {
        target
        for date_key in date_keys_to_refresh
        for target in data["records"][date_key]
    }
    print(f"\n回填 {len(targets_to_refresh)} 个标的在所选日期内的历史净值...")
    for target in sorted(targets_to_refresh):
        nav_history = fetch_target_nav_history(target, date_keys_to_refresh)
        for date_key, nav in nav_history.items():
            rec = data["records"].get(date_key, {}).get(target)
            if rec is not None:
                rec["nav"] = round(nav, 4)
                if rec.get("shares") is not None:
                    rec["aum"] = round(rec["shares"] * rec["nav"], 2)

    all_targets = {
        target
        for date_data in data["records"].values()
        for target in date_data
    }

    # 按日期排序
    sorted_records = dict(sorted(data["records"].items()))
    data["records"] = sorted_records
    data["last_update"] = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    total_dates = len(data["records"])

    print(f"\n回填完成！")
    print(f"  总日期数: {total_dates}")
    print(f"  新增日期: {new_dates}（已有份额不重复累加）")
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
