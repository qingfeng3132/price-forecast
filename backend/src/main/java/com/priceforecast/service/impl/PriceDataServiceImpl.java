package com.priceforecast.service.impl;

import com.priceforecast.entity.Goods;
import com.priceforecast.entity.PriceData;
import com.priceforecast.mapper.PriceDataMapper;
import com.priceforecast.service.GoodsService;
import com.priceforecast.service.PriceDataService;
import org.springframework.stereotype.Service;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.time.LocalDate;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

@Service
public class PriceDataServiceImpl implements PriceDataService {
    private final PriceDataMapper priceDataMapper;
    private final GoodsService goodsService;

    public PriceDataServiceImpl(PriceDataMapper priceDataMapper, GoodsService goodsService) {
        this.priceDataMapper = priceDataMapper;
        this.goodsService = goodsService;
    }

    @Override
    public List<PriceData> queryByGoodsAndDateRange(Long goodsId, LocalDate startDate, LocalDate endDate) {
        return priceDataMapper.selectByGoodsAndDateRange(goodsId, startDate, endDate);
    }

    @Override
    public int batchInsert(List<PriceData> list) {
        int count = 0;
        for (PriceData item : list) {
            count += priceDataMapper.insert(item);
        }
        return count;
    }

    @Override
    public Map<String, Object> getStats(Long goodsId, int days) {
        // 1. 边界校验：天数必须大于 0
        if (days <= 0) {
            Map<String, Object> err = new HashMap<>();
            err.put("code", 400);
            err.put("message", "天数必须大于 0");
            return err;
        }

        // 2. 后端自己算日期
        LocalDate endDate = LocalDate.now();
        LocalDate startDate = endDate.minusDays(days);

        // 3. 调 Mapper 执行聚合 SQL
        Map<String, Object> raw = priceDataMapper.selectStats(goodsId, startDate, endDate);

        // 4. 空数据处理：查不到数据时返回友好提示，别返回 null
        Object cntObj = raw == null ? null : raw.get("cnt");
        if (raw == null || cntObj == null || ((Number) cntObj).longValue() == 0 || raw.get("avg_price") == null) {
            Map<String, Object> empty = new HashMap<>();
            empty.put("code", 200);
            empty.put("goodsId", goodsId);
            empty.put("count", 0);
            empty.put("message", "该时间段暂无数据");
            return empty;
        }

        // 5. 取出聚合结果，转 BigDecimal
        BigDecimal avg = (BigDecimal) raw.get("avg_price");
        BigDecimal max = (BigDecimal) raw.get("max_price");
        BigDecimal min = (BigDecimal) raw.get("min_price");
        long count = ((Number) raw.get("cnt")).longValue();

        // 6. 波动幅度 = (最高-最低)/最低*100，放 Java 算避免 SQL 除 0
        BigDecimal range;
        if (min.compareTo(BigDecimal.ZERO) == 0) {
            range = null; // 最低价为 0，无法计算波动幅度
        } else {
            range = max.subtract(min)
                       .divide(min, 4, RoundingMode.HALF_UP)
                       .multiply(BigDecimal.valueOf(100));
        }

        // 7. 组装返回（用 HashMap 而非 Map.of，因为 range 可能为 null）
        Map<String, Object> result = new HashMap<>();
        result.put("code", 200);
        result.put("goodsId", goodsId);
        result.put("count", count);
        result.put("avgPrice", avg);
        result.put("maxPrice", max);
        result.put("minPrice", min);
        result.put("rangePercent", range);
        result.put("startDate", startDate.toString());
        result.put("endDate", endDate.toString());
        return result;
    }

    @Override
    public List<Map<String, Object>> compareGoods(String goodsIds, int days) {
        if (days <= 0) {
            throw new IllegalArgumentException("天数必须大于 0");
        }
        if (goodsIds == null || goodsIds.trim().isEmpty()) {
            throw new IllegalArgumentException("goodsIds 不能为空");
        }

        // 1. 安全校验：goodsIds 只能是数字逗号分隔（防止 SQL 注入）
        String[] ids = goodsIds.split(",");
        List<Long> idList = new ArrayList<>();
        for (String id : ids) {
            String trimmed = id.trim();
            if (!trimmed.matches("\\d+")) {
                throw new IllegalArgumentException("goodsIds 必须是数字，逗号分隔");
            }
            idList.add(Long.parseLong(trimmed));
        }

        // 2. 构建 id -> 商品名 映射
        Map<Long, String> nameMap = new HashMap<>();
        for (Goods g : goodsService.listAll()) {
            nameMap.put(g.getId(), g.getGoodsName());
        }

        // 3. 算日期
        LocalDate endDate = LocalDate.now();
        LocalDate startDate = endDate.minusDays(days);

        // 4. 查原始数据
        List<Map<String, Object>> rows = priceDataMapper.selectForCompare(goodsIds, startDate, endDate);

        // 5. 按 goodsId 分组，组装成 [{goodsId, goodsName, list:[{date, price}]}]
        Map<Long, List<Map<String, Object>>> grouped = new HashMap<>();
        for (Map<String, Object> row : rows) {
            Long gid = ((Number) row.get("goodsId")).longValue();
            Map<String, Object> point = new HashMap<>();
            // date 统一转成字符串，避免 java.sql.Date 序列化成时间戳
            Object dateObj = row.get("priceDate");
            point.put("date", dateObj == null ? null : dateObj.toString().substring(0, 10));
            point.put("price", row.get("price"));
            grouped.computeIfAbsent(gid, k -> new ArrayList<>()).add(point);
        }

        List<Map<String, Object>> result = new ArrayList<>();
        for (Long gid : idList) {
            Map<String, Object> item = new HashMap<>();
            item.put("goodsId", gid);
            item.put("goodsName", nameMap.getOrDefault(gid, "未知商品"));
            item.put("list", grouped.getOrDefault(gid, new ArrayList<>()));
            result.add(item);
        }
        return result;
    }
}
