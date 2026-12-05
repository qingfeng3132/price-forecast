package com.priceforecast.service.impl;

import com.priceforecast.entity.Forecast;
import com.priceforecast.entity.ModelEval;
import com.priceforecast.mapper.ForecastMapper;
import com.priceforecast.mapper.ModelEvalMapper;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.when;

/**
 * ForecastService 单元测试
 * <p>
 * 重点覆盖第 8 周新增的「预测准确度核算」getAccuracy：
 * 空数据降级、方向命中率口径、基线提取、逐品种补算、天数参数保护。
 * 以及原有 compareModels 的字段组装。
 */
@ExtendWith(MockitoExtension.class)
class ForecastServiceImplTest {

    @Mock
    private ForecastMapper forecastMapper;

    @Mock
    private ModelEvalMapper modelEvalMapper;

    private ForecastServiceImpl service;

    @BeforeEach
    void setUp() {
        service = new ForecastServiceImpl(forecastMapper, modelEvalMapper);
    }

    /** 构造一行准确度统计（模拟 MyBatis 返回的 Map） */
    private Map<String, Object> row(String model, long samples, double avgApe,
                                    long hits, long dirSamples) {
        Map<String, Object> m = new HashMap<>();
        m.put("modelName", model);
        m.put("samples", samples);
        m.put("avgApe", BigDecimal.valueOf(avgApe));
        m.put("maxApe", BigDecimal.valueOf(avgApe * 3));
        m.put("hits", BigDecimal.valueOf(hits));
        m.put("dirSamples", BigDecimal.valueOf(dirSamples));
        return m;
    }

    // ==================== getAccuracy ====================

    @Test
    @DisplayName("台账为空：summary 样本数 0，各指标为 null，不抛异常")
    void getAccuracy_noData_returnsEmptySummary() {
        when(forecastMapper.selectAccuracySummary(any())).thenReturn(null);
        when(forecastMapper.selectAccuracyByModel(any())).thenReturn(Collections.emptyList());
        when(forecastMapper.selectAccuracyByHorizon(any())).thenReturn(Collections.emptyList());
        when(forecastMapper.selectAccuracyByDate(any())).thenReturn(Collections.emptyList());
        when(forecastMapper.selectAccuracyByGoods(any())).thenReturn(Collections.emptyList());

        Map<String, Object> result = service.getAccuracy(30);

        @SuppressWarnings("unchecked")
        Map<String, Object> summary = (Map<String, Object>) result.get("summary");
        assertEquals(0L, summary.get("samples"));
        assertNull(summary.get("avgApe"));
        assertNull(summary.get("hitRate"));
        assertEquals(30, result.get("days"));
        // 空数据时不应该有基线对象
        assertNull(result.get("baseline"));
    }

    @Test
    @DisplayName("正常数据：方向命中率 = hits / dirSamples，保留一位小数")
    void getAccuracy_normal_hitRateCalculated() {
        when(forecastMapper.selectAccuracySummary(any()))
                .thenReturn(row("XGBoost_ext", 1617, 1.94, 593, 1000));
        when(forecastMapper.selectAccuracyByModel(any()))
                .thenReturn(List.of(row("XGBoost_ext", 1617, 1.94, 593, 1000)));
        when(forecastMapper.selectAccuracyByHorizon(any())).thenReturn(Collections.emptyList());
        when(forecastMapper.selectAccuracyByDate(any())).thenReturn(Collections.emptyList());
        when(forecastMapper.selectAccuracyByGoods(any())).thenReturn(Collections.emptyList());

        Map<String, Object> result = service.getAccuracy(30);

        @SuppressWarnings("unchecked")
        Map<String, Object> summary = (Map<String, Object>) result.get("summary");
        assertEquals(1617L, summary.get("samples"));
        assertEquals(1.94, (Double) summary.get("avgApe"), 1e-9);
        // 593/1000 = 59.3%
        assertEquals(59.3, (Double) summary.get("hitRate"), 1e-9);
        assertEquals(1000L, summary.get("dirSamples"));
    }

    @Test
    @DisplayName("模型恒预测持平（dirSamples=0）：命中率为 null 而不是 0%")
    void getAccuracy_zeroDirectionSamples_hitRateNull() {
        // 基线 Naive_last 永远预测"最新价"，没有方向，不能算成 0% 拉低观感
        when(forecastMapper.selectAccuracySummary(any()))
                .thenReturn(row("Naive_last", 1617, 1.86, 0, 0));
        when(forecastMapper.selectAccuracyByModel(any())).thenReturn(Collections.emptyList());
        when(forecastMapper.selectAccuracyByHorizon(any())).thenReturn(Collections.emptyList());
        when(forecastMapper.selectAccuracyByDate(any())).thenReturn(Collections.emptyList());
        when(forecastMapper.selectAccuracyByGoods(any())).thenReturn(Collections.emptyList());

        Map<String, Object> result = service.getAccuracy(30);

        @SuppressWarnings("unchecked")
        Map<String, Object> summary = (Map<String, Object>) result.get("summary");
        assertNull(summary.get("hitRate"));
        assertEquals(1617L, summary.get("samples"));
    }

    @Test
    @DisplayName("基线对比：从 byModel 里把 Naive_last 单独摘出来")
    void getAccuracy_baselineExtracted() {
        List<Map<String, Object>> byModel = new ArrayList<>();
        byModel.add(row("XGBoost_exog", 154, 1.04, 85, 136));
        byModel.add(row("Naive_last", 1617, 1.86, 48, 74));

        when(forecastMapper.selectAccuracySummary(any()))
                .thenReturn(row("XGBoost_exog", 154, 1.04, 85, 136));
        when(forecastMapper.selectAccuracyByModel(any())).thenReturn(byModel);
        when(forecastMapper.selectAccuracyByHorizon(any())).thenReturn(Collections.emptyList());
        when(forecastMapper.selectAccuracyByDate(any())).thenReturn(Collections.emptyList());
        when(forecastMapper.selectAccuracyByGoods(any())).thenReturn(Collections.emptyList());

        Map<String, Object> result = service.getAccuracy(30);

        @SuppressWarnings("unchecked")
        Map<String, Object> baseline = (Map<String, Object>) result.get("baseline");
        assertNotNull(baseline);
        assertEquals(1.86, (Double) baseline.get("avgApe"), 1e-9);
        assertEquals(1617L, baseline.get("samples"));
        // 48/74 = 64.86... → 64.9
        assertEquals(64.9, (Double) baseline.get("hitRate"), 1e-9);
    }

    @Test
    @DisplayName("逐品种：补算每个品种的命中率，缺方向样本时为 null")
    void getAccuracy_byGoods_hitRateFilled() {
        Map<String, Object> g1 = row(null, 77, 9.44, 50, 77);
        g1.put("modelName", null);
        g1.put("goodsName", "鲜苹果");
        Map<String, Object> g2 = row(null, 77, 1.86, 0, 0);
        g2.put("goodsName", "豆一");

        when(forecastMapper.selectAccuracySummary(any())).thenReturn(null);
        when(forecastMapper.selectAccuracyByModel(any())).thenReturn(Collections.emptyList());
        when(forecastMapper.selectAccuracyByHorizon(any())).thenReturn(Collections.emptyList());
        when(forecastMapper.selectAccuracyByDate(any())).thenReturn(Collections.emptyList());
        when(forecastMapper.selectAccuracyByGoods(any())).thenReturn(List.of(g1, g2));

        Map<String, Object> result = service.getAccuracy(30);

        @SuppressWarnings("unchecked")
        List<Map<String, Object>> goods = (List<Map<String, Object>>) result.get("byGoods");
        assertEquals(2, goods.size());
        // 50/77 = 64.93... → 64.9
        assertEquals(64.9, (Double) goods.get(0).get("hitRate"), 1e-9);
        assertNull(goods.get(1).get("hitRate"));
    }

    @Test
    @DisplayName("天数参数保护：0 或负数按 1 天处理，startDate 不早于今天")
    void getAccuracy_nonPositiveDays_guarded() {
        when(forecastMapper.selectAccuracySummary(any())).thenReturn(null);
        when(forecastMapper.selectAccuracyByModel(any())).thenReturn(Collections.emptyList());
        when(forecastMapper.selectAccuracyByHorizon(any())).thenReturn(Collections.emptyList());
        when(forecastMapper.selectAccuracyByDate(any())).thenReturn(Collections.emptyList());
        when(forecastMapper.selectAccuracyByGoods(any())).thenReturn(Collections.emptyList());

        Map<String, Object> result = service.getAccuracy(-5);

        String startDate = (String) result.get("startDate");
        assertEquals(LocalDate.now().minusDays(1).toString(), startDate);
    }

    // ==================== compareModels ====================

    @Test
    @DisplayName("多模型对比：字段完整，最优模型与预测曲线正确归位")
    void compareModels_mapsFields() {
        ModelEval me1 = new ModelEval();
        me1.setModelName("ARIMA");
        me1.setMape(BigDecimal.valueOf(1.23));
        me1.setMae(BigDecimal.valueOf(40));
        me1.setRmse(BigDecimal.valueOf(55));
        me1.setIsBest(0);

        ModelEval me2 = new ModelEval();
        me2.setModelName("Naive_last");
        me2.setMape(BigDecimal.valueOf(1.86));
        me2.setIsBest(1);

        Forecast f = new Forecast();
        f.setModelName("ARIMA");
        f.setForecastPrice(BigDecimal.valueOf(3000));

        when(modelEvalMapper.selectByGoods(1L)).thenReturn(List.of(me1, me2));
        when(forecastMapper.selectByGoodsAndModel(1L, "ARIMA")).thenReturn(List.of(f));
        when(forecastMapper.selectByGoodsAndModel(1L, "Naive_last")).thenReturn(Collections.emptyList());
        when(modelEvalMapper.selectBestModelName(1L)).thenReturn("Naive_last");

        Map<String, Object> result = service.compareModels(1L);

        assertEquals(1L, result.get("goodsId"));
        assertEquals("Naive_last", result.get("bestModel"));
        assertEquals(2, result.get("count"));
        assertEquals(1, result.get("predictionCount"));

        @SuppressWarnings("unchecked")
        List<Map<String, Object>> models = (List<Map<String, Object>>) result.get("models");
        assertEquals(2, models.size());
        assertEquals("ARIMA", models.get(0).get("modelName"));
        assertEquals(false, models.get(0).get("isBest"));
        assertEquals(true, models.get(1).get("isBest"));
        assertTrue(((List<?>) models.get(0).get("predictions")).size() == 1);
    }
}
