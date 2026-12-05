package com.priceforecast.service;

import com.priceforecast.entity.AlertThreshold;
import com.priceforecast.entity.PriceAlert;

import java.time.LocalDate;
import java.util.List;
import java.util.Map;

public interface AlertService {

    /** 查询某商品的告警记录 */
    List<PriceAlert> getAlertsByGoods(Long goodsId);

    /** 查询全部告警记录 */
    List<PriceAlert> getAllAlerts();

    /** 查询某商品的阈值配置 */
    AlertThreshold getThreshold(Long goodsId);

    /** 查询全部阈值配置 */
    List<AlertThreshold> getAllThresholds();

    /**
     * 保存（新增或更新）某商品的阈值配置
     * 已存在则更新，不存在则插入
     */
    void saveThreshold(AlertThreshold threshold);

    /**
     * 分页 + 多条件筛选查询告警记录
     * 返回 {total, list}
     */
    Map<String, Object> pageAlerts(Long goodsId, String alertType, String status,
                                   LocalDate startDate, LocalDate endDate, int page, int pageSize);

    /** 更新告警状态（未处理/已处理/已忽略） */
    void updateStatus(Long id, String status);

    /** 告警统计（按状态、按类型） */
    Map<String, Object> stats();
}
