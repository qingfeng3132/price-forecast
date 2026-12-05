package com.priceforecast.controller;

import com.priceforecast.entity.AlertThreshold;
import com.priceforecast.service.AlertService;
import org.springframework.format.annotation.DateTimeFormat;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.time.LocalDate;
import java.util.Map;

@RestController
@RequestMapping("/api/alert")
public class AlertController {

    private final AlertService alertService;

    public AlertController(AlertService alertService) {
        this.alertService = alertService;
    }

    /**
     * 查询告警记录（兼容两种用法）
     * 无分页参数 -> 返回全部 List（兼容旧 Agent 调用）
     * 带 page 参数 -> 返回 {total, page, pageSize, list}
     * GET /api/alert?goodsId=4&alertType=上涨&status=未处理&page=1&pageSize=10
     */
    @GetMapping
    public Object getAlerts(@RequestParam(required = false) Long goodsId,
                            @RequestParam(required = false) String alertType,
                            @RequestParam(required = false) String status,
                            @RequestParam(required = false) @DateTimeFormat(pattern = "yyyy-MM-dd") LocalDate startDate,
                            @RequestParam(required = false) @DateTimeFormat(pattern = "yyyy-MM-dd") LocalDate endDate,
                            @RequestParam(required = false) Integer page,
                            @RequestParam(required = false) Integer pageSize) {
        // 带 page 参数时走分页
        if (page != null || pageSize != null) {
            return alertService.pageAlerts(goodsId, alertType, status, startDate, endDate,
                    page == null ? 1 : page, pageSize == null ? 10 : pageSize);
        }
        // 兼容旧调用：只按 goodsId 过滤，返回列表
        if (goodsId != null) {
            return alertService.getAlertsByGoods(goodsId);
        }
        return alertService.getAllAlerts();
    }

    /**
     * 告警统计（按状态、按类型），供看板统计卡片使用
     * GET /api/alert/stats
     */
    @GetMapping("/stats")
    public Map<String, Object> stats() {
        return alertService.stats();
    }

    /**
     * 更新告警状态（标记已处理/已忽略）
     * PUT /api/alert/{id}/status
     * 请求体：{"status": "已处理"}
     */
    @PutMapping("/{id}/status")
    public Map<String, Object> updateStatus(@PathVariable Long id,
                                            @RequestBody Map<String, String> body) {
        String status = body.get("status");
        alertService.updateStatus(id, status);
        return Map.of("code", 200, "message", "成功");
    }

    /**
     * 查询阈值配置
     * GET /api/alert/threshold             -> 全部阈值
     * GET /api/alert/threshold?goodsId=4   -> 某商品阈值
     */
    @GetMapping("/threshold")
    public Object getThreshold(@RequestParam(required = false) Long goodsId) {
        if (goodsId == null) {
            return alertService.getAllThresholds();
        }
        return alertService.getThreshold(goodsId);
    }

    /**
     * 保存（新增/更新）阈值配置
     * POST /api/alert/threshold
     * 请求体：{"goodsId":4, "upThreshold":15, "downThreshold":10}
     */
    @PostMapping("/threshold")
    public Map<String, Object> saveThreshold(@RequestBody AlertThreshold threshold) {
        alertService.saveThreshold(threshold);
        return Map.of("code", 200, "message", "成功");
    }
}
