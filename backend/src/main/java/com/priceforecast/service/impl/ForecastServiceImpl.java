package com.priceforecast.service.impl;

import com.priceforecast.entity.Forecast;
import com.priceforecast.entity.ModelEval;
import com.priceforecast.mapper.ForecastMapper;
import com.priceforecast.mapper.ModelEvalMapper;
import com.priceforecast.service.ForecastService;
import org.springframework.stereotype.Service;

import java.time.LocalDate;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

@Service
public class ForecastServiceImpl implements ForecastService {

    private final ForecastMapper forecastMapper;
    private final ModelEvalMapper modelEvalMapper;

    // 构造器注入（遵循阿里巴巴Java开发手册，不用 @Autowired 字段注入）
    public ForecastServiceImpl(ForecastMapper forecastMapper, ModelEvalMapper modelEvalMapper) {
        this.forecastMapper = forecastMapper;
        this.modelEvalMapper = modelEvalMapper;
    }

    @Override
    public List<Forecast> getFutureForecast(Long goodsId) {
        // 优先返回回测最优模型的预测；没有评估数据时回退 ARIMA（兼容旧数据）
        String bestModel = modelEvalMapper.selectBestModelName(goodsId);
        if (bestModel == null || bestModel.isEmpty()) {
            bestModel = "ARIMA";
        }
        return forecastMapper.selectByGoodsAndModel(goodsId, bestModel);
    }

    @Override
    public List<Forecast> getForecastFrom(Long goodsId, String modelName, LocalDate startDate) {
        return forecastMapper.selectFuture(goodsId, modelName, startDate);
    }

    @Override
    public Map<String, Object> compareModels(Long goodsId) {
        // 1. 查该商品所有模型的评估指标（已按 MAPE 升序）
        List<ModelEval> evals = modelEvalMapper.selectByGoods(goodsId);

        // 2. 组装每个模型的指标 + 预测曲线
        List<Map<String, Object>> models = new ArrayList<>();
        int count = 0;
        for (ModelEval me : evals) {
            List<Forecast> predictions = forecastMapper.selectByGoodsAndModel(goodsId, me.getModelName());
            count += predictions.size();

            Map<String, Object> item = new HashMap<>();
            item.put("modelName", me.getModelName());
            item.put("mae", me.getMae());
            item.put("mape", me.getMape());
            item.put("rmse", me.getRmse());
            item.put("isBest", me.getIsBest() != null && me.getIsBest() == 1);
            item.put("trainSize", me.getTrainSize());
            item.put("testSize", me.getTestSize());
            item.put("predictions", predictions);
            models.add(item);
        }

        // 3. 组装整体返回（bestModel 可能为 null，不能用 Map.of）
        String bestModel = modelEvalMapper.selectBestModelName(goodsId);
        Map<String, Object> result = new HashMap<>();
        result.put("code", 200);
        result.put("goodsId", goodsId);
        result.put("bestModel", bestModel);
        result.put("count", models.size());
        result.put("predictionCount", count);
        result.put("models", models);
        return result;
    }

    @Override
    public Map<String, Object> getAccuracy(int days) {
        LocalDate startDate = LocalDate.now().minusDays(Math.max(1, days));

        Map<String, Object> sumRow = forecastMapper.selectAccuracySummary(startDate);
        List<Map<String, Object>> byModel = forecastMapper.selectAccuracyByModel(startDate);
        List<Map<String, Object>> byHorizon = forecastMapper.selectAccuracyByHorizon(startDate);
        List<Map<String, Object>> byDate = forecastMapper.selectAccuracyByDate(startDate);
        List<Map<String, Object>> byGoods = forecastMapper.selectAccuracyByGoods(startDate);

        // 汇总：只统计各商品「当前最优模型」的记录，代表系统整体水平
        Map<String, Object> summary = new HashMap<>();
        long totalSamples = sumRow == null ? 0 : toLong(sumRow.get("samples"));
        if (totalSamples == 0) {
            summary.put("samples", 0L);
            summary.put("avgApe", null);
            summary.put("hitRate", null);
            summary.put("bestModel", null);
        } else {
            long dirSamples = toLong(sumRow.get("dirSamples"));
            long hits = toLong(sumRow.get("hits"));
            summary.put("samples", totalSamples);
            summary.put("avgApe", toDouble(sumRow.get("avgApe")));
            summary.put("maxApe", toDouble(sumRow.get("maxApe")));
            summary.put("dirSamples", dirSamples);
            // 方向命中率只在「模型确实给出了方向」的样本上算，
            // 否则恒预测持平的基线会被算成 0%，没有可比性
            summary.put("hitRate", dirSamples > 0
                    ? Math.round(hits * 1000.0 / dirSamples) / 10.0 : null);
        }

        // 基线对比：把 Naive_last 拉出来单独给出，方便判断模型是否真的比"照着最新价猜"强
        Map<String, Object> baseline = null;
        for (Map<String, Object> m : byModel) {
            if ("Naive_last".equals(m.get("modelName"))) {
                baseline = new HashMap<>();
                long dirSamples = toLong(m.get("dirSamples"));
                long hits = toLong(m.get("hits"));
                baseline.put("avgApe", toDouble(m.get("avgApe")));
                baseline.put("samples", toLong(m.get("samples")));
                baseline.put("dirSamples", dirSamples);
                baseline.put("hitRate", dirSamples > 0
                        ? Math.round(hits * 1000.0 / dirSamples) / 10.0 : null);
                break;
            }
        }

        // 逐品种补算命中率，前端表格直接可用
        for (Map<String, Object> g : byGoods) {
            long dirSamples = toLong(g.get("dirSamples"));
            long hits = toLong(g.get("hits"));
            g.put("hitRate", dirSamples > 0
                    ? Math.round(hits * 1000.0 / dirSamples) / 10.0 : null);
        }

        Map<String, Object> result = new HashMap<>();
        result.put("code", 200);
        result.put("days", days);
        result.put("startDate", startDate.toString());
        result.put("summary", summary);
        result.put("baseline", baseline);
        result.put("byModel", byModel);
        result.put("byHorizon", byHorizon);
        result.put("byDate", byDate);
        result.put("byGoods", byGoods);
        return result;
    }

    private static long toLong(Object v) {
        if (v == null) {
            return 0L;
        }
        return v instanceof Number n ? n.longValue() : 0L;
    }

    private static Double toDouble(Object v) {
        return v instanceof Number n ? n.doubleValue() : null;
    }
}
