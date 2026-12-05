# -*- coding: utf-8 -*-
"""
多模型预测对比模块（第 5 周优化项）

设计目标：
    1) 用统一接口封装多种预测模型，便于横向对比
    2) 必须包含「基线模型」——任何复杂模型先要打赢傻瓜基线才算有效
    3) 用滚动留出法（hold-out）计算 MAE / MAPE / RMSE，选 MAPE 最小的作为最优模型
    4) 可选依赖（XGBoost / Prophet）缺失时自动跳过，不阻断主流程

统一的模型接口：
    predict(series: pd.Series, steps: int) -> np.ndarray
    输入：按日期升序的价格序列、要预测的步数
    输出：长度为 steps 的预测值数组

模型清单：
    Naive_last   基线：用最后一天价格水平外推（随机游走假设）
    Naive_ma7    基线：用最近 7 日均价水平外推
    ARIMA        经典时间序列模型（自动定阶，d=1）
    HoltWinters  指数平滑（趋势 + 周季节性），纯 statsmodels，零额外依赖
    XGBoost      梯度提升树，把时间序列转成监督学习（滞后特征）
    Prophet      Meta 开源，擅长趋势 + 季节性（可选依赖）
"""
import warnings

import contextlib
import io

import numpy as np
import pandas as pd
from statsmodels.tsa.arima.model import ARIMA
from statsmodels.tsa.holtwinters import ExponentialSmoothing

warnings.filterwarnings("ignore")

# ===== 可选依赖探测：缺失不报错，只是不参与对比 =====
try:
    import xgboost as xgb
    HAS_XGBOOST = True
except Exception:
    HAS_XGBOOST = False

# Prophet 除了要装包，还需要 cmdstan 编译后端才能真正训练。
# 这里做一次「真实可用性探测」：构造实例失败就视为不可用，自动跳过。
HAS_PROPHET = False
try:
    # 屏蔽 prophet 导入 plotly 时的告警噪音
    with contextlib.redirect_stderr(io.StringIO()):
        from prophet import Prophet
        _probe = Prophet()   # cmdstan 未安装时这里会抛异常
        del _probe
    HAS_PROPHET = True
except Exception:
    HAS_PROPHET = False


# ============================================================
# 各模型的预测实现
# ============================================================

def predict_naive_last(series, steps, exog=None):
    """基线 1：最后一天价格重复（随机游走）"""
    return np.repeat(float(series.iloc[-1]), steps)


def predict_naive_ma7(series, steps, exog=None):
    """基线 2：最近 7 日均价重复"""
    window = series.iloc[-7:] if len(series) >= 7 else series
    return np.repeat(float(window.mean()), steps)


def _arima_fit(series, max_p=2, max_q=2):
    """
    ARIMA 自动定阶并返回拟合对象
    d 固定为 1（先差分消趋势），用 AIC 网格搜索 p、q
    返回 (fit, order, aic)
    """
    best_aic, best_order = np.inf, (1, 1, 1)
    for p in range(max_p + 1):
        for q in range(max_q + 1):
            if p == 0 and q == 0:
                continue
            try:
                fit = ARIMA(series, order=(p, 1, q)).fit()
                if fit.aic < best_aic:
                    best_aic, best_order = fit.aic, (p, 1, q)
            except Exception:
                continue
    fit = ARIMA(series, order=best_order).fit()
    return fit, best_order, float(best_aic)


def predict_arima(series, steps, exog=None, max_p=2, max_q=2):
    """ARIMA 点预测"""
    fit, _order, _aic = _arima_fit(series, max_p, max_q)
    # forecast 返回的是预测均值序列
    return np.asarray(fit.forecast(steps), dtype=float)


def predict_holtwinters(series, steps, exog=None):
    """
    Holt-Winters 指数平滑：趋势 + 周季节性（期货一周 5 个交易日）
    数据不足或季节拟合失败时降级为「仅趋势」
    """
    try:
        model = ExponentialSmoothing(
            series,
            trend="add",
            seasonal="add",
            seasonal_periods=5,
            initialization_method="estimated",
        )
        fit = model.fit(optimized=True)
    except Exception:
        # 降级：无季节性，只拟合趋势
        model = ExponentialSmoothing(series, trend="add", initialization_method="estimated")
        fit = model.fit()
    return np.asarray(fit.forecast(steps), dtype=float)


# 外部特征分组：可单独开关，用于严格 A/B 对比「到底哪类因子有用」
# 注意：库存/指数一律用「滞后」形式（lag1），因为它们在预测时点未来不可知，
#      用当期值会让训练集有真实值、预测集被压成常数，产生系统性偏移。
FEATURE_GROUPS = {
    "vol":     ["vol", "vol_ma5", "vol_ratio", "oi", "oi_ma5", "oi_chg"],       # 量仓
    "weather": ["t_mean", "precip_7d"],                                          # 主产区天气（未来有预报）
    "inv":     ["inv_lag1", "inv_ma5", "inv_chg"],                               # 交易所库存（滞后）
    "idx":     ["idx_chg_lag1", "idx_chg_ma5"],                                  # 大盘指数（滞后）
    # 基差：现货价与主力期货价之差。基差有均值回归特性，是价量之外
    # 信息量最强的基本面变量之一（升贴水过大往往预示期货要向现货靠拢）。
    # 只有 12/21 个品种有现货报价，缺失时该组自动不参与。
    "basis":   ["basis_rate", "basis_chg5", "basis_ma5"],
}
ALL_EXT_GROUPS = ("vol", "weather", "idx")

# 关于库存（inv）不进入预测模型的说明：
#   交易所库存只有约 67 个交易日的历史（2026-08 起），其余时段只能靠填充补，
#   而填充后的常数会让训练集出现「库存恒定」的伪规律、测试集却是真实波动，
#   实测导致红枣 MAPE 从 7.5% 恶化到 22%、鸡蛋从 4.4% 恶化到 16%。
#   因此库存只作为「市场情报」在前端展示，不作为预测特征。
#   若后续积累到足够长的历史，把 "inv" 加回 ALL_EXT_GROUPS 即可启用。


def _build_xgb_features(series, exog=None, groups=ALL_EXT_GROUPS):
    """
    把价格序列转成监督学习特征表

    基础特征（始终包含）：滞后 1/2/3/7 日、7/14 日均线、星期、月份、时间序号
    外部特征（按 groups 开关）：
      vol     —— 成交量、5日均量、量比、持仓量、5日均持仓、持仓变化率
      weather —— 主产区日均温、7日累计降水
      inv     —— 交易所库存、库存变化率、5日均库存
      idx     —— 上证指数日涨跌、5日均涨跌
    """
    df = pd.DataFrame({"y": series.astype(float).values}, index=series.index)
    df["lag1"] = df["y"].shift(1)
    df["lag2"] = df["y"].shift(2)
    df["lag3"] = df["y"].shift(3)
    df["lag7"] = df["y"].shift(7)
    df["ma7"] = df["y"].rolling(7).mean()
    df["ma14"] = df["y"].rolling(14).mean()
    df["ma20"] = df["y"].rolling(20).mean()
    # 波动率特征：树模型很难从原始价格自己推出「最近变毛躁了」，
    # 显式给 20 日收益率标准差，等于告诉模型当前处于高波动还是低波动状态
    ret1 = df["y"].pct_change()
    df["vol20"] = ret1.rolling(20).std()
    # 动量：价格相对 20 日均线的偏离度，衡量短期超买超卖
    df["mom20"] = df["y"] / df["ma20"] - 1
    df["weekday"] = df.index.weekday
    df["month"] = df.index.month
    df["t"] = np.arange(len(df))

    if exog is not None:
        ex = exog.reindex(series.index)

        if "vol" in groups:
            if "volume" in ex.columns and ex["volume"].notna().any():
                vol = ex["volume"].astype(float)
                df["vol"] = vol
                df["vol_ma5"] = vol.rolling(5).mean()
                df["vol_ratio"] = vol / vol.rolling(20).mean()
            if "open_interest" in ex.columns and ex["open_interest"].notna().any():
                oi = ex["open_interest"].astype(float)
                df["oi"] = oi
                df["oi_ma5"] = oi.rolling(5).mean()
                df["oi_chg"] = oi.pct_change()

        if "weather" in groups:
            if "t_mean" in ex.columns and ex["t_mean"].notna().any():
                df["t_mean"] = ex["t_mean"].astype(float)
            if "precip" in ex.columns and ex["precip"].notna().any():
                # 7 日累计降水比单日降水更能反映旱涝趋势
                df["precip_7d"] = ex["precip"].astype(float).rolling(7).sum()

        if "inv" in groups:
            if "inv" in ex.columns and ex["inv"].notna().any():
                inv = ex["inv"].astype(float)
                # 用滞后值：预测时点只知道「昨天的库存」，不知道未来库存
                df["inv_lag1"] = inv.shift(1)
                df["inv_ma5"] = inv.rolling(5).mean().shift(1)
                df["inv_chg"] = inv.pct_change().shift(1)

        if "idx" in groups:
            if "idx_chg" in ex.columns and ex["idx_chg"].notna().any():
                chg = ex["idx_chg"].astype(float)
                df["idx_chg_lag1"] = chg.shift(1)
                df["idx_chg_ma5"] = chg.rolling(5).mean().shift(1)

        if "basis" in groups:
            if "basis_rate" in ex.columns and ex["basis_rate"].notna().any():
                br = ex["basis_rate"].astype(float)
                # 基差是收盘后即可算出的当日值（不是未来信息），可以直接用当期
                df["basis_rate"] = br
                df["basis_chg5"] = br.diff(5)          # 基差 5 日变化，反映升贴水在收敛还是走阔
                df["basis_ma5"] = br.rolling(5).mean()

    # 量比/变化率在分母为 0 时会产生 inf，XGBoost 不接受 inf，统一转成 NaN 后丢弃
    df = df.replace([np.inf, -np.inf], np.nan)
    return df


XGB_BASE_COLS = ["lag1", "lag2", "lag3", "lag7", "ma7", "ma14", "ma20", "vol20", "mom20", "weekday", "month"]
# 注意：这里刻意不含「时间序号 t」。
#   历史只有 465 条时 t 无害，但扩到 3000+ 条后，树模型会从绝对时间上学到
#   伪趋势（把「第 2800 个交易日价格中枢在 3400」当成规律），外推到训练区间
#   之外时直接失效。实测鸡蛋因此把 7 天预测外推到比最新价高 12%。


def _xgb_feature_cols(df, groups=ALL_EXT_GROUPS):
    """按实际构造出的列决定特征集（某类因子缺失时自动退回）"""
    cols = list(XGB_BASE_COLS)
    for g in groups:
        for c in FEATURE_GROUPS[g]:
            if c in df.columns:
                cols.append(c)
    return cols


# 最近一次 XGBoost 训练得到的特征重要性（供「因子贡献度」接口读取）
_LAST_IMPORTANCE = {}


def _future_trading_days(last_date, n):
    """从 last_date 之后推算 n 个交易日（跳过周六日；期货只在工作日交易）"""
    days = []
    cur = last_date
    while len(days) < n:
        cur = cur + pd.Timedelta(days=1)
        if cur.weekday() < 5:
            days.append(cur)
    return days


def predict_xgboost(series, steps, exog=None, groups=ALL_EXT_GROUPS, regularize=False):
    """
    XGBoost 递归多步预测

    1) 用历史数据构造特征-标签，训练回归树
    2) 每一步用最新预测值回填价格特征，递归预测下一步

    外部特征处理（这是与「只吃价格曲线」的本质区别）：
    - 天气（t_mean / precip_7d）：**未来有预报**，直接用真实预报值（这是唯一能拿到未来真值的外生变量）
    - 库存（inv）：未来未知，按最后观测值持平
    - 指数（idx_chg）：未来未知，按 0 处理
    - 量仓（vol/oi）：未来未知，按最后观测值持平

    groups 控制使用哪几类外部特征，便于严格 A/B 对比。
    """
    if not HAS_XGBOOST:
        raise RuntimeError("xgboost 未安装")
    if len(series) < 20:
        raise ValueError("数据点不足，XGBoost 至少需要 20 个点")

    # 外部特征可能因缺失导致样本骤减，逐级退回保证能训练出模型
    df = _build_xgb_features(series, exog, groups)
    # 基差列允许缺失：XGBoost 原生支持 NaN，会为缺失值学一个默认分支。
    # 如果跟其他特征一起 dropna，有基差的品种会因为「基差历史只有一年」
    # 而把 4000+ 条价格历史里没有基差的部分全丢掉（实测只剩 495 条），
    # 得不偿失。
    _basis_only = set(FEATURE_GROUPS["basis"])
    df = df.dropna(subset=[c for c in df.columns if c not in _basis_only])
    used_groups = groups
    if len(df) < 20 and groups:
        used_groups = tuple(g for g in groups if g == "vol")
        df = _build_xgb_features(series, exog, used_groups).dropna() if used_groups else df
    if len(df) < 20:
        used_groups = ()
        df = _build_xgb_features(series, None, ()).dropna()
    if len(df) < 20:
        raise ValueError("有效样本不足，XGBoost 无法训练")

    cols = _xgb_feature_cols(df, used_groups)
    # 因子越多越容易拟合噪声（红枣、鸡蛋这类高波动品种尤其明显），
    # 因此全因子版使用更强的正则：更浅的树 + L2 惩罚 + 更大的叶子最小样本数
    if regularize:
        model = xgb.XGBRegressor(
            n_estimators=150,
            max_depth=2,
            learning_rate=0.04,
            subsample=0.85,
            colsample_bytree=0.8,
            reg_lambda=2.0,
            min_child_weight=5,
            random_state=42,
            objective="reg:squarederror",
        )
    else:
        model = xgb.XGBRegressor(
            n_estimators=200,
            max_depth=3,
            learning_rate=0.05,
            subsample=0.9,
            colsample_bytree=0.9,
            random_state=42,
            objective="reg:squarederror",
        )
    model.fit(df[cols], df["y"])

    # 记录特征重要性，供前端展示「模型在参考哪些因子」
    try:
        _LAST_IMPORTANCE.clear()
        _LAST_IMPORTANCE.update({
            "groups": list(used_groups),
            "features": {c: float(v) for c, v in zip(cols, model.feature_importances_)},
        })
    except Exception:
        pass

    future_dates = _future_trading_days(series.index[-1], steps)

    # ---- 预备未来外部特征 ----
    fut = {}
    hist_t, hist_p = [], []
    vol_hist = oi_hist = None
    inv_last = inv_ma5_last = inv_chg_last = None
    idx_last = idx_ma5_last = None
    basis_last = basis_ma5_last = basis_chg5_last = None

    if exog is not None:
        if "t_mean" in exog.columns:
            s = pd.to_numeric(exog["t_mean"], errors="coerce").dropna()
            hist_t = list(s.values)
        if "precip" in exog.columns:
            s = pd.to_numeric(exog["precip"], errors="coerce").dropna()
            hist_p = list(s.values)
        if "volume" in exog.columns:
            s = pd.to_numeric(exog["volume"], errors="coerce").dropna()
            vol_hist = s if len(s) else None
        if "open_interest" in exog.columns:
            s = pd.to_numeric(exog["open_interest"], errors="coerce").dropna()
            oi_hist = s if len(s) else None
        if "inv" in exog.columns:
            s = pd.to_numeric(exog["inv"], errors="coerce").dropna()
            if len(s):
                inv_last = float(s.iloc[-1])
                inv_ma5_last = float(s.iloc[-5:].mean())
                inv_chg_last = float(s.pct_change().iloc[-1]) if len(s) > 1 else 0.0
        if "idx_chg" in exog.columns:
            s = pd.to_numeric(exog["idx_chg"], errors="coerce").dropna()
            if len(s):
                idx_last = float(s.iloc[-1])
                idx_ma5_last = float(s.iloc[-5:].mean())
        if "basis_rate" in exog.columns:
            s = pd.to_numeric(exog["basis_rate"], errors="coerce").dropna()
            if len(s):
                basis_last = float(s.iloc[-1])
                basis_ma5_last = float(s.iloc[-5:].mean())
                basis_chg5_last = float(s.iloc[-1] - s.iloc[-6]) if len(s) > 5 else 0.0

        # 天气预报：exog 里已包含超出价格日期的天气记录（load_price_series_with_exog 保留）
        if hist_t:
            fut["t_mean"] = []
            for d in future_dates:
                if d in exog.index and pd.notna(exog.loc[d, "t_mean"]):
                    fut["t_mean"].append(float(exog.loc[d, "t_mean"]))
                else:
                    fut["t_mean"].append(hist_t[-1])
        if hist_p:
            fut["precip"] = []
            for d in future_dates:
                if d in exog.index and pd.notna(exog.loc[d, "precip"]):
                    fut["precip"].append(float(exog.loc[d, "precip"]))
                else:
                    fut["precip"].append(0.0)

    history = list(series.astype(float).values)
    preds = []
    for i, next_date in enumerate(future_dates):
        h_arr = np.asarray(history[-21:], dtype=float)
        h_ret = np.diff(h_arr) / h_arr[:-1] if len(h_arr) > 2 else np.array([])
        ma20_now = float(np.mean(history[-20:])) if len(history) >= 20 else float(np.mean(history))
        row = {
            "lag1": history[-1],
            "lag2": history[-2],
            "lag3": history[-3],
            "lag7": history[-7],
            "ma7": float(np.mean(history[-7:])),
            "ma14": float(np.mean(history[-14:])),
            # 以下三个必须每步重算：
            #   漏算会让它们退化成默认值 0，而训练时它们从不为 0，
            #   模型会因此进入完全没见过的特征区间，预测直接跑飞
            #   （实测鸡蛋 7 天预测因此比最新价高 14%）
            "ma20": ma20_now,
            "vol20": float(np.std(h_ret, ddof=1)) if len(h_ret) > 2 else 0.0,
            "mom20": float(history[-1] / ma20_now - 1.0) if ma20_now else 0.0,
            "weekday": next_date.weekday(),
            "month": next_date.month,
            "t": len(history),
        }

        # 量仓：最后值持平
        if vol_hist is not None and "vol" in cols:
            v_last = float(vol_hist.iloc[-1])
            v_ma20 = float(vol_hist.iloc[-20:].mean())
            row["vol"] = v_last
            row["vol_ma5"] = float(vol_hist.iloc[-5:].mean())
            row["vol_ratio"] = (v_last / v_ma20) if v_ma20 else 1.0
        if oi_hist is not None and "oi" in cols:
            row["oi"] = float(oi_hist.iloc[-1])
            row["oi_ma5"] = float(oi_hist.iloc[-5:].mean())
            row["oi_chg"] = 0.0

        # 天气：用未来预报（真实信息，不是猜的）
        if "t_mean" in cols and "t_mean" in fut:
            row["t_mean"] = fut["t_mean"][i]
        if "precip_7d" in cols and "precip" in fut:
            combined = hist_p + fut["precip"][: i + 1]
            row["precip_7d"] = float(np.sum(combined[-7:]))

        # 库存：用最后已知的滞后值（不假设未来库存，避免训练/预测分布不一致）
        if inv_last is not None:
            if "inv_lag1" in cols:
                row["inv_lag1"] = inv_last
            if "inv_ma5" in cols:
                row["inv_ma5"] = inv_ma5_last
            if "inv_chg" in cols:
                row["inv_chg"] = inv_chg_last or 0.0

        # 指数：用最后已知的涨跌（同样不假设未来）
        if idx_last is not None:
            if "idx_chg_lag1" in cols:
                row["idx_chg_lag1"] = idx_last
            if "idx_chg_ma5" in cols:
                row["idx_chg_ma5"] = idx_ma5_last

        # 基差：未来几天的现货未公布，按最后观测值持平（与量仓处理一致）
        if basis_last is not None:
            if "basis_rate" in cols:
                row["basis_rate"] = basis_last
            if "basis_ma5" in cols:
                row["basis_ma5"] = basis_ma5_last
            if "basis_chg5" in cols:
                row["basis_chg5"] = basis_chg5_last

        feat = pd.DataFrame([[float(row.get(c, 0.0)) for c in cols]], columns=cols)
        p = float(model.predict(feat)[0])
        preds.append(p)
        history.append(p)

    preds = np.asarray(preds, dtype=float)

    # 递归外推的物理约束：
    # 树模型每步都把上一步预测回填成特征，误差会一步步放大；而且当当前价
    # 处在历史低位/高位时，模型会按「长期均值」往回拉（鸡蛋跌到 3151 时
    # 直接被拉到 3566，7 天涨 14%，现实中需要 5 倍标准差）。
    # 这里用最近 20 天的日波动 σ 限定偏离幅度：最多 2σ√h。
    last_px = float(series.iloc[-1])
    recent = series.pct_change().tail(20).dropna()
    if len(recent) > 8 and last_px > 0:
        # 用 MAD 稳健估计，避免个别残留的换月/异常跳变把 σ 撑大
        med = float(np.median(recent.values))
        mad = float(np.median(np.abs(recent.values - med)))
        sigma = 1.4826 * mad if mad > 0 else float(recent.std())
        if np.isfinite(sigma) and sigma > 0:
            cap = 2.0 * sigma * np.sqrt(steps)
            dev = preds / last_px - 1.0
            preds = last_px * (1.0 + np.clip(dev, -cap, cap))
    return preds


def predict_prophet(series, steps, exog=None):
    """
    Prophet：趋势 + 周期性分解
    freq='B' 表示工作日，和期货交易日一致
    """
    if not HAS_PROPHET:
        raise RuntimeError("prophet 未安装")
    df = pd.DataFrame({"ds": series.index, "y": series.astype(float).values})
    model = Prophet(daily_seasonality=False, weekly_seasonality=True, yearly_seasonality=True)
    model.fit(df)
    future = model.make_future_dataframe(periods=steps, freq="B")
    forecast = model.predict(future)
    return np.asarray(forecast["yhat"].tail(steps).values, dtype=float)


def predict_xgboost_base(series, steps, exog=None):
    """XGBoost（基础版）：只用价格自身特征，忽略一切外部因子"""
    return predict_xgboost(series, steps, None, ())


def predict_xgboost_vol(series, steps, exog=None):
    """XGBoost（量仓版）：价格 + 成交量/持仓量"""
    return predict_xgboost(series, steps, exog, ("vol",))


def predict_xgboost_ext(series, steps, exog=None):
    """XGBoost（全因子版）：价格 + 量仓 + 天气 + 库存 + 大盘指数（使用强正则抑制过拟合）"""
    return predict_xgboost(series, steps, exog, ALL_EXT_GROUPS, regularize=True)


def predict_xgboost_basis(series, steps, exog=None):
    """
    XGBoost（含基差版）：在全因子基础上加入现货-期货基差

    只有 12/21 个农产品有现货报价（生意社覆盖范围），其余品种缺少 basis 列时
    特征构造会自动跳过该组，等价于全因子版，不会报错。
    """
    return predict_xgboost(series, steps, exog, ("vol", "weather", "idx", "basis"),
                           regularize=True)


# ============================================================
# 模型注册表（顺序即前端展示顺序）
# ============================================================

MODEL_REGISTRY = {
    "Naive_last": predict_naive_last,   # 基线，必须保留
    "Naive_ma7": predict_naive_ma7,     # 基线
    "ARIMA": predict_arima,
    "HoltWinters": predict_holtwinters,
}

if HAS_XGBOOST:
    # 三个变体并列参与回测择优：
    #   XGBoost      —— 仅价格，作为参照
    #   XGBoost_exog —— 加量仓
    #   XGBoost_ext  —— 加量仓 + 天气 + 库存 + 指数（本次新增的外部因子）
    MODEL_REGISTRY["XGBoost"] = predict_xgboost_base
    MODEL_REGISTRY["XGBoost_exog"] = predict_xgboost_vol
    MODEL_REGISTRY["XGBoost_ext"] = predict_xgboost_ext
    # 含现货基差的版本（仅对 12 个有现货报价的品种生效）
    MODEL_REGISTRY["XGBoost_basis"] = predict_xgboost_basis
if HAS_PROPHET:
    MODEL_REGISTRY["Prophet"] = predict_prophet


def available_models():
    """返回当前环境实际可用的模型名列表"""
    return list(MODEL_REGISTRY.keys())


def unavailable_models():
    """返回因依赖缺失而不可用的模型名（用于日志提示）"""
    miss = []
    if not HAS_XGBOOST:
        miss.append("XGBoost")
    if not HAS_PROPHET:
        miss.append("Prophet")
    return miss


# ============================================================
# 评估指标
# ============================================================

def calc_metrics(actual, predicted):
    """
    计算三个回测指标
    MAE  : 平均绝对误差，和价格同单位，直观
    MAPE : 平均绝对百分比误差，跨品种可比（选优主指标）
    RMSE : 均方根误差，对大误差更敏感
    """
    actual = np.asarray(actual, dtype=float)
    predicted = np.asarray(predicted, dtype=float)
    n = min(len(actual), len(predicted))
    actual, predicted = actual[:n], predicted[:n]

    mae = float(np.mean(np.abs(actual - predicted)))
    rmse = float(np.sqrt(np.mean((actual - predicted) ** 2)))

    # MAPE 要防止真实值为 0 导致除零
    mask = actual != 0
    if np.any(mask):
        mape = float(np.mean(np.abs((actual[mask] - predicted[mask]) / actual[mask])) * 100)
    else:
        mape = float("nan")
    return mae, mape, rmse


def _trim_regime_shift(series, ratio=3.0, window=30):
    """
    截断「合约规格变更」之前的早期历史段

    有的品种在历史上改过合约规则，价格水平整体跃迁不止一个数量级：
      纤维板 2019-09 合约从「元/张」改为「元/立方米」，价格 70 → 1300
      淀粉   2017-05 有一条 7.0 的脏数据（正常 2500）
    这种前后不可比的序列直接拼在一起训练，模型会学出完全错误的关系。

    做法：从最新往前，每 window 个点算一次中位数，一旦与「最近段中位数」
          相差超过 ratio 倍，就从那里截断（只保留之后同质的这段）。
    """
    n = len(series)
    if n < window * 4:
        return series
    vals = series.values.astype(float)
    ref = float(np.median(vals[-window:]))
    cut = 0
    for start in range(n - window, 0, -window):
        seg = vals[max(0, start - window):start]
        if len(seg) < window // 2:
            break
        med = float(np.median(seg))
        if not np.isfinite(med) or med <= 0:
            break
        if med > ref * ratio or med < ref / ratio:
            cut = start
            break
        ref = med
    return series.iloc[cut:] if cut else series


def clean_price_series(series, spike_ratio=2.0, regime_ratio=3.0):
    """
    价格序列清洗（只作用于建模输入，不改数据库原始数据）

    第一步：剔除孤立异常点——与前后 21 天中位数偏离超过 spike_ratio 倍。
            能清掉新浪接口偶发的 7.0 这种明显错误报价。
    第二步：截断合约规格变更前的历史段（见 _trim_regime_shift）。
    """
    if len(series) < 50:
        return series
    med = series.rolling(21, center=True, min_periods=5).median()
    dev = series / med
    spike = (dev > spike_ratio) | (dev < 1.0 / spike_ratio)
    if spike.any():
        series = series[~spike]
    return _trim_regime_shift(series, ratio=regime_ratio)


def detect_roll_points(series, exog=None, price_jump=0.06, oi_jump=0.15,
                       extreme_jump=0.10):
    """
    检测「主力合约换月」导致的假跳空

    背景：我们用 XX0 主力连续合约，交易所每次换主力时，新旧合约的价差会
          直接体现为连续序列的一次跳变。对苹果这种「季产年销」品种，
          5 月合约与 10 月合约天然差 1000~1500 元/吨，换月当天序列会
          "跌 14%"，但那天市场根本没跌——是换了标的。

    两级判定：
      一级（严格）：单日涨跌幅 > price_jump（默认 6%）**且** 持仓量变化 > oi_jump（15%）
                    —— 换月必然伴随移仓，这条最可靠
      二级（兜底）：单日涨跌幅 > extreme_jump（默认 10%）
                    —— 农产品期货涨跌停最多 9%、扩板 11%，单日超过 10%
                       基本不可能是真实成交，必为换月或数据错误，无条件处理

    这样能抓住苹果 2026-04-09（-14.6% + 持仓 +27.5%）这类典型换月，
    而放过红枣 2025-07-02（+13.9% 但持仓只 +11.5%）这种真实行情暴动。
    """
    r = series.pct_change()
    mask = r.abs() > price_jump
    if exog is not None and "open_interest" in exog.columns:
        oi = exog["open_interest"].reindex(series.index).astype(float)
        # 持仓量缺失时不做第二重过滤，避免整段失效
        if oi.notna().sum() > 10:
            oi_chg = oi.pct_change().abs()
            mask = mask & (oi_chg > oi_jump).fillna(False)
    # 二级兜底：涨跌幅超过任何期货品种的涨跌停，直接认定非真实成交
    mask = mask | (r.abs() > extreme_jump)
    return mask.fillna(False)


def repair_roll_gaps(series, exog=None, price_jump=0.06, oi_jump=0.15):
    """
    比例后复权：把换月跳空抹平，使连续合约变成可建模的平滑序列

    做法：在换月点 t，价格从 P(t-1) 跳到 P(t)。
          把 t 之前的全部价格乘以 P(t)/P(t-1)，即得到「以新合约为基准」的
          连续序列。多个换月点从早到晚依次累积相乘。

    关键性质：**序列最后一点不变**，所以预测值与当前最新价仍是同一尺度，
              不会污染对外展示的预测结果。

    返回 (修复后的 series, 换月标记 Series[bool])
    """
    mask = detect_roll_points(series, exog, price_jump, oi_jump)
    pos = np.where(mask.values)[0]
    if len(pos) == 0:
        return series, mask
    factor = np.ones(len(series))
    for t in pos:
        if t == 0:
            continue
        ratio = float(series.iloc[t]) / float(series.iloc[t - 1])
        if np.isfinite(ratio) and ratio > 0:
            factor[:t] *= ratio
    return pd.Series(series.values * factor, index=series.index), mask


def backtest(series, steps, test_size=14, exog=None, n_windows=1):
    """
    滚动留出法回测

    n_windows=1：只留最后 test_size 个点（原行为）
    n_windows>1：从末尾向前切 n_windows 个互不重叠的窗口，
                  每个窗口单独训练+预测，最后对各窗口 MAPE 取平均

    为什么要多窗口：单窗口结果完全由「那 14 天恰好平静还是暴动」决定。
                    实测猪肉单窗口 1.51%、滚动 6 窗口 3.07%，差一倍。
                    多窗口平均后才能反映模型的真实泛化能力。

    exog: 与 series 同索引的外生特征，可选
    返回 {model_name: {"mae":..,"mape":..,"rmse":..}}，失败模型不出现在结果里
    """
    if len(series) < test_size + 30:
        test_size = max(7, len(series) // 5)

    # 构造所有回测窗口 (train_end, test_start, test_end)
    windows = []
    for k in range(n_windows):
        end = len(series) - k * test_size
        if end - test_size < 120:      # 训练集至少 120 个点
            break
        windows.append((end - test_size, end - test_size, end))
    if not windows:
        windows = [(len(series) - test_size, len(series) - test_size, len(series))]

    results = {}
    for name, fn in MODEL_REGISTRY.items():
        per_window = []
        for train_end, test_start, test_end in windows:
            try:
                train = series.iloc[:train_end]
                test = series.iloc[test_start:test_end]
                train_exog = exog.iloc[:train_end] if exog is not None else None
                pred = fn(train, test_end - test_start, train_exog)
                mae, mape, rmse = calc_metrics(test.values, pred)
                if np.isfinite(mape):
                    per_window.append((mae, mape, rmse))
            except Exception as e:
                print(f"    [回测跳过] {name}: {type(e).__name__}: {e}")
                per_window = []
                break
        if per_window:
            arr = np.array(per_window)
            results[name] = {
                "mae": float(arr[:, 0].mean()),
                "mape": float(arr[:, 1].mean()),
                "rmse": float(arr[:, 2].mean()),
                "n_windows": len(per_window),
            }
    return results


def _model_sigma(name, series, test_size=14, exog=None):
    """
    用留出法估计某模型的预测残差标准差，用于给非 ARIMA 模型构造置信区间

    思路：留出最后 test_size 个点做测试集，用模型预测后与真实值相减，
          取残差标准差 σ，则 95% 区间约为 预测值 ± 1.96σ
    失败时退化为「一阶差分标准差」（至少给出一个量级合理的带宽）
    """
    fn = MODEL_REGISTRY.get(name)
    try:
        if len(series) < test_size + 20:
            test_size = max(7, len(series) // 5)
        train, test = series.iloc[:-test_size], series.iloc[-test_size:]
        train_exog = exog.iloc[:-test_size] if exog is not None else None
        pred = np.asarray(fn(train, test_size, train_exog), dtype=float)
        resid = np.asarray(test.values, dtype=float) - pred
        sigma = float(np.std(resid, ddof=1))
        if np.isfinite(sigma) and sigma > 0:
            return sigma
    except Exception:
        pass
    # 退化方案
    sigma = float(np.std(np.diff(series.values), ddof=1))
    return sigma if np.isfinite(sigma) and sigma > 0 else float(abs(np.mean(series)) * 0.01)


def predict_with_interval(name, series, steps, test_size=14, exog=None):
    """
    对指定模型做预测，并给出 95% 置信区间

    返回 (preds, lower, upper, meta)
    - ARIMA：用 statsmodels 的解析置信区间（更严谨）
    - 其他模型：用回测残差 σ 近似（preds ± 1.96σ）
    - meta 里带回 ARIMA 的 order / aic 等信息
    """
    if name not in MODEL_REGISTRY:
        name = "ARIMA"

    if name == "ARIMA":
        fit, order, aic = _arima_fit(series)
        fc = fit.get_forecast(steps=steps)
        preds = np.asarray(fc.predicted_mean, dtype=float)
        ci = fc.conf_int(alpha=0.05)
        lower = np.asarray(ci.iloc[:, 0], dtype=float)
        upper = np.asarray(ci.iloc[:, 1], dtype=float)
        return preds, lower, upper, {"order": list(order), "aic": aic, "interval": "stat"}

    preds = np.asarray(MODEL_REGISTRY[name](series, steps, exog), dtype=float)
    sigma = _model_sigma(name, series, test_size, exog)
    return preds, preds - 1.96 * sigma, preds + 1.96 * sigma, {"interval": "residual"}


# ============================================================
# 对外主入口：对一个商品的完整对比流程
# ============================================================

def compare_and_forecast(series, steps=7, test_size=14, exog=None, n_windows=4):
    """
    对一个价格序列做「多模型对比 + 预测」

    exog: 与 series 同索引的外生特征（成交量/持仓量），可选；
          有数据时 XGBoost 会额外使用量仓特征

    返回：
    {
      "models": [
         {"model_name": "ARIMA", "mae":.., "mape":.., "rmse":..,
          "is_best": 1, "predictions": [float, ...]},
         ...
      ],
      "best_model": "ARIMA",
      "unavailable": ["Prophet"],
      "train_size": 431,
      "test_size": 14
    }
    """
    if series is None or len(series) == 0:
        raise ValueError("价格序列为空")

    # 1) 回测打分（滚动 n_windows 个窗口取平均，避免单窗口碰运气）
    metrics = backtest(series, steps, test_size=test_size, exog=exog,
                       n_windows=n_windows)

    # 2) 选优：MAPE 最小（MAPE 无效时退回 MAE）
    best_model = None
    best_score = np.inf
    for name, m in metrics.items():
        score = m["mape"] if not np.isnan(m["mape"]) else m["mae"]
        if score < best_score:
            best_score = score
            best_model = name

    # 3) 用全量数据训练每个模型，产出未来 steps 天预测
    models_out = []
    for name, fn in MODEL_REGISTRY.items():
        try:
            preds = np.asarray(fn(series, steps, exog), dtype=float)
            # 预测值出现 NaN/异常值时判为失败
            if len(preds) != steps or np.any(~np.isfinite(preds)):
                raise ValueError("预测结果异常")
        except Exception as e:
            print(f"    [预测跳过] {name}: {type(e).__name__}: {e}")
            continue

        m = metrics.get(name, {"mae": None, "mape": None, "rmse": None})
        models_out.append({
            "model_name": name,
            "mae": m["mae"],
            "mape": m["mape"],
            "rmse": m["rmse"],
            "is_best": 1 if name == best_model else 0,
            "predictions": [round(float(x), 4) for x in preds],
        })

    if not models_out:
        raise RuntimeError("所有模型均预测失败")

    return {
        "models": models_out,
        "best_model": best_model,
        "unavailable": unavailable_models(),
        "train_size": int(len(series) - test_size),
        "test_size": int(test_size),
    }
