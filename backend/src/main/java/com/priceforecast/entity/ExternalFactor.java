package com.priceforecast.entity;

import lombok.Data;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.time.LocalDateTime;

/**
 * 外部影响因子（对应 external_factor 表）
 *
 * <p>价格不只受自身历史影响，还受主产区天气、交易所库存、大盘情绪等外部因素影响。
 * 本表按「因子类型 + 因子标识 + 日期」存储这些外部数据，供模型作为外生特征使用，
 * 也供前端在价格图上叠加展示。</p>
 *
 * <p>factorType 取值：
 * <ul>
 *   <li>weather   —— 主产区天气，value1=日均温(℃)，value2=降水量(mm)</li>
 *   <li>inventory —— 交易所库存，value1=库存量，value2=当日增减</li>
 *   <li>index     —— 大盘指数，value1=收盘价，value2=日涨跌幅(%)</li>
 * </ul>
 * </p>
 */
@Data
public class ExternalFactor {
    private Long id;
    private String factorType;
    private String factorKey;
    /** 关联商品 id；指数类因子为 null（全局因子） */
    private Long goodsId;
    private LocalDate factorDate;
    private BigDecimal value1;
    private BigDecimal value2;
    /** 说明，例如"吉林长春·玉米主产区" */
    private String meta;
    private LocalDateTime createTime;
}
