package com.priceforecast.entity;

import lombok.Data;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.time.LocalDateTime;

@Data
public class PriceAlert {
    private Long id;
    private Long goodsId;
    private String alertType;
    private BigDecimal changeRate;
    private BigDecimal threshold;
    /** 触发周期：单日（日内异动）/ 5日（累计趋势） */
    private String alertLevel;
    private String alertStatus;
    private String notifyChannel;
    private String notifyStatus;
    private LocalDate alertDate;
    private LocalDateTime createTime;
    private LocalDateTime handleTime;
}
