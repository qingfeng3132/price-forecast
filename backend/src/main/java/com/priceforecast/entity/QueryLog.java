package com.priceforecast.entity;

import lombok.Data;

import java.time.LocalDateTime;

/**
 * 用户查询记录实体（对应 query_log 表）
 */
@Data
public class QueryLog {
    private Long id;
    private String userId;
    private String sessionId;
    private String queryContent;
    private String intentType;
    private Integer responseTimeMs;
    private LocalDateTime createTime;
}
