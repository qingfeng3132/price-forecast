package com.priceforecast.service.impl;

import com.priceforecast.entity.AlertThreshold;
import com.priceforecast.entity.PriceAlert;
import com.priceforecast.mapper.AlertMapper;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

import java.math.BigDecimal;
import java.util.List;
import java.util.Map;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyInt;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.ArgumentMatchers.isNull;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.mockito.Mockito.when;

/**
 * AlertService 单元测试
 * 重点覆盖：状态值校验、阈值新增/更新分支、分页参数修正
 */
@ExtendWith(MockitoExtension.class)
class AlertServiceImplTest {

    @Mock
    private AlertMapper alertMapper;

    private AlertServiceImpl service;

    @BeforeEach
    void setUp() {
        service = new AlertServiceImpl(alertMapper);
    }

    // ==================== updateStatus ====================

    @Test
    @DisplayName("非法状态值：抛 IllegalArgumentException，且不写库")
    void updateStatus_invalidStatus_throws() {
        assertThrows(IllegalArgumentException.class, () -> service.updateStatus(1L, "随便填"));
        assertThrows(IllegalArgumentException.class, () -> service.updateStatus(1L, null));
        verifyNoInteractions(alertMapper);
    }

    @Test
    @DisplayName("合法状态：调用 Mapper 更新")
    void updateStatus_valid_callsMapper() {
        service.updateStatus(1L, "已处理");
        verify(alertMapper).updateAlertStatus(1L, "已处理");
    }

    @Test
    @DisplayName("合法状态：已忽略也能更新")
    void updateStatus_ignored_callsMapper() {
        service.updateStatus(2L, "已忽略");
        verify(alertMapper).updateAlertStatus(2L, "已忽略");
    }

    // ==================== saveThreshold ====================

    @Test
    @DisplayName("阈值不存在：执行 insert")
    void saveThreshold_notExists_inserts() {
        AlertThreshold t = new AlertThreshold();
        t.setGoodsId(4L);
        t.setUpThreshold(new BigDecimal("10"));
        t.setDownThreshold(new BigDecimal("-10"));

        when(alertMapper.selectThresholdByGoods(4L)).thenReturn(null);

        service.saveThreshold(t);

        verify(alertMapper).insertThreshold(t);
        verify(alertMapper, never()).updateThreshold(any());
    }

    @Test
    @DisplayName("阈值已存在：执行 update")
    void saveThreshold_exists_updates() {
        AlertThreshold t = new AlertThreshold();
        t.setGoodsId(4L);
        t.setUpThreshold(new BigDecimal("10"));

        AlertThreshold existing = new AlertThreshold();
        existing.setGoodsId(4L);
        when(alertMapper.selectThresholdByGoods(4L)).thenReturn(existing);

        service.saveThreshold(t);

        verify(alertMapper).updateThreshold(t);
        verify(alertMapper, never()).insertThreshold(any());
    }

    // ==================== pageAlerts ====================

    @Test
    @DisplayName("分页参数越界：page<1 修正为 1，pageSize<1 修正为 10")
    void pageAlerts_invalidPaging_fixed() {
        when(alertMapper.countAlerts(isNull(), isNull(), isNull(), isNull(), isNull())).thenReturn(0L);
        when(alertMapper.selectAlertsPage(isNull(), isNull(), isNull(), isNull(), isNull(), eq(0), eq(10)))
                .thenReturn(List.of());

        Map<String, Object> result = service.pageAlerts(null, null, null, null, null, 0, 0);

        assertEquals(1, result.get("page"));
        assertEquals(10, result.get("pageSize"));
        assertEquals(0L, result.get("total"));
    }

    @Test
    @DisplayName("分页偏移量计算：page=3,pageSize=10 时 offset=20")
    void pageAlerts_offsetCalculated() {
        when(alertMapper.countAlerts(any(), any(), any(), any(), any())).thenReturn(25L);
        when(alertMapper.selectAlertsPage(any(), any(), any(), any(), any(), eq(20), eq(10)))
                .thenReturn(List.of(new PriceAlert()));

        Map<String, Object> result = service.pageAlerts(null, "上涨", "未处理", null, null, 3, 10);

        assertEquals(25L, result.get("total"));
        assertEquals(3, result.get("page"));
        @SuppressWarnings("unchecked")
        List<PriceAlert> list = (List<PriceAlert>) result.get("list");
        assertEquals(1, list.size());
    }

    // ==================== stats ====================

    @Test
    @DisplayName("统计：聚合 byStatus 与 byType 两个维度")
    void stats_returnsBothDimensions() {
        when(alertMapper.countByStatus()).thenReturn(List.of());
        when(alertMapper.countByType()).thenReturn(List.of());

        Map<String, Object> result = service.stats();

        assertEquals(true, result.containsKey("byStatus"));
        assertEquals(true, result.containsKey("byType"));
        verify(alertMapper).countByStatus();
        verify(alertMapper).countByType();
    }
}
