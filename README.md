# 📊 宽基 ETF 份额与净申购估算

> 按基金代码保存份额明细，分别计算份额变化、净申购金额估算与资产规模变化；数据无法识别具体投资者身份，不能据此确认“国家队”动向。

[![数据更新](https://img.shields.io/badge/数据-每日16:40自动更新-blue)](#)
[![托管平台](https://img.shields.io/badge/托管-GitHub%20Pages-brightgreen)](#)
[![可视化](https://img.shields.io/badge/可视化-ECharts%205-orange)](#)
[![数据源](https://img.shields.io/badge/数据源-akshare-purple)](#)

---

## 一、项目简介

本项目每日自动从上海证券交易所和深圳证券交易所抓取 ETF 份额日报，先保存**基金级明细**（代码、交易所、份额、净值），再由明细生成指数汇总。通过 GitHub Actions 定时更新，并以可交互的 Web 仪表盘展示份额变化、净申购金额估算和资产规模变化。

**核心用途**：

- 观察宽基、科创、商品及行业主题 ETF 的份额增加或减少
- 比较不同标的在自选日期区间内的份额变化
- 单独查看 9 只核心宽基 ETF 的逐产品净申购金额估算，并与媒体样本口径对照
- 按基金代码追溯数据，避免产品简称变化造成漏计；未匹配代码和缺失净值会进入待核验状态
- 切换到资产规模口径时，结合份额与净值观察规模变化；资产规模变化不等同净申购金额
- 汇总数据不提供投资者身份，不能单独用来判断是否为“国家队”买入或卖出

**线上访问**：[https://xg-jxk.github.io/etf/](https://xg-jxk.github.io/etf/)

---

## 二、核心功能

### 1. 默认视图与 KPI

- 默认查看宽基指数 ETF 的份额变化和最近 20 个交易日
- 汇总当前筛选类别的最新份额、区间变化、最近交易日合计变化和标的数量
- 可切换“份额 / 资产规模”；资产规模变化同时受份额和净值影响
- 红色表示增加，绿色表示减少；汇总数据不能识别买方身份

### 2. 每日变化与区间排行

- **每日变化图**：汇总当前标的相对前一交易日的份额或资产规模变化，悬停查看标的分项
- **区间变化排行**：按区间首末值差额排序，比较各标的增加或减少幅度
- 区间变化不是每日成交额，也不代表具体资金主体的持仓变化

### 3. 9 只核心宽基 ETF 对照

- 固定按基金代码跟踪沪深300（4只）、上证50、中证500、中证1000、创业板指、科创50各1只产品
- 每日金额估算逐只计算“份额变化 × 当日单位净值”后求和，避免用一只代表基金净值估算整个指数
- 首页核心样本先展示三个关键卡片：区间净申购金额估算、区间份额净变化、数据更新时间与完整度
- 主图区展示每日净申购柱状图、区间累计净申购曲线和产品贡献排行
- 日期快捷项提供“新闻对照 57日”，默认对应财联社报道的 2026-09-01 至 2026-11-26 区间
- 金额估算会处理已公告的份额合并/拆分；510310 于 2024-09-20 按 0.49977589 比例合并，计算资金流时先将前日份额换算到合并后口径，页面的份额变化仍展示原始差值（[上交所合并结果公告](https://www.sse.com.cn/disclosure/fund/announcement/c/new/2024-09-23/510310_20240923_G18B.pdf)）
- 所选区间首日以其前一交易日份额为基准，因此能包含首日申赎
- 只有 9 只产品数据齐全的交易日才纳入区间合计；页面显示覆盖天数、缺失产品、AUM 变化和待核验状态
- “资产规模变化”为期末 AUM 减期初 AUM，会受净值涨跌影响，在图表、导出表和说明中与“净申购估算”始终分开
- 样本净申购不能识别实际申购者身份，也不能据此认定为国家队资金

### 3.1 两种样本

- **9只核心宽基ETF（新闻对照）**：固定统计媒体报道使用的 9 只产品，不把宽基 ETF 全市场当成同一统计范围
- **全部宽基ETF**：保留指数聚合视图，用于观察更广的宽基份额变化；两组样本共享日期区间和边界算法

### 4. 自由日期查询

- 通过开始日期和结束日期查询历史，也可快捷选择近 5 日、20 日、60 日、1 年或全部
- 指数聚合数据可查询范围由数据文件中的交易日决定；核心9只逐产品样本自回填起始日开始可查

### 5. 深入分析与图表说明

- 折叠区包含结构热图、每日变化贡献、个体趋势和详细数据表
- 热图占比按“当前筛选标的当日合计”计算，不代表全市场占比；颜色重点突出最新值排名靠前的标的
- 图表标题旁的“！”说明图表读法、参考意义和解释限制
- 说明包含计算公式、单位、样本范围和边界限制，鼠标悬停或键盘聚焦均可打开

### 6. 详细数据表（带 Sparkline）

- 列点击排序
- 行末内嵌 Sparkline 迷你趋势图
- 表头粘性定位，滚动友好

### 7. 分类筛选

- 6 个一级分类 Tab：`全部 / 宽基指数 / 科创系列 / 商品ETF / 行业主题 / 机器人`
- 点击 Tab 即可过滤所有图表

---

## 三、覆盖标的清单（共 21 个）

| 分类 | 标的 |
|---|---|
| 宽基（8） | 上证50、沪深300、中证500、中证1000、中证A500、深证100、国证2000、创业板指 |
| 科创（5） | 科创50、科创100、科创半导体、科创芯片、双创50 |
| 商品（2） | 黄金、白银 |
| 行业（5） | 创新药、有色金属、光伏、半导体、芯片 |
| 机器人（1） | 机器人（聚合 15 只机器人主题 ETF） |

> **数据限制说明**：
> - **白银**：白银 LOF（161226）不在交易所 ETF 份额日报中，本项目仅用历史净值反映白银价格波动，份额/AUM 列为估算值
> - **机器人**：聚合华夏、南方、天弘、景顺等多家基金公司的机器人主题 ETF，份额为求和值

---

## 四、技术栈

| 层 | 技术 |
|---|---|
| 数据采集 | Python 3.13 + [akshare](https://github.com/akfamily/akshare) |
| 定时任务 | GitHub Actions（每日北京时间 16:40） |
| 数据格式 | JSON（前端直接 `fetch` 加载，无需后端） |
| 前端可视化 | 原生 HTML + CSS + JavaScript + [ECharts 5](https://echarts.apache.org/)（CDN 引入） |
| 部署托管 | GitHub Pages（`docs/` 目录） |
| 提交 | GitHub Actions 自动提交数据更新，并附 DCO sign-off |

---

## 五、目录结构

```
etf/
├── .github/
│   └── workflows/
│       └── fetch_data.yml        # 每日 16:40 定时抓取任务
├── docs/                          # GitHub Pages 站点根目录
│   ├── index.html                 # 仪表盘主页面（含全部可视化逻辑）
│   └── data/
│       └── etf_shares.json        # 每日生成的数据文件
├── scripts/
│   ├── fetch_data.py              # 主抓取脚本（上交所+深交所+东财）
│   ├── backfill_data.py           # 历史数据回填脚本
│   ├── audit_data.py              # 数据审计与旧结构升级
│   ├── gen_test_data.py           # 测试数据生成器
│   └── requirements.txt           # Python 依赖
├── tests/
│   └── test_fetch_data.py         # 代码映射、聚合和质量状态测试
├── .gitignore
└── README.md
```

---

## 六、本地运行

### 6.1 数据采集端

```powershell
# 创建虚拟环境
python -m venv venv
.\venv\Scripts\Activate.ps1

# 安装依赖
pip install -r scripts/requirements.txt

# 抓取当日数据
python scripts/fetch_data.py

# 回填指定日期范围（支持 YYYY-MM-DD 或 YYYYMMDD）
python scripts/backfill_data.py 2020-01-01 2026-11-27

# 审计数据质量
python scripts/audit_data.py

# 将旧的 core_fund_records 升级为 fund_records / fund_quality
python scripts/audit_data.py upgrade

# 运行数据层单元测试
python -m unittest discover -s tests -v
```

数据输出到 `docs/data/etf_shares.json`，格式示例：

```json
{
  "last_update": "2026-11-28 04:31:53",
  "records": {
    "2025-05-06": {
      "上证50":   { "shares": 628.4843, "nav": 2.7086, "aum": 1702.31 },
      "中证A500": { "shares": 2236.014,  "nav": 0.9502, "aum": 2124.66 }
    }
  },
  "core_fund_records": {
    "2026-11-27": {
      "510300": { "name": "沪深300ETF华泰柏瑞", "target": "沪深300", "shares": 123.45, "nav": 4.12, "aum": 508.61 }
    }
  },
  "fund_records": {
    "2026-11-27": {
      "510300": { "code": "510300", "name": "沪深300ETF华泰柏瑞", "exchange": "SSE", "shares": 123.45, "target": "沪深300", "match_source": "code", "nav": 4.12, "aum": 508.61 }
    }
  },
  "fund_quality": {
    "2026-11-27": {
      "date": "2026-11-27",
      "status": "complete",
      "exchanges": { "SSE": true, "SZSE": true },
      "core_complete": true,
      "core_missing": [],
      "core_nav_missing": [],
      "unmatched_count": 0,
      "inconsistencies": []
    }
  },
  "_meta": {
    "data_model": "fund-detail-v1",
    "core_funds": ["510050", "510300", "..."]
  }
}
```

`fund_records` 是基金级原始明细，`core_fund_records` 是从中提取的 9 只核心样本，`fund_quality` 保存每个交易日的交易所、核心产品、净值和指数一致性检查结果。`records` 保留指数聚合兼容数据；新采集和回填时会先写 `fund_records`，再由基金明细重算指数汇总。核心样本金额估算由浏览器按日计算，份额单位为亿份、净值单位为元/份，因此乘积单位为亿元。份额变化卡片保留份额原值的首末差；金额估算会对公告确认的份额合并/拆分应用换算比例。

### 6.2 前端展示端

任选其一：

- **直接打开**：双击 `docs/index.html`（注意：部分浏览器对本地 `fetch` 有限制）
- **本地 HTTP 服务**（推荐）：

```powershell
# 方法 1：Python 内置
cd docs
python -m http.server 8000
# 浏览器访问 http://localhost:8000

# 方法 2：VS Code Live Server 插件
# 右键 docs/index.html → Open with Live Server
```

---

## 七、自动化部署

### 7.1 GitHub Actions 定时任务

工作流定义在 [`.github/workflows/fetch_data.yml`](.github/workflows/fetch_data.yml)：

- **触发时间**：每日北京时间 16:40（UTC 08:40）`cron: '40 8 * * 1-5'`
- **支持手动触发**：选择 `daily` 更新最近数据，或选择 `backfill` 并填写开始/结束日期回填历史数据
- **执行步骤**：
  1. 检出代码
  2. 安装 Python 3.13
  3. 安装依赖
  4. 运行 `fetch_data.py`
  5. 自动提交 `docs/data/etf_shares.json` 并推送

要扩展网站可查询的历史区间：进入仓库的 `Actions` → `Fetch ETF Data` → `Run workflow`，选择 `backfill`，填写 `start_date` 和 `end_date`（格式 `YYYY-MM-DD`）。回填会更新指数聚合数据，并保存核心9只 ETF 的逐产品份额与净值；要对照 2024 年区间，建议起始日填写 `2023-12-01`，以便为 2024 年第一个交易日提供前一交易日基准。工作流完成并提交 JSON 后，GitHub Pages 会重新部署。

### 7.2 GitHub Actions 自动部署 Pages

部署工作流定义在 [`.github/workflows/pages.yml`](.github/workflows/pages.yml)：

- **触发条件**：`push` 到 `main` 分支（覆盖数据更新 / 文档修改 / 配置变更等场景），或 `workflow_dispatch` 手动触发
- **执行步骤**：
  1. 检出代码（`actions/checkout@v4`）
  2. 配置 Pages（`actions/configure-pages@v5`）
  3. 上传 `docs/` 目录作为 Pages 工件（`actions/upload-pages-artifact@v3`）
  4. 部署到 GitHub Pages（`actions/deploy-pages@v4`）
- **权限**：`contents: read` + `pages: write` + `id-token: write`
- **并发控制**：`pages` group 串行执行，避免部署竞态

线上站点：[https://xg-jxk.github.io/etf/](https://xg-jxk.github.io/etf/)。仓库的 Pages 来源需设置为 `GitHub Actions`；之后每次 `main` 分支 push，部署工作流会自动更新站点。

---

## 八、关键设计决策

| 决策 | 原因 |
|---|---|
| 默认使用"份额"指标 | 份额变化更适合观察 ETF 份额增加或减少；仍无法识别具体买方 |
| 按代码 + 名称双轨匹配 | 避免简称变化造成误分类；核心样本产品按代码锁定 |
| 核心9只单独保留产品级记录 | 可按每只基金净值估算申购金额，并与固定产品样本对照 |
| 基金级原始明细 + 日度质量状态 | 可追查漏数、未匹配代码、缺失净值和指数汇总倒挂，不静默生成完整图 |
| 区分净申购估算与 AUM 变化 | 资产规模同时受份额和净值影响，不直接等于资金流入 |
| 负向关键词过滤 | 排除子分类干扰（如"工业有色"不算"有色金属"） |
| JSON 而非 CSV | 前端是 JS 直接加载，零解析成本 |
| ECharts 5 via CDN | 无需 npm 构建，仓库体积小、零依赖 |
| 热图"占比(%)"按当前筛选标的的每日合计计算 | 展示当前筛选范围内的结构比例，不将其误读为全市场份额 |
| 全部图表合并 resize 监听器 | 防止重复绑定导致内存泄漏 |
| Sparkline 实例显式 dispose | 防止表格重渲时实例累积 |
| `?.[t]` 可选链 + 显式空数据保护 | 数据为空时不再抛 `Cannot read properties of undefined` |

---

## 九、已知问题与限制

| 问题 | 现状 |
|---|---|
| 白银 ETF | A 股无场内白银 ETF，份额/AUM 为估算值，仅净值可反映真实价格 |
| akshare 历史净值接口 | `fund_etf_fund_info_em` 只能取最新 NAV，历史 NAV 通过 `fund_etf_fund_info_em` 历史走势接口补齐 |
| akshare 进度条递归 | `tqdm` 与 akshare 内部调用冲突，已通过环境变量 `TQDM_DISABLE=1` 解决 |
| 数据频率 | 仅交易日 16:40 后更新一次（盘后数据），非实时 |
| 基金级明细覆盖 | 当前已升级文件中的 `fund_records` 由 9 只核心历史记录生成；完整基金级明细需重新回填对应日期 |
| 资产规模变化的含义 | 同时受 ETF 份额和净值影响，不应直接解释为净申购金额 |
| 热图占比范围 | 占比以当前筛选的标的为分母，不代表全市场；悬停可查看实际指标值及真实占比 |

---

## 十、后续步骤（Next Steps）

详细计划见仓库 Wiki 或本节 TODO 列表。

### 近期

- [ ] 增加“目标对比”功能：勾选 2–4 个标的同屏比较
- [ ] 接入 5 日 / 10 日 / 20 日均线，辅助观察趋势
- [ ] 优化热图中小比例标的的辨识度

### 长期（季度级）

- [ ] 拓展到港股 ETF、美股 ETF
- [ ] 接入 LOF、场外基金申赎数据
- [ ] 接入 Wind / iFinD 等更稳定的数据源
- [ ] 接入告警：份额单日变化超过阈值时发送通知（需明确标注为份额变化，不推断资金主体）

---

## 十一、贡献指南

欢迎提交 Issue 和 Pull Request。

1. Fork 本仓库
2. 创建特性分支：`git checkout -b feat/your-feature`
3. 提交修改：`git commit -s -S -m "feat: 新功能描述"`
4. 推送分支：`git push origin feat/your-feature`
5. 提交 Pull Request（关联关键词写正文，例如 `Fixes #12`）

> 提交请使用 GPG 签名（`-s -S`），保持与现有提交风格一致。

---

## 十二、许可证

本项目代码采用 [MIT 协议](LICENSE) 开源。

数据仅供研究参考，不构成任何投资建议。

---

## 十三、致谢

- 数据来源：[akshare](https://github.com/akfamily/akshare)、上海证券交易所、深圳证券交易所、东方财富
- 可视化：[Apache ECharts](https://echarts.apache.org/)
- 灵感参考：[digger-yu/gold](https://digger-yu.github.io/gold/)
