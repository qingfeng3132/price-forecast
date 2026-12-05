package com.priceforecast.entity;

import lombok.Data;

import java.math.BigDecimal;
import java.time.LocalDateTime;

/**
 * 模型评估结果（对应 model_eval 表）
 * 每个商品 × 每个模型 一条，记录回测指标与是否最优
 */
@Data
public class ModelEval {
    private Long id;
    private Long goodsId;
    private String modelName;
    private BigDecimal mae;
    private BigDecimal mape;
    private BigDecimal rmse;
    /** 是否最优模型：1 是，0 否 */
    private Integer isBest;
    private Integer trainSize;
    private Integer testSize;
    private LocalDateTime evalTime;
}
