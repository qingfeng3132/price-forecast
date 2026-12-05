# 商品价格预测分析系统

基于 **AgentScope 2.0 智能体框架**的商品价格预测分析系统，采用前后端分离架构，单人全栈开发。用户可通过自然语言与智能体对话，完成商品价格数据爬取、价格趋势分析、价格预测与 AI 问答等业务。

## 技术栈

| 模块 | 技术 |
|------|------|
| 爬虫端 | Python + requests + akshare（新浪期货数据源） |
| 数据库 | MySQL 8.4（utf8mb4） |
| 后端 | Java 21 + Spring Boot 4 + MyBatis + Maven |
| 智能体 | AgentScope 2.0 + DeepSeek（大模型） |
| 前端 | Vue 3 + Element Plus + ECharts + Vite |

## 目录结构

```
price-forecast/
├── crawler/        # 爬虫 + 预测 + 监控 + 实时预测服务（Python 3.9 venv）
├── agent/          # 智能体（意图识别 + 工具 + 状态机 + 对话服务）（Python 3.13 venv）
├── backend/        # Java 后端（Spring Boot）
├── frontend/       # Vue3 前端
├── docs/           # 文档（SQL、设计文档、周报等）
└── start-all.bat   # 一键启动脚本
```

## 环境依赖

- **JDK 21**：`C:\Program Files\Eclipse Adoptium\jdk-21.0.12.101-hotspot`
- **Maven 3.9.16**：`D:\dev\apache-maven-3.9.16`
- **MySQL 8.4**：程序 `C:\Program Files\MySQL\MySQL Server 8.4`，数据目录 `D:\dev\mysql\data`
- **Python 3.9**（crawler venv）+ **Python 3.13**（agent venv）
- **Node.js 22+**（前端）

## 启动步骤

### 1. 启动 MySQL

双击 `D:\dev\mysql\start-mysql.bat`（黑窗别关），等待 30~40 秒直到 3306 端口监听：

```bash
netstat -ano | grep :3306
```

### 2. 启动后端（端口 8080）

```bash
cd /d D:\Intership-Project\price-forecast\backend
set SERVER__PORT=
set SERVER_PORT=
mvn spring-boot:run -Dspring-boot.run.arguments=--server.port=8080
```

> ⚠️ 必须清空 `SERVER__PORT` 环境变量，否则会被污染到 63070 端口。

### 3. 启动实时预测服务（端口 8001）

```bash
cd /d D:\Intership-Project\price-forecast\crawler
venv\Scripts\python.exe realtime_service.py
```

### 4. 启动 Agent 对话服务（端口 8002）

```bash
cd /d D:\Intership-Project\price-forecast\agent
venv\Scripts\python.exe server.py
```

> ⚠️ 需先配置 `agent/.env` 的 `DEEPSEEK_API_KEY`。

### 5. 启动前端（端口 5173）

```bash
cd /d D:\Intership-Project\price-forecast\frontend
npm run dev
```

浏览器访问 http://localhost:5173

> 三个后端地址默认指向 `localhost`，如需换成局域网/其它机器，复制 `frontend/.env.example` 为 `frontend/.env` 并改 `VITE_BACKEND_BASE` / `VITE_AGENT_BASE` / `VITE_REALTIME_BASE` 即可，无需改代码。

### 一键启动（Windows）

直接双击 `start-all.bat`，会自动拉起后端、实时预测服务、Agent 服务（MySQL 需手动先启动，前端需手动 npm run dev）。

### 容器化部署（推荐，可跨机器复现）

不再依赖本机安装 JDK / Python / MySQL / Node，一条命令拉起全部服务：

```bash
cp .env.example .env        # 填数据库密码与 DeepSeek Key
docker compose up -d --build
# 首次启动后灌数据（商品目录 → 历史行情 → 因子 → 预测）
docker compose run --rm realtime python init_catalog.py
docker compose run --rm realtime python fetch_history.py
docker compose run --rm realtime python forecast_multi.py
```

浏览器打开 http://localhost:8088 即可。

服务拓扑：`Nginx(80) → /api 后端8080`、`/agent 对话8002`、`/rt 实时预测8001`，浏览器只访问同源，跨域在代理层消除。完整步骤、首次灌数顺序、常见坑见 [`docs/部署文档.md`](docs/部署文档.md)。

Python 依赖已锁定：`crawler/requirements.txt`（60 个包）、`agent/requirements.txt`（99 个包）。

## 数据库初始化

```bash
mysql -uroot -pPrice@2026 --default-character-set=utf8mb4 < docs/sql/schema.sql
```

## 端口一览

| 端口 | 服务 |
|------|------|
| 3306 | MySQL |
| 8080 | Java 后端 |
| 8001 | 实时预测服务（Flask） |
| 8002 | Agent 对话服务（Flask） |
| 5173 | Vue 前端（开发） |

## 外部影响因子（天气 / 库存 / 大盘 / 基差）

价格不能只看自己的历史曲线。系统另外采集了四类外部因素，既作为预测模型的外生特征，也在「市场情报」页展示：

| 因子 | 数据源 | 覆盖范围 | 是否参与预测 |
|------|--------|----------|--------------|
| 主产区天气（日均温 / 降水） | Open-Meteo（免费、无需 key） | 21 品种 × 约 2 年，**含未来 16 天预报** | ✅ 参与（唯一能拿到未来真值的外生变量） |
| 交易所库存（仓单量） | akshare `futures_inventory_em` | 17/21 品种，仅约 3 个月历史 | ❌ 不参与（见下方说明） |
| 大盘指数（上证 / 深证） | akshare `stock_zh_index_daily` | 约 2 年日线 | ✅ 参与（用滞后特征） |
| 现货基差（现货价 / 基差率 / 主力合约） | akshare `futures_spot_price_previous` | 12/21 品种，约 2 年（已采 500 交易日） | ⚠️ 仅作候选模型（见下方说明） |
| 相关新闻 | akshare `stock_news_em` | 仅实时，无历史存档 | ❌ 仅展示（无历史无法训练） |

```bash
cd D:\Intership-Project\price-forecast\crawler
venv\Scripts\python.exe external_factors.py               # 全部采集（21 品种天气 + 库存 + 指数）
venv\Scripts\python.exe external_factors.py --weather     # 只采天气
venv\Scripts\python.exe external_factors.py --inventory   # 只采库存
venv\Scripts\python.exe external_factors.py --index       # 只采指数
venv\Scripts\python.exe external_factors.py --goods 34    # 只采某个商品

venv\Scripts\python.exe fetch_basis.py --days 500         # 基差采集（断点续传、限流保护）
venv\Scripts\python.exe ab_basis.py                       # 基差特征 A/B 实验
```

数据落在 `external_factor` 表，按 `factor_type + factor_key + factor_date` 唯一，重复采集自动更新。
`daily_job.py` 已把因子采集作为**步骤 2**（在预测之前），保证模型训练用的是最新因子。

**为什么库存不参与预测**：交易所仓单只有约 67 个交易日历史，其余时段只能靠填充补。填充后的常数会让训练集出现「库存恒定」的伪规律，而测试集是真实波动，实测导致红枣 MAPE 从 7.5% 恶化到 22%、鸡蛋从 4.4% 恶化到 16%。因此库存只作情报展示。若后续积累足够长的历史，在 `forecast_models.ALL_EXT_GROUPS` 中把 `"inv"` 加回即可启用。

**为什么新闻不参与预测**：新闻没有历史存档，无法构造训练集。它的正确用途是作为 AI 对话的真实上下文——问「玉米为什么涨」时能引用当天具体新闻，而不是凭空推理。这也是任务书「禁止大模型编造数据」的落地方式。

**因子贡献度**：`GET /model/importance?goods_id=34`（实时服务 8001）会现场训练一次全因子 XGBoost，返回各类信息的贡献占比，前端「价格预测」页用条形图展示。实测价格自身历史通常占 90% 以上，如实反映了 7 天尺度上价格接近随机游走的事实。

## 多模型预测对比

预测环节已从「单一 ARIMA」升级为「多模型对比后自动选优」：

| 模型 | 说明 |
|------|------|
| Naive_last / Naive_ma7 | 基线模型（不预测趋势，用作下限参照） |
| ARIMA | 经典时间序列，自动定阶（d=1，AIC 网格搜 p/q） |
| HoltWinters | 指数平滑，趋势 + 周季节性（5 个交易日） |
| XGBoost | 滞后 1/2/3/7 日 + 7/14 日均线 + 星期/月份，递归多步预测 |
| XGBoost_exog | 在上面基础上再加**成交量/持仓量**特征（量比、5 日均量、持仓变化率） |
| XGBoost_ext | 再加**主产区天气 + 大盘指数**（全因子版，使用更强正则抑制过拟合） |
| XGBoost_basis | 再加**现货基差**（基差率、5 日变化、5 日均值；缺失值由 XGBoost 原生处理） |
| Prophet | 趋势 + 季节性分解（需 cmdstan 后端，缺失时自动跳过） |

评估方式：**滚动多窗口回测**——按 `steps` 个交易日为窗口，错开切 4 个窗口覆盖最近一段时间，各自训练→预测→算 MAPE，取平均。比单窗口可靠得多（实测猪肉单窗口 1.51%、滚动 6 窗口 3.07%，差一倍），避免「谁准」变成「谁那段窗口运气好」。

> 说明：`XGBoost` / `XGBoost_exog` / `XGBoost_ext` / `XGBoost_basis` 是同一算法的四种特征集变体，**并列参与对比、由回测择优**——因为实测外部特征并非对所有品种都有增益（有的品种 +45%，有的品种 -60%），不做预设假设，让验证结果决定。

**基差为什么只做候选模型**：12 个有基差数据的品种做 A/B 实验，菜油 −24.3%、菜粕 −10.6% 明显改善，但玉米 +11.3%、豆油 +10.1%、棉花 +10.1% 反而变差，整体平均只提升 1.1%（4.39% → 4.34%）。所以不设为默认特征，而是加成第 8 个候选模型参与逐品种择优，最终只有菜粕选中它。**基差在个别品种有效、在另一些品种是噪声，交给回测判断比拍脑袋全局开关更靠谱。**

> 工程细节：基差只有 1 年历史，若对特征列 `dropna`，有基差品种的训练样本会从 4,084 条骤降到 495 条——为 1 年新数据丢掉 16 年价格历史。因此改为让 XGBoost 原生处理 NaN，只对非基差列 `dropna`。

```bash
cd /d D:\Intership-Project\price-forecast\crawler
venv\Scripts\python.exe forecast_multi.py              # 全部期货农产品
venv\Scripts\python.exe forecast_multi.py --goods 4    # 单个商品（调试）
```

结果写入 `forecast` 表（按 `model_name` 区分）与 `model_eval` 表（指标 + 是否最优）。
前端「价格预测」页可直接查看多模型对比图与评估表格。

> **关于 Prophet**：代码已集成（`forecast_models.predict_prophet`），但当前 crawler 的 venv 是 Python 3.9，实测该环境下 prophet 的 wheel 不完整（1.3.0 缺 `stan_backends`，1.1.5 与 numpy 2.0 的 `np.float_` 冲突），因此自动跳过，不影响其余模型。
> 若要启用：改用 Python ≥3.10 建独立 venv 安装 prophet，或把 numpy 降到 1.26 并装 prophet 1.1.5；代码无需改动，检测通过后会自动参与对比。

### 预测 vs 实际 对照（演示/答辩用）

```bash
cd /d D:\Intership-Project\price-forecast\crawler

venv\Scripts\python.exe predict_vs_actual.py --goods 4 --days 7   # 单品种逐日对照
venv\Scripts\python.exe predict_vs_actual.py --csv                 # 全部品种汇总 + 导出 CSV
```

输出：逐日的「实际 / 预测 / 误差 / 95% 区间是否命中」，以及 MAPE、MAE、区间命中率。
比单看一个 MAPE 数字更直观——能看出第 1 天准、越往后越飘。

### 预测准确度台账（forecast_history）

`forecast` 表每次预测前会被清空重建，只保留「当前」预测，因此无法回答「系统上线以来到底准不准」。为此新增台账表 `forecast_history`：

- 每次预测写入「各品种当期最优模型」+「Naive_last 基线」两条线，保证任何时点都能同口径对比
- 到期后由 `update_actuals.py` 回填真实价与 APE，已接入 `daily_job` 第 6 步
- `backfill_history.py` 可回放过去 N 个交易日（只用当时可见数据训练），让新装的系统立刻有历史可看

```bash
cd /d D:\Intership-Project\price-forecast\crawler
venv\Scripts\python.exe backfill_history.py --days 14   # 回放历史预测
venv\Scripts\python.exe update_actuals.py               # 回填真实值与误差
```

接口 `GET /api/forecast/accuracy?days=30` 返回 summary / baseline / byModel / byHorizon / byDate / byGoods，前端「价格预测」页的「系统实际表现」卡片直接消费。

实测（1,617 条已到期样本）：平均 APE **1.94%**、方向命中率 **59.3%**、误差随步长从 +1 天 1.37% 单调上升到 +7 天 2.36%。

## 告警与阈值

告警不再用固定 10% 月度变化率（实测月累计波动只有约 3.2%，等于 3 倍标准差，几个月都不响），改为按品种自适应 + 两道判定：

| 判定 | 规则 | 用途 |
|------|------|------|
| 单日异动 | 单日涨跌 > max(3σ, 4%) | 抓突发暴动（如红枣单日 +13.9%） |
| 5 日趋势 | 5 日累计涨跌 > 阈值 | 抓连续阴跌/连涨 |

阈值 `= 2.2 × 日波动率 × √5`，裁剪到 [1.5%, 15%]，21 品种实际落在 **2.56%（粳米）~ 8.30%（鲜苹果）**。同品种同方向加 5 天冷却期，避免一次事件连续刷屏。

```bash
cd /d D:\Intership-Project\price-forecast\crawler
venv\Scripts\python.exe init_thresholds.py   # 按历史波动率生成 21 个品种的阈值
venv\Scripts\python.exe monitor.py           # 执行一次巡检
```

## 每日自动更新（Windows 计划任务）

```bat
REM 1) 先双击注册任务（每天 18:00 自动跑）
crawler\install_task.bat

REM 2) 立即手动触发一次测试
schtasks /Run /TN "PriceForecastDailyJob"

REM 3) 不再需要时删除
crawler\uninstall_task.bat
```

- 执行脚本：`crawler\run_daily_job.bat`（自动检查/启动 MySQL，再跑 `daily_job.py --once`）
- 运行日志：`crawler\logs\daily_YYYY-MM-DD.log`（自动保留最近 30 天）
- 流水线六步：拉数据 → 采因子 → 多模型预测 → 监控告警 → 回填台账 → 通知重试
- 注意：`.bat` 必须是 CRLF 换行，`REM` 注释里不能出现 `>`；本机安全策略可能禁 `schtasks`，需手动双击 `install_task.bat`

## 单元测试

```bash
cd /d D:\Intership-Project\price-forecast\backend
mvn test
```

当前 **26 个用例全部通过**（Mockito 打桩，不依赖真实数据库）：

| 测试类 | 用例数 | 覆盖点 |
|---|---|---|
| `PriceDataServiceImplTest` | 10 | 参数边界、空数据降级、波动幅度计算、除零保护、分页修正 |
| `AlertServiceImplTest` | 8 | 分页边界、状态校验、阈值 insert/update 分支 |
| `ForecastServiceImplTest` | 7 | 空数据降级、方向命中率口径、基线提取、准确度字段组装 |
| `PriceForecastApplicationTests` | 1 | Spring 上下文加载 |

## 预测准确度实测结论

误差数字离开口径没有意义，这里把三种口径都列出来：

| 口径 | 模型（各品种择优） | 朴素·最新价 | 朴素·周均价 |
|------|------|------|------|
| 滚动 4 窗口 × 14 步 | **2.28%** | 2.56% | 2.78% |
| 滚动 6~8 窗口 × 7 步 | 1.76% | 1.79% | 2.14% |
| 实盘台账（1,617 样本） | 1.94% | 1.86% | — |

三句话：

1. **相对「周均价」基线胜出 8~18%**，这条优势是稳的。
2. **相对「最新价」基线基本打平**——21 个品种里 20 个差距不到 0.1 个百分点。
3. 事先在 8 个模型里逐品种挑最优，只比固定 ARIMA 好 0.04 个百分点，**事前挑模型基本无效**。

原因不是实现问题，而是信息边界：日收益率一阶自相关 −0.16~0.11（接近零），21 品种日均波动 0.71%，7 天自然波动约 1.9%，与实测误差几乎相等；MAPE 排名与回测窗口波动率排名相关系数 **r = 0.764**，说明「谁准」主要取决于那段窗口谁波动小。

这也是本项目最有价值的结论：**在只依赖价量特征的条件下，7 天尺度的农产品期货接近随机游走**。它解释了为什么要引入外部因子，也解释了为什么外部因子带来的增益同样有限（因子贡献度实测：价格自身 94~96%、量仓 3~6%、天气 0.2~0.7%、大盘 0.1~0.5%）。

## 文档索引

| 文档 | 说明 |
|------|------|
| `docs/环境配置文档.md` | JDK / Maven / MySQL / Python / Node 安装配置 |
| `docs/API接口文档.md` | 全部接口入参出参 |
| `docs/Agent设计文档.md` | 意图识别、工具、状态机 |
| `docs/sql/数据库设计说明.md` | 表结构与设计取舍 |
| `docs/sql/schema.sql` | 完整建表脚本 |
| `docs/第X周完成情况说明.md` | 第 1~8 周周报 |
| `docs/系统测试报告.md` | 测试范围、用例、结果 |
| `docs/交付物清单.md` | 交付内容与已知限制 |
| `docs/优化工作汇报_2026-12-03.md` | 数据扩展、模型修复、因子接入全过程 |

## 数据规模

- 价格：63,187 条日线，21 个农产品期货，2010-01 ~ 2026-12
- 外部因子：17,007 条（天气 / 库存 / 大盘）+ 基差 5,980 条
- 预测台账：3,444 条（含已回填真实值）
- 模型评估：21 品种 × 8 模型

## 许可

MIT License，见 [LICENSE](LICENSE)。
