package com.priceforecast.service.impl;

import com.priceforecast.entity.Goods;
import com.priceforecast.mapper.PriceDataMapper;
import com.priceforecast.service.GoodsService;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.ArgumentMatchers;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.mockito.Mockito.when;

/**
 * PriceDataService 单元测试
 * 用 Mockito 模拟 Mapper，不连真实数据库，覆盖边界与异常分支
 */
@ExtendWith(MockitoExtension.class)
class PriceDataServiceImplTest {

    @Mock
    private PriceDataMapper priceDataMapper;

    @Mock
    private GoodsService goodsService;

    private PriceDataServiceImpl service;

    @BeforeEach
    void setUp() {
        service = new PriceDataServiceImpl(priceDataMapper, goodsService);
    }

    // ==================== getStats ====================

    @Test
    @DisplayName("days <= 0：返回 code=400，且不访问数据库")
    void getStats_invalidDays_returns400() {
        Map<String, Object> result = service.getStats(1L, 0);

        assertEquals(400, result.get("code"));
        assertNotNull(result.get("message"));
        // 边界校验应在进库之前完成
        verifyNoInteractions(priceDataMapper);
    }

    @Test
    @DisplayName("负数天数：同样拒绝")
    void getStats_negativeDays_returns400() {
        Map<String, Object> result = service.getStats(1L, -5);
        assertEquals(400, result.get("code"));
        verifyNoInteractions(priceDataMapper);
    }

    @Test
    @DisplayName("空数据：返回 count=0，而不是 null（避免前端崩溃）")
    void getStats_emptyData_returnsCountZero() {
        Map<String, Object> raw = new HashMap<>();
        raw.put("cnt", 0L);
        raw.put("avg_price", null);
        raw.put("max_price", null);
        raw.put("min_price", null);
        when(priceDataMapper.selectStats(eq(1L), any(LocalDate.class), any(LocalDate.class)))
                .thenReturn(raw);

        Map<String, Object> result = service.getStats(1L, 30);

        assertEquals(200, result.get("code"));
        assertEquals(0, ((Number) result.get("count")).intValue());
        assertNotNull(result.get("message"));
        // 无数据时不应出现统计字段
        assertNull(result.get("avgPrice"));
    }

    @Test
    @DisplayName("Mapper 返回 null：也要给出友好空结果，不能抛 NPE")
    void getStats_nullRaw_returnsEmpty() {
        when(priceDataMapper.selectStats(eq(1L), any(LocalDate.class), any(LocalDate.class)))
                .thenReturn(null);

        Map<String, Object> result = service.getStats(1L, 30);

        assertEquals(200, result.get("code"));
        assertEquals(0, ((Number) result.get("count")).intValue());
    }

    @Test
    @DisplayName("正常数据：波动幅度 =（最高-最低）/最低*100")
    void getStats_normal_calculatesRangePercent() {
        Map<String, Object> raw = new HashMap<>();
        raw.put("cnt", 10L);
        raw.put("avg_price", new BigDecimal("100.0000"));
        raw.put("max_price", new BigDecimal("120.0000"));
        raw.put("min_price", new BigDecimal("80.0000"));
        when(priceDataMapper.selectStats(eq(1L), any(LocalDate.class), any(LocalDate.class)))
                .thenReturn(raw);

        Map<String, Object> result = service.getStats(1L, 30);

        BigDecimal range = (BigDecimal) result.get("rangePercent");
        // (120-80)/80*100 = 50
        assertEquals(0, range.compareTo(new BigDecimal("50.0000")));
        assertEquals(10L, result.get("count"));
    }

    @Test
    @DisplayName("最低价为 0：波动幅度置 null，不抛除零异常")
    void getStats_zeroMin_rangeIsNull() {
        Map<String, Object> raw = new HashMap<>();
        raw.put("cnt", 5L);
        raw.put("avg_price", BigDecimal.ZERO);
        raw.put("max_price", BigDecimal.ZERO);
        raw.put("min_price", BigDecimal.ZERO);
        when(priceDataMapper.selectStats(eq(1L), any(LocalDate.class), any(LocalDate.class)))
                .thenReturn(raw);

        Map<String, Object> result = service.getStats(1L, 30);

        assertNull(result.get("rangePercent"));
        assertEquals(5L, result.get("count"));
    }

    // ==================== compareGoods ====================

    @Test
    @DisplayName("compareGoods：非数字 id 抛 IllegalArgumentException（防注入）")
    void compareGoods_nonNumericId_throws() {
        assertThrows(IllegalArgumentException.class, () -> service.compareGoods("1,abc", 30));
        assertThrows(IllegalArgumentException.class, () -> service.compareGoods("1;DROP TABLE goods", 30));
    }

    @Test
    @DisplayName("compareGoods：天数为 0 或空入参时抛异常")
    void compareGoods_invalidParams_throws() {
        assertThrows(IllegalArgumentException.class, () -> service.compareGoods("1,2", 0));
        assertThrows(IllegalArgumentException.class, () -> service.compareGoods("", 30));
        assertThrows(IllegalArgumentException.class, () -> service.compareGoods(null, 30));
    }

    @Test
    @DisplayName("compareGoods：按入参顺序返回，并补齐商品名与日期字符串")
    void compareGoods_normal_groupsAndNamesGoods() {
        Goods corn = new Goods();
        corn.setId(4L);
        corn.setGoodsName("玉米");
        when(goodsService.listAll()).thenReturn(List.of(corn));

        List<Map<String, Object>> rows = new ArrayList<>();
        Map<String, Object> row = new HashMap<>();
        row.put("goodsId", 4L);
        row.put("priceDate", java.sql.Date.valueOf("2026-11-20"));
        row.put("price", new BigDecimal("2169.0000"));
        rows.add(row);
        when(priceDataMapper.selectForCompare(eq("4"), any(LocalDate.class), any(LocalDate.class)))
                .thenReturn(rows);

        List<Map<String, Object>> result = service.compareGoods("4", 30);

        assertEquals(1, result.size());
        assertEquals(4L, result.get(0).get("goodsId"));
        assertEquals("玉米", result.get(0).get("goodsName"));

        @SuppressWarnings("unchecked")
        List<Map<String, Object>> points = (List<Map<String, Object>>) result.get(0).get("list");
        assertEquals(1, points.size());
        // 日期必须格式化为 yyyy-MM-dd 字符串，避免序列化成时间戳
        assertEquals("2026-11-20", points.get(0).get("date"));
    }

    @Test
    @DisplayName("compareGoods：查不到数据时仍按入参返回空 list，商品名显示未知")
    void compareGoods_noData_returnsEmptyList() {
        when(goodsService.listAll()).thenReturn(List.of());
        when(priceDataMapper.selectForCompare(any(), any(LocalDate.class), any(LocalDate.class)))
                .thenReturn(List.of());

        List<Map<String, Object>> result = service.compareGoods("99", 30);

        assertEquals(1, result.size());
        assertEquals("未知商品", result.get(0).get("goodsName"));
        assertEquals(0, ((List<?>) result.get(0).get("list")).size());
    }
}
