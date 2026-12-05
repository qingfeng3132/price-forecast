package com.priceforecast.service.impl;

import com.priceforecast.entity.AlertThreshold;
import com.priceforecast.entity.PriceAlert;
import com.priceforecast.mapper.AlertMapper;
import com.priceforecast.service.AlertService;
import org.springframework.stereotype.Service;

import java.time.LocalDate;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

@Service
public class AlertServiceImpl implements AlertService {

    private final AlertMapper alertMapper;

    // 构造器注入（遵循阿里巴巴Java开发手册）
    public AlertServiceImpl(AlertMapper alertMapper) {
        this.alertMapper = alertMapper;
    }

    @Override
    public List<PriceAlert> getAlertsByGoods(Long goodsId) {
        return alertMapper.selectAlertsByGoods(goodsId);
    }

    @Override
    public List<PriceAlert> getAllAlerts() {
        return alertMapper.selectAllAlerts();
    }

    @Override
    public AlertThreshold getThreshold(Long goodsId) {
        return alertMapper.selectThresholdByGoods(goodsId);
    }

    @Override
    public List<AlertThreshold> getAllThresholds() {
        return alertMapper.selectAllThresholds();
    }

    @Override
    public void saveThreshold(AlertThreshold threshold) {
        // 已存在则更新，不存在则插入
        AlertThreshold existing = alertMapper.selectThresholdByGoods(threshold.getGoodsId());
        if (existing == null) {
            alertMapper.insertThreshold(threshold);
        } else {
            alertMapper.updateThreshold(threshold);
        }
    }

    @Override
    public Map<String, Object> pageAlerts(Long goodsId, String alertType, String status,
                                          LocalDate startDate, LocalDate endDate, int page, int pageSize) {
        // 边界校验：页码和页大小必须合法
        if (page < 1) {
            page = 1;
        }
        if (pageSize < 1) {
            pageSize = 10;
        }
        int offset = (page - 1) * pageSize;

        long total = alertMapper.countAlerts(goodsId, alertType, status, startDate, endDate);
        List<PriceAlert> list = alertMapper.selectAlertsPage(
                goodsId, alertType, status, startDate, endDate, offset, pageSize);

        Map<String, Object> result = new HashMap<>();
        result.put("total", total);
        result.put("page", page);
        result.put("pageSize", pageSize);
        result.put("list", list);
        return result;
    }

    @Override
    public void updateStatus(Long id, String status) {
        // 校验状态值只允许三种
        if (!"未处理".equals(status) && !"已处理".equals(status) && !"已忽略".equals(status)) {
            throw new IllegalArgumentException("状态只能是 未处理/已处理/已忽略");
        }
        alertMapper.updateAlertStatus(id, status);
    }

    @Override
    public Map<String, Object> stats() {
        Map<String, Object> result = new HashMap<>();
        result.put("byStatus", alertMapper.countByStatus());
        result.put("byType", alertMapper.countByType());
        return result;
    }
}
