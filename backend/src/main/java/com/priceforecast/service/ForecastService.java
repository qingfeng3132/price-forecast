package com.priceforecast.service;

import com.priceforecast.entity.Forecast;

import java.time.LocalDate;
import java.util.List;
import java.util.Map;

public interface ForecastService {

    /**
     * 查询某商品「当前最优模型」的未来 7 天预测
     * 最优模型由 model_eval 表 is_best 决定，无评估数据时回退 ARIMA
     */
    List<Forecast> getFutureForecast(Long goodsId);

    /**
     * 查询某商品某模型、从指定日期起的预测
     */
    List<Forecast> getForecastFrom(Long goodsId, String modelName, LocalDate startDate);

    /**
     * 多模型对比：返回各模型回测指标 + 未来 7 天预测曲线 + 最优模型
     * 结构：{goodsId, bestModel, count, models:[{modelName, mae, mape, rmse, isBest, predictions:[...]}]}
     */
    Map<String, Object> compareModels(Long goodsId);

    /**
     * 预测准确度核算：基于 forecast_history 台账，统计「已经到期」的预测真实误差
     * <p>
     * 与 compareModels 里的 MAPE 不同——那是回测推演值，这里是系统真正给出过的
     * 预测与真实行情的逐日对照，是「上线以来到底准不准」的唯一可信答案。
     *
     * @param days 统计最近多少个自然日
     */
    Map<String, Object> getAccuracy(int days);
}
