#!/usr/bin/env python3
"""
ETF 份额数据获取脚本
从上海证券交易所和深圳证券交易所获取每日 ETF 份额数据，
按基金代码保存交易所、份额和净值明细，再由明细生成指数汇总，
存储为 JSON 文件供前端展示。同时记录未匹配代码和日度质量状态。
"""

import json
import os
import sys
import datetime
import time
import traceback

# 在 import akshare 之前先抑制 tqdm 进度条
os.environ['TQDM_DISABLE'] = '1'

# 重定向 tqdm 进度条输出
import tqdm
class _NullIO:
    def write(self, *a, **k): pass
    def flush(self, *a, **k): pass

# Monkey-patch tqdm.tqdm
import io
_orig_tqdm = tqdm.tqdm
def _silent_tqdm(iterable=None, *args, **kwargs):
    kwargs['disable'] = True
    kwargs['file'] = _NullIO()
    if iterable is not None:
        return _orig_tqdm(iterable, *args, **kwargs)
    return _orig_tqdm(*args, **kwargs)
tqdm.tqdm = _silent_tqdm

# 抑制 ak 内部可能用到的进度条
try:
    import akshare as ak
    import pandas as pd
except Exception as e:
    print(f"导入 akshare 失败: {e}")
    sys.exit(1)


BEIJING_TZ = datetime.timezone(datetime.timedelta(hours=8))
NAV_CACHE = {}


def beijing_now() -> datetime.datetime:
    """返回北京时间，避免 Actions 运行环境的 UTC 日期造成错位。"""
    return datetime.datetime.now(BEIJING_TZ)


# ============================================================
# 标的映射配置：标的名称 → 匹配关键词列表
# 匹配顺序：更具体的关键词优先，避免子串冲突
# ============================================================
TARGET_KEYWORDS = [
    # 科创系列（更具体的先匹配）—— 注意：含"科创"的优先于"芯片"/"半导体"
    ("科创半导体", ["科创半导体", "科创半导"]),
    ("科创芯片", ["科创芯片", "芯片科创", "科创芯", "科创板芯"]),
    ("科创100", ["科创100"]),
    ("科创50", ["科创50", "科创板50", "科创五零", "50科创", "科创50E", "科创50基", "科创50增", "科创50指", "上证科创", "科创指数"]),
    # 双创
    ("双创50", ["双创50", "双创"]),
    # A500 vs 500 冲突处理
    ("中证A500", ["中证A500", "A500"]),
    # 1000 vs 500 冲突处理
    ("中证1000", ["中证1000"]),
    ("中证500", ["中证500"]),
    ("沪深300", ["沪深300"]),
    ("上证50", ["上证50"]),
    # 创业板
    ("创业板指", ["创业板指", "创业板"]),
    # 深证100
    ("深证100", ["深证100"]),
    # 国证2000
    ("国证2000", ["国证2000"]),
    # 商品 ETF
    ("黄金", ["黄金"]),
    # 白银: 包括 国投白银LOF(161226) 等
    ("白银", ["白银"]),
    # 机器人: 多个机器人主题ETF合并（机器人ETF华夏/南方/天弘/景顺等）
    ("机器人", ["机器人"]),
    # 行业/主题 ETF
    # 创新药: 含"创新药"或"医药创新"
    ("创新药", ["创新药", "医药创新", "HK创新药", "港股创新药", "创新药企", "港股通创新药"]),
    # 有色金属: 必须含"有色"且不能是"工业有色"等子分类
    # 简单方案：含"有色"且不含"工业"
    ("有色金属", ["有色"]),
    # 光伏
    ("光伏", ["光伏"]),
    # 半导体: 含"半导体"但不含"科创"
    ("半导体", ["半导体"]),
    # 芯片: 含"芯片"但不含"科创"
    ("芯片", ["芯片"]),
]

# 排除关键词：这些基金不是直接的ETF
# 注意：LOF 不再排除，因为国投白银LOF(161226)需要被纳入白银标的
EXCLUDE_KEYWORDS = ["联接", "增强"]

# 新闻对照样本：按基金代码固定 9 只产品，避免简称变化造成漏计。
CORE_ETFS = {
    "510300": {"name": "沪深300ETF华泰柏瑞", "target": "沪深300"},
    "510310": {"name": "沪深300ETF易方达", "target": "沪深300"},
    "510330": {"name": "沪深300ETF华夏", "target": "沪深300"},
    "159919": {"name": "沪深300ETF嘉实", "target": "沪深300"},
    "510050": {"name": "上证50ETF华夏", "target": "上证50"},
    "510500": {"name": "中证500ETF南方", "target": "中证500"},
    "512100": {"name": "中证1000ETF南方", "target": "中证1000"},
    "159915": {"name": "创业板ETF易方达", "target": "创业板指"},
    "588000": {"name": "科创50ETF华夏", "target": "科创50"},
}

# 已公告的份额合并/拆分。金额估算时仅调整前一日份额，不修改原始份额变化。
CORE_SHARE_ADJUSTMENTS = {
    "510310": {
        "2024-09-20": 0.49977589,
    },
}

# 优先级排除：当名称同时匹配多个标的时，某些特定组合优先排除其他
NEGATIVE_KEYWORDS = {
    "有色金属": ["工业"],  # 工业有色不算"有色金属"标的
    "半导体": [],          # 半导体
    "芯片": [],
    "机器人": [],          # 机器人
}


def match_target(name: str) -> str | None:
    """
    根据ETF名称匹配所属标的。
    按优先级顺序匹配，返回第一个匹配的标的名称。
    排除联接基金等。
    """
    # 先检查排除条件
    for kw in EXCLUDE_KEYWORDS:
        if kw in name:
            return None

    # 按优先级顺序匹配
    for target, keywords in TARGET_KEYWORDS:
        # 检查负向关键词
        neg_kws = NEGATIVE_KEYWORDS.get(target, [])
        skip = False
        for neg in neg_kws:
            if neg in name:
                skip = True
                break
        if skip:
            continue

        for kw in keywords:
            if kw in name:
                return target
    return None


def normalize_fund_code(value) -> str:
    """统一交易所代码格式，兼容数值列被读成 510300.0 的情况。"""
    if pd.isna(value):
        return ""
    code = str(value).strip()
    if code.endswith(".0"):
        code = code[:-2]
    return code.zfill(6) if code.isdigit() else code


def _fetch_exchange_data(exchange: str, fetcher, date_str: str) -> pd.DataFrame:
    """重试交易所日报请求；接口异常最终抛出，避免把网络故障误判为休市。"""
    columns = ["基金代码", "基金简称", "基金份额"]
    attempts = 3
    for attempt in range(1, attempts + 1):
        try:
            df = fetcher()
            if df is None or len(df) == 0:
                print(f"[info] {exchange}在 {date_str} 没有日报数据", flush=True)
                return pd.DataFrame(columns=columns)
            return df[columns].copy()
        except Exception as e:
            detail = str(e)
            last_error = e

        print(f"[warn] 获取{exchange}数据第 {attempt}/{attempts} 次失败 ({date_str}): {detail}", flush=True)
        if attempt < attempts:
            time.sleep(attempt * 2)
        else:
            raise RuntimeError(f"获取{exchange} {date_str} 数据连续失败 {attempts} 次") from last_error
    return pd.DataFrame(columns=columns)


def fetch_sse_data(date_str: str) -> pd.DataFrame:
    """
    获取上海证券交易所 ETF 份额日报数据。
    date_str: YYYYMMDD 格式
    返回 DataFrame: 基金代码, 基金简称, 基金份额
    """
    return _fetch_exchange_data(
        "上交所", lambda: ak.fund_etf_scale_sse(date=date_str), date_str
    )


def fetch_szse_data(date_str: str) -> pd.DataFrame:
    """
    获取深圳证券交易所 ETF 份额日报数据。
    date_str: YYYYMMDD 格式
    返回 DataFrame: 基金代码, 基金简称, 基金份额
    """
    return _fetch_exchange_data(
        "深交所",
        lambda: ak.fund_scale_daily_szse(
            start_date=date_str, end_date=date_str, symbol="ETF"
        ),
        date_str,
    )


def fetch_em_spot_data() -> pd.DataFrame:
    """
    使用东方财富实时ETF数据作为备选数据源。
    返回 DataFrame: 代码, 名称, 最新份额
    """
    try:
        df = ak.fund_etf_spot_em()
        if df is not None and len(df) > 0:
            result = df[["代码", "名称", "最新份额"]].copy()
            result.columns = ["基金代码", "基金简称", "基金份额"]
            return result
    except Exception as e:
        print(f"[warn] 获取东方财富ETF数据失败: {e}")
    return pd.DataFrame(columns=["基金代码", "基金简称", "基金份额"])


def aggregate_by_target(df: pd.DataFrame) -> dict[str, float]:
    """
    将 ETF 数据按标的汇总，同一标的所有不同基金公司的ETF份额求和。
    返回 dict: {标的名称: 总份额(份)}

    支持两种方式：
    1. 名称关键词匹配（TARGET_KEYWORDS）
    2. 直接通过基金代码匹配（CODE_TO_TARGET）—— 处理特殊简称
    """
    result = {}

    # 先建立 code -> target 的快速查找表
    code_to_target = {}
    for code, target in CODE_TO_TARGET.items():
        code_to_target[str(code)] = target

    for _, row in df.iterrows():
        code = normalize_fund_code(row["基金代码"])
        name = str(row["基金简称"])
        shares = row["基金份额"]

        # 跳过空值
        if pd.isna(shares) or shares == 0:
            continue

        target, _ = resolve_fund_target(code, name)

        if target is None:
            continue

        # 求和
        if target in result:
            result[target] += float(shares)
        else:
            result[target] = float(shares)

    return result


# 直接通过基金代码映射到标的（处理简称模糊的情况）
# 比如 510050 在 SSE 中叫 "50ETF"
CODE_TO_TARGET = {
    "510050": "上证50",     # 50ETF (华夏上证50ETF)
    "510100": "上证50",     # SZ50ETF (实际上跟踪上证50)
    "510710": "上证50",     # 上50ETF
    "510600": "上证50",     # 沪50ETF
    "510850": "上证50",     # 工银上50
    "510190": "上证50",     # 上证50基
    "510800": "上证50",     # 上证50
    "510300": "沪深300",
    "510310": "沪深300",
    "510330": "沪深300",
    "159919": "沪深300",
    "510500": "中证500",
    "512100": "中证1000",
    "159915": "创业板指",
    "588000": "科创50",
}


def exchange_for_code(code: str) -> str | None:
    """根据基金代码推断交易所，用于升级缺少来源字段的旧数据。"""
    if not code:
        return None
    if code.startswith(("159", "161", "163", "164", "165", "166", "167", "168", "169")):
        return "SZSE"
    if code.startswith(("510", "511", "512", "513", "515", "516", "517", "518", "560", "561", "562", "563", "588", "589")):
        return "SSE"
    return None


def resolve_fund_target(code: str, name: str) -> tuple[str | None, str | None]:
    """按基金代码优先匹配指数；代码未配置时才允许用简称兜底。"""
    target = CODE_TO_TARGET.get(code)
    if target:
        return target, "code"
    target = match_target(name)
    if target:
        return target, "name"
    return None, None


def extract_fund_records_from_frame(
    exchange: str,
    frame: pd.DataFrame,
) -> tuple[dict[str, dict], list[dict]]:
    """提取跟踪范围内 ETF 的基金级原始明细，同时记录未匹配代码。

    返回 (fund_records, unmatched)。fund_records 的 key 为基金代码，
    份额单位已转换为亿份；exchange 使用稳定的 SSE/SZSE 标识。
    """
    funds = {}
    unmatched = []
    seen_codes = set()

    for _, row in frame.iterrows():
        code = normalize_fund_code(row.get("基金代码"))
        name = str(row.get("基金简称") or "").strip()
        shares = pd.to_numeric(row.get("基金份额"), errors="coerce")

        if not code:
            if name:
                unmatched.append({"code": "", "name": name, "exchange": exchange, "reason": "empty_code"})
            continue
        if code in seen_codes:
            continue
        seen_codes.add(code)

        if pd.isna(shares) or shares <= 0:
            unmatched.append({"code": code, "name": name, "exchange": exchange, "reason": "invalid_shares"})
            continue

        target, match_source = resolve_fund_target(code, name)
        if not target:
            unmatched.append({"code": code, "name": name, "exchange": exchange, "reason": "unmatched_name"})
            continue

        funds[code] = {
            "code": code,
            "name": name or CORE_ETFS.get(code, {}).get("name", code),
            "exchange": exchange,
            "shares": shares_to_yi(float(shares)),
            "target": target,
            "match_source": match_source,
            "nav": None,
            "aum": None,
        }

    return funds, unmatched


def aggregate_targets_from_fund_records(fund_records: dict[str, dict]) -> dict[str, dict]:
    """由基金级明细生成指数汇总，AUM 使用逐基金 AUM 求和。"""
    result = {}
    for fund in fund_records.values():
        target = fund.get("target")
        if not target:
            continue
        target_data = result.setdefault(
            target,
            {"shares": 0.0, "nav": None, "aum": 0.0},
        )
        shares = fund.get("shares")
        aum = fund.get("aum")
        if shares is None:
            continue
        target_data["shares"] = round(target_data["shares"] + float(shares), 4)
        if aum is not None:
            target_data["aum"] = round((target_data.get("aum") or 0.0) + float(aum), 2)

    for target_data in result.values():
        if target_data.get("aum") is not None and target_data["shares"]:
            target_data["nav"] = round(target_data["aum"] / target_data["shares"], 4)
        else:
            target_data["aum"] = None
    return result


def extract_core_funds_from_records(fund_records: dict[str, dict]) -> dict[str, dict]:
    """从基金级明细提取固定 9 只核心 ETF，保留交易所来源字段。"""
    result = {}
    for code, definition in CORE_ETFS.items():
        fund = fund_records.get(code)
        if not fund:
            continue
        result[code] = {
            "name": definition["name"],
            "target": definition["target"],
            "exchange": fund.get("exchange"),
            "shares": fund.get("shares"),
            "nav": fund.get("nav"),
            "aum": fund.get("aum"),
        }
    return result


def build_fund_quality(
    date_str: str,
    exchange_status: dict[str, bool],
    fund_records: dict[str, dict],
    target_records: dict[str, dict],
    unmatched: list[dict],
) -> dict:
    """生成单日质量标记，任何核心产品或净值缺失都不标为完整。"""
    core_missing = sorted(set(CORE_ETFS) - set(fund_records))
    core_nav_missing = sorted(
        code
        for code in CORE_ETFS
        if code in fund_records and fund_records[code].get("nav") is None
    )
    tracked_nav_missing = sorted(
        code
        for code, fund in fund_records.items()
        if fund.get("nav") is None
    )
    inconsistencies = []
    for code, definition in CORE_ETFS.items():
        fund = fund_records.get(code)
        if not fund or fund.get("shares") is None:
            continue
        target = target_records.get(definition["target"])
        if not target or target.get("shares") is None:
            continue
        if float(target["shares"]) + 1e-6 < float(fund["shares"]):
            inconsistencies.append(
                f"{code}: 指数汇总 {target['shares']:.4f} < 单品 {fund['shares']:.4f}"
            )

    exchanges_complete = all(exchange_status.values())
    complete = bool(
        exchanges_complete
        and fund_records
        and not core_missing
        and not core_nav_missing
        and not tracked_nav_missing
        and not inconsistencies
    )
    status = "complete" if complete else "pending_review"
    if not exchanges_complete:
        status = "invalid"

    return {
        "date": date_str,
        "status": status,
        "exchanges": exchange_status,
        "tracked_fund_count": len(fund_records),
        "target_count": len(target_records),
        "core_complete": not core_missing and not core_nav_missing,
        "core_missing": core_missing,
        "core_nav_missing": core_nav_missing,
        "tracked_nav_missing": tracked_nav_missing,
        "tracked_nav_missing_count": len(tracked_nav_missing),
        "unmatched_count": len(unmatched),
        "unmatched": unmatched[:20],
        "inconsistencies": inconsistencies,
    }


def merge_fund_record_sets(*sets: dict[str, dict]) -> tuple[dict[str, dict], list[dict]]:
    """合并不同交易所的基金明细；同代码冲突时保留份额较大的一方并记录。"""
    merged = {}
    conflicts = []
    for fund_set in sets:
        for code, fund in fund_set.items():
            existing = merged.get(code)
            if existing is None:
                merged[code] = dict(fund)
                continue
            if float(fund.get("shares") or 0) > float(existing.get("shares") or 0):
                conflicts.append({
                    "code": code,
                    "kept": fund.get("exchange"),
                    "dropped": existing.get("exchange"),
                })
                merged[code] = dict(fund)
            else:
                conflicts.append({
                    "code": code,
                    "kept": existing.get("exchange"),
                    "dropped": fund.get("exchange"),
                })
    return merged, conflicts


def get_representative_etf_code(target: str) -> str | None:
    """
    获取指定标的的代表ETF代码（用于获取净值等详细信息）。
    """
    target_to_code = {
        "上证50": "510050",     # 华夏上证50ETF
        "沪深300": "510300",    # 华泰柏瑞沪深300ETF
        "中证500": "510500",    # 南方中证500ETF
        "中证1000": "512100",   # 南方中证1000ETF
        "中证A500": "159353",   # 首批中证A500ETF
        "科创50": "588000",     # 华夏科创50ETF
        "科创100": "588190",    # 科创100ETF
        "科创半导体": "588820", # 科创半导体设备ETF
        "科创芯片": "588200",   # 科创芯片ETF嘉实（规模最大）
        "双创50": "159780",     # 首批双创50ETF
        "创业板指": "159915",   # 易方达创业板ETF
        "深证100": "159901",    # 易方达深证100ETF
        "国证2000": "159565",   # 国证2000ETF
        "黄金": "518880",       # 华安黄金ETF
        "白银": "161226",       # 国投白银LOF（唯一场内白银标的）
        "机器人": "562500",     # 机器人ETF华夏（规模最大，164亿份）
        "创新药": "159992",     # 银华中证创新药产业ETF
        "有色金属": "159871",   # 银华中证有色金属ETF
        "光伏": "515790",       # 华泰柏瑞中证光伏产业ETF
        "半导体": "512480",     # 国联安中证全指半导体ETF
        "芯片": "159995",       # 华夏国证半导体芯片ETF
    }
    return target_to_code.get(target)


def _fetch_nav_history_frame(code: str, start_date: str = None, end_date: str = None) -> pd.DataFrame:
    """兼容 AkShare 新旧 ETF 历史净值接口。日期参数使用 YYYYMMDD。"""
    renamed_api = getattr(ak, "fund_exchange_nav_hist_em", None)
    if callable(renamed_api):
        end_date = end_date or beijing_now().strftime("%Y%m%d")
        start_date = start_date or "20000101"
        return renamed_api(fund=code, start_date=start_date, end_date=end_date)
    return ak.fund_etf_fund_info_em(fund=code)


def fetch_target_nav(target: str, date_str: str = None) -> float | None:
    """
    获取指定标的代表ETF的单位净值。
    date_str: YYYY-MM-DD 格式；若指定，则返回该日期的NAV；否则返回最新NAV。
    返回单位净值（元），失败返回 None。
    """
    code = get_representative_etf_code(target)
    if not code:
        return None
    return fetch_fund_nav(code, date_str, label=f"{target}({code})")


def fetch_fund_nav(code: str, date_str: str = None, label: str = None) -> float | None:
    """获取单只 ETF 指定日期的单位净值，并在同一运行中缓存结果。"""
    requested_date = date_str.replace("-", "") if date_str else None
    cache_key = (str(code), requested_date or "latest")
    if cache_key in NAV_CACHE:
        return NAV_CACHE[cache_key]

    try:
        if requested_date:
            df = _fetch_nav_history_frame(code, requested_date, requested_date)
        else:
            recent_start = (beijing_now() - datetime.timedelta(days=90)).strftime("%Y%m%d")
            df = _fetch_nav_history_frame(code, recent_start)
        if df is not None and len(df) > 0 and "单位净值" in df.columns:
            if date_str is None:
                value = float(df["单位净值"].iloc[-1])
                NAV_CACHE[cache_key] = value
                return value
            if "净值日期" in df.columns:
                df["净值日期"] = pd.to_datetime(df["净值日期"], errors="coerce").dt.strftime("%Y-%m-%d")
                normalized_date = f"{date_str[:4]}-{date_str[4:6]}-{date_str[6:8]}" if len(date_str) == 8 else date_str
                row = df[df["净值日期"] == normalized_date]
                if len(row) > 0:
                    value = float(row["单位净值"].iloc[0])
                    NAV_CACHE[cache_key] = value
                    return value
    except Exception as e:
        print(f"[warn] 获取 {label or code} 净值失败: {e}")
    NAV_CACHE[cache_key] = None
    return None


def fetch_target_nav_history(target: str, date_keys: list = None) -> dict:
    """
    获取指定标的代表ETF的历史单位净值数据。
    返回 dict: {date_key(YYYY-MM-DD): 单位净值}

    如果 date_keys 不为空，只返回该列表中包含的日期。
    """
    code = get_representative_etf_code(target)
    if not code:
        return {}
    return fetch_fund_nav_history(code, date_keys, label=f"{target}({code})")


def fetch_fund_nav_history(code: str, date_keys: list = None, label: str = None) -> dict:
    """获取单只 ETF 的历史净值，返回 {YYYY-MM-DD: 单位净值}。"""
    try:
        if date_keys:
            start_date = min(date_keys).replace("-", "")
            end_date = max(date_keys).replace("-", "")
        else:
            start_date = "20000101"
            end_date = beijing_now().strftime("%Y%m%d")
        df = _fetch_nav_history_frame(code, start_date, end_date)
        if df is not None and len(df) > 0 and "单位净值" in df.columns and "净值日期" in df.columns:
            df["净值日期"] = pd.to_datetime(df["净值日期"], errors="coerce").dt.strftime("%Y-%m-%d")
            result = {}
            for _, row in df.iterrows():
                date_key = str(row["净值日期"])
                nav = pd.to_numeric(row["单位净值"], errors="coerce")
                if pd.notna(nav) and (date_keys is None or date_key in date_keys):
                    result[date_key] = float(nav)
            return result
    except Exception as e:
        print(f"[warn] 获取 {label or code} 历史净值失败: {e}")
    return {}


def fetch_target_latest_aum(target: str) -> float | None:
    """
    获取指定标的的当前总资产规模（亿元）。
    用于白银LOF这类没有ETF份额日报的标的。
    """
    code = get_representative_etf_code(target)
    if not code:
        return None
    try:
        df = ak.fund_individual_basic_info_xq(symbol=code)
        if df is not None and len(df) > 0:
            for _, row in df.iterrows():
                if row.get('item') == '最新规模':
                    val = row.get('value', '')
                    if isinstance(val, str) and '亿' in val:
                        try:
                            return float(val.replace('亿', '').strip())
                        except:
                            pass
    except Exception as e:
        print(f"[warn] 获取 {target}({code}) 规模失败: {e}")
    return None


def load_data(filepath: str) -> dict:
    """加载已有的 JSON 数据文件"""
    if os.path.exists(filepath):
        with open(filepath, "r", encoding="utf-8") as f:
            data = json.load(f)
            data.setdefault("records", {})
            data.setdefault("core_fund_records", {})
            data.setdefault("fund_records", {})
            data.setdefault("fund_quality", {})
            data.setdefault("_meta", {})
            return data
    return {
        "last_update": "",
        "records": {},
        "core_fund_records": {},
        "fund_records": {},
        "fund_quality": {},
        "_meta": {},
    }


def save_data(filepath: str, data: dict):
    """保存 JSON 数据文件

    关键：使用 allow_nan=False 确保输出标准 JSON（浏览器可解析）。
    任何 NaN/Infinity 都会转为 None 字符串化输出。
    """
    import math
    os.makedirs(os.path.dirname(filepath), exist_ok=True)

    # 预处理：将 NaN 转为 None
    def clean_for_json(obj):
        if isinstance(obj, float):
            if math.isnan(obj) or math.isinf(obj):
                return None
            return obj
        elif isinstance(obj, dict):
            return {k: clean_for_json(v) for k, v in obj.items()}
        elif isinstance(obj, list):
            return [clean_for_json(v) for v in obj]
        return obj

    cleaned = clean_for_json(data)
    with open(filepath, "w", encoding="utf-8") as f:
        # allow_nan=False：若还有 NaN 会抛 ValueError，便于发现
        json.dump(cleaned, f, ensure_ascii=False, indent=2, allow_nan=False)


def shares_to_yi(shares: float) -> float:
    """将份额从份转换为亿份"""
    return round(shares / 1e8, 4)


def extract_core_funds(df: pd.DataFrame) -> dict[str, dict]:
    """按固定基金代码提取 9 只核心 ETF 的份额明细。"""
    fund_records, _ = extract_fund_records_from_frame("", df)
    return extract_core_funds_from_records(fund_records)


def enrich_fund_records_with_nav(
    fund_records: dict[str, dict],
    date_str: str,
) -> tuple[dict[str, dict], list[str]]:
    """为基金级明细补齐当日净值，并计算每只基金的 AUM。"""
    missing = []
    for code, fund in fund_records.items():
        nav = fetch_fund_nav(code, date_str, label=f"{fund.get('name') or code}({code})")
        if nav is None:
            missing.append(code)
            fund["nav"] = None
            fund["aum"] = None
            continue
        fund["nav"] = round(nav, 4)
        fund["aum"] = round(float(fund["shares"]) * nav, 2)
    return fund_records, missing


def fetch_daily_data(date_str: str = None) -> dict:
    """
    获取指定日期的ETF份额数据，按标的汇总，并附加单位净值。
    优先使用交易所官方数据，备选东方财富实时数据。
    date_str: YYYYMMDD 格式，默认为今天
    返回基金级明细、指数聚合、9 只核心 ETF 和日度质量状态。
    """
    if date_str is None:
        date_str = beijing_now().strftime("%Y%m%d")

    print(f"正在获取 {date_str} 的 ETF 份额数据...", flush=True)

    # 优先从交易所官方获取
    sse_df = fetch_sse_data(date_str)
    szse_df = fetch_szse_data(date_str)

    # 不允许用单一交易所的数据覆盖完整的同日记录。
    if sse_df.empty and szse_df.empty:
        print(f"[warn] {date_str} 两个交易所均未返回数据，可能是非交易日；不更新文件", flush=True)
        return {"targets": {}, "core_funds": {}, "funds": {}, "quality": {}, "unmatched": []}
    if sse_df.empty or szse_df.empty:
        missing_exchange = "上交所" if sse_df.empty else "深交所"
        available_exchange = "深交所" if sse_df.empty else "上交所"
        raise RuntimeError(
            f"{date_str} 只获取到{available_exchange}数据，{missing_exchange}数据缺失；拒绝保存不完整记录"
        )

    combined_df = pd.concat([sse_df, szse_df], ignore_index=True)
    print(f"共获取 {len(combined_df)} 条 ETF 数据", flush=True)

    sse_funds, sse_unmatched = extract_fund_records_from_frame("SSE", sse_df)
    szse_funds, szse_unmatched = extract_fund_records_from_frame("SZSE", szse_df)
    fund_records, _ = merge_fund_record_sets(sse_funds, szse_funds)
    unmatched = sse_unmatched + szse_unmatched
    if unmatched:
        print(
            f"[warn] 未匹配或异常 ETF {len(unmatched)} 条，前 10 条: "
            + ", ".join(
                f"{item['code'] or '(空代码)'}:{item['name'] or '(空简称)'}"
                for item in unmatched[:10]
            ),
            flush=True,
        )

    iso_date = f"{date_str[:4]}-{date_str[4:6]}-{date_str[6:8]}"
    fund_records, _ = enrich_fund_records_with_nav(fund_records, iso_date)
    result = aggregate_targets_from_fund_records(fund_records)

    # 特殊处理：白银LOF(161226)
    # 白银目前没有场内ETF，只有国投白银LOF(161226)
    # LOF不在 SSE/SZSE 的 ETF 份额日报中，需要通过 fund_individual_basic_info_xq 获取总规模
    code = get_representative_etf_code("白银")
    if "白银" not in result:
        aum = fetch_target_latest_aum("白银")
        nav = fetch_target_nav("白银", date_str=iso_date)
        if aum is not None and nav is not None and nav != 0:
            shares_yi = round(aum / nav, 4)
            result["白银"] = {
                "shares": shares_yi,
                "nav": round(nav, 4),
                "aum": round(aum, 2),
            }
            print(f"  [特殊] 白银(LOF {code}): {shares_yi:.4f} 亿份 (推算自 AUM={aum:.2f}亿, NAV={nav:.4f})", flush=True)
        else:
            print(f"  [warn] 白银(LOF {code}) 数据获取失败 (AUM={aum}, NAV={nav})", flush=True)

    print(f"汇总后得到 {len(result)} 个标的:", flush=True)
    for target, info in sorted(result.items(), key=lambda x: x[1]["shares"], reverse=True):
        nav_str = f"净值:{info['nav']:.4f}" if info['nav'] else "净值:--"
        print(f"  {target}: {info['shares']:.4f} 亿份 | {nav_str}", flush=True)

    core_funds = extract_core_funds_from_records(fund_records)
    missing_core = sorted(set(CORE_ETFS) - set(core_funds))
    if missing_core:
        print(f"[warn] 核心ETF样本缺失 {len(missing_core)}/{len(CORE_ETFS)} 只: {', '.join(missing_core)}", flush=True)
    quality = build_fund_quality(
        iso_date,
        {"SSE": not sse_df.empty, "SZSE": not szse_df.empty},
        fund_records,
        result,
        unmatched,
    )
    if quality["inconsistencies"]:
        print(f"[error] 指数汇总一致性异常: {'; '.join(quality['inconsistencies'])}", flush=True)

    return {
        "targets": result,
        "core_funds": core_funds,
        "funds": fund_records,
        "quality": quality,
        "unmatched": unmatched,
    }


def update_data_file(filepath: str = None, date_str: str = None):
    """
    获取当日数据并更新 JSON 数据文件。
    如果当日数据已存在则更新，否则追加新记录。
    """
    if filepath is None:
        filepath = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "docs", "data", "etf_shares.json"
        )

    data = load_data(filepath)

    # 获取日期
    if date_str is None:
        today = beijing_now()
        date_key = today.strftime("%Y-%m-%d")
        date_api = today.strftime("%Y%m%d")
    else:
        # date_str 可能是 YYYY-MM-DD 或 YYYYMMDD
        if "-" in date_str:
            date_key = date_str
            date_api = date_str.replace("-", "")
        else:
            date_api = date_str
            date_key = f"{date_str[:4]}-{date_str[4:6]}-{date_str[6:8]}"

    # 获取数据
    daily_data = fetch_daily_data(date_api)

    target_data = daily_data.get("targets", {})
    core_fund_data = daily_data.get("core_funds", {})
    fund_data = daily_data.get("funds", {})
    quality = daily_data.get("quality", {})
    unmatched = daily_data.get("unmatched", [])
    if not target_data and not fund_data:
        print(f"[warn] 未能获取 {date_key} 的数据，不更新文件", flush=True)
        return

    # 更新数据
    existing_record = data["records"].get(date_key, {})
    if isinstance(existing_record, dict):
        data["records"][date_key] = {**existing_record, **target_data}
    else:
        data["records"][date_key] = target_data
    data.setdefault("core_fund_records", {})[date_key] = core_fund_data
    data.setdefault("fund_records", {})[date_key] = fund_data
    data.setdefault("fund_quality", {})[date_key] = quality
    meta = data.setdefault("_meta", {})
    meta["data_model"] = "fund-detail-v1"
    meta["core_funds"] = sorted(CORE_ETFS)
    meta["share_adjustments"] = CORE_SHARE_ADJUSTMENTS
    if unmatched:
        meta["last_unmatched"] = {
            "date": date_key,
            "count": len(unmatched),
            "items": unmatched[:50],
        }
    data["last_update"] = beijing_now().strftime("%Y-%m-%d %H:%M:%S")

    # 按日期排序
    sorted_records = dict(sorted(data["records"].items()))
    data["records"] = sorted_records
    data["core_fund_records"] = dict(sorted(data["core_fund_records"].items()))
    data["fund_records"] = dict(sorted(data["fund_records"].items()))
    data["fund_quality"] = dict(sorted(data["fund_quality"].items()))

    # 保存
    save_data(filepath, data)
    print(f"[ok] 数据已更新并保存到 {filepath}", flush=True)


if __name__ == "__main__":
    # 从命令行参数获取日期
    date_arg = sys.argv[1] if len(sys.argv) > 1 else None
    update_data_file(date_str=date_arg)
