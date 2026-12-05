package com.priceforecast.mapper;

import com.priceforecast.entity.Forecast;
import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;
import org.apache.ibatis.annotations.Select;

import java.util.List;
import java.util.Map;

@Mapper
public interface ForecastMapper {

    /**
     * 查询某商品最新一次预测（未来 7 天），按预测日期升序
     * 取 model_name='ARIMA' 且 forecast_date 在最近一次预测批次内的记录
     */
    @Select("SELECT * FROM forecast WHERE goods_id = #{goodsId} AND model_name = #{modelName} " +
            "ORDER BY forecast_date ASC")
    List<Forecast> selectByGoodsAndModel(
            @Param("goodsId") Long goodsId,
            @Param("modelName") String modelName);

    /**
     * 查询某商品某模型下，预测日期 >= 指定日期的预测（用于拿未来 7 天）
     */
    @Select("SELECT * FROM forecast WHERE goods_id = #{goodsId} AND model_name = #{modelName} " +
            "AND forecast_date >= #{startDate} ORDER BY forecast_date ASC")
    List<Forecast> selectFuture(
            @Param("goodsId") Long goodsId,
            @Param("modelName") String modelName,
            @Param("startDate") java.time.LocalDate startDate);

    /**
     * 预测准确度 —— 系统整体（只统计各商品当前最优模型的记录）
     * 用一条独立查询而不是把 byModel 加权，避免 Naive_last 这类基线混进整体口径
     */
    @Select("""
            SELECT COUNT(*)                                 AS samples,
                   ROUND(AVG(fh.ape), 2)                    AS avgApe,
                   ROUND(MAX(fh.ape), 2)                    AS maxApe,
                   SUM(CASE WHEN ABS(fh.forecast_price - fh.base_price) / fh.base_price > 0.0005
                             AND (fh.forecast_price - fh.base_price)
                               * (fh.actual_price - fh.base_price) > 0
                            THEN 1 ELSE 0 END)              AS hits,
                   SUM(CASE WHEN ABS(fh.forecast_price - fh.base_price) / fh.base_price > 0.0005
                            THEN 1 ELSE 0 END)              AS dirSamples
            FROM forecast_history fh
            WHERE fh.actual_price IS NOT NULL
              AND fh.ape IS NOT NULL
              AND fh.issue_date >= #{startDate}
              AND EXISTS (SELECT 1 FROM model_eval me
                          WHERE me.goods_id = fh.goods_id
                            AND me.model_name = fh.model_name
                            AND me.is_best = 1)
            """)
    Map<String, Object> selectAccuracySummary(@Param("startDate") java.time.LocalDate startDate);

    /**
     * 预测准确度 —— 按模型汇总
     * <p>
     * 只统计两类模型：各商品当前的回测最优模型、以及朴素基线 Naive_last，
     * 这样前端可以直接对比「模型 vs 基线」的真实表现，而不是只有模型自己。
     * 方向命中：预测的涨跌方向与实际一致才算命中。
     */
    @Select("""
            SELECT fh.model_name                         AS modelName,
                   COUNT(*)                              AS samples,
                   ROUND(AVG(fh.ape), 2)                 AS avgApe,
                   ROUND(MAX(fh.ape), 2)                 AS maxApe,
                   SUM(CASE WHEN ABS(fh.forecast_price - fh.base_price) / fh.base_price > 0.0005
                             AND (fh.forecast_price - fh.base_price)
                               * (fh.actual_price - fh.base_price) > 0
                            THEN 1 ELSE 0 END)           AS hits,
                   SUM(CASE WHEN ABS(fh.forecast_price - fh.base_price) / fh.base_price > 0.0005
                            THEN 1 ELSE 0 END)           AS dirSamples
            FROM forecast_history fh
            WHERE fh.actual_price IS NOT NULL
              AND fh.ape IS NOT NULL
              AND fh.issue_date >= #{startDate}
              AND (fh.model_name = 'Naive_last'
                   OR EXISTS (SELECT 1 FROM model_eval me
                              WHERE me.goods_id = fh.goods_id
                                AND me.model_name = fh.model_name
                                AND me.is_best = 1))
            GROUP BY fh.model_name
            ORDER BY avgApe ASC
            """)
    List<Map<String, Object>> selectAccuracyByModel(@Param("startDate") java.time.LocalDate startDate);

    /**
     * 预测准确度 —— 按提前天数（1~7 步）汇总，用于看误差随预测跨度如何衰减
     */
    @Select("""
            SELECT fh.horizon               AS horizon,
                   COUNT(*)                 AS samples,
                   ROUND(AVG(fh.ape), 2)    AS avgApe
            FROM forecast_history fh
            WHERE fh.actual_price IS NOT NULL
              AND fh.issue_date >= #{startDate}
              AND EXISTS (SELECT 1 FROM model_eval me
                          WHERE me.goods_id = fh.goods_id
                            AND me.model_name = fh.model_name
                            AND me.is_best = 1)
            GROUP BY fh.horizon
            ORDER BY fh.horizon
            """)
    List<Map<String, Object>> selectAccuracyByHorizon(@Param("startDate") java.time.LocalDate startDate);

    /**
     * 预测准确度 —— 按预测发出日期汇总，用于画误差趋势线
     */
    @Select("""
            SELECT fh.issue_date            AS issueDate,
                   COUNT(*)                 AS samples,
                   ROUND(AVG(fh.ape), 2)    AS avgApe
            FROM forecast_history fh
            WHERE fh.actual_price IS NOT NULL
              AND fh.issue_date >= #{startDate}
              AND EXISTS (SELECT 1 FROM model_eval me
                          WHERE me.goods_id = fh.goods_id
                            AND me.model_name = fh.model_name
                            AND me.is_best = 1)
            GROUP BY fh.issue_date
            HAVING COUNT(*) >= 50
            ORDER BY fh.issue_date
            """)
    List<Map<String, Object>> selectAccuracyByDate(@Param("startDate") java.time.LocalDate startDate);

    /**
     * 预测准确度 —— 按商品汇总，用于找出「哪些品种预测得准、哪些不准」
     */
    @Select("""
            SELECT g.goods_name            AS goodsName,
                   COUNT(*)                AS samples,
                   ROUND(AVG(fh.ape), 2)   AS avgApe,
                   SUM(CASE WHEN ABS(fh.forecast_price - fh.base_price) / fh.base_price > 0.0005
                             AND (fh.forecast_price - fh.base_price)
                               * (fh.actual_price - fh.base_price) > 0
                            THEN 1 ELSE 0 END) AS hits,
                   SUM(CASE WHEN ABS(fh.forecast_price - fh.base_price) / fh.base_price > 0.0005
                            THEN 1 ELSE 0 END) AS dirSamples
            FROM forecast_history fh
            JOIN goods g ON g.id = fh.goods_id
            WHERE fh.actual_price IS NOT NULL
              AND fh.issue_date >= #{startDate}
              AND EXISTS (SELECT 1 FROM model_eval me
                          WHERE me.goods_id = fh.goods_id
                            AND me.model_name = fh.model_name
                            AND me.is_best = 1)
            GROUP BY fh.goods_id, g.goods_name
            ORDER BY avgApe DESC
            """)
    List<Map<String, Object>> selectAccuracyByGoods(@Param("startDate") java.time.LocalDate startDate);
}
