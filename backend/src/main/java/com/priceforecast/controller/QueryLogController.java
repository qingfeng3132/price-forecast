package com.priceforecast.controller;

import com.priceforecast.entity.QueryLog;
import com.priceforecast.service.QueryLogService;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.util.List;
import java.util.Map;

@RestController
@RequestMapping("/api/query-log")
public class QueryLogController {

    private final QueryLogService queryLogService;

    public QueryLogController(QueryLogService queryLogService) {
        this.queryLogService = queryLogService;
    }

    /**
     * 记录一条用户查询
     * POST /api/query-log
     * 请求体：{"userId":"u1","sessionId":"s1","queryContent":"查猪肉价格","intentType":"price_query","responseTimeMs":120}
     */
    @PostMapping
    public Map<String, Object> record(@RequestBody QueryLog log) {
        queryLogService.record(log);
        return Map.of("code", 200, "message", "成功");
    }

    /**
     * 查询最近 N 条查询记录
     * GET /api/query-log?limit=50
     */
    @GetMapping
    public List<QueryLog> listRecent(@RequestParam(defaultValue = "50") int limit) {
        return queryLogService.listRecent(limit);
    }
}
