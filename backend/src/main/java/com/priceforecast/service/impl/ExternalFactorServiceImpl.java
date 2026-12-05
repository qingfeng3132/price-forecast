package com.priceforecast.service.impl;

import com.priceforecast.entity.ExternalFactor;
import com.priceforecast.mapper.ExternalFactorMapper;
import com.priceforecast.service.ExternalFactorService;
import org.springframework.stereotype.Service;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.time.LocalDate;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

@Service
public class ExternalFactorServiceImpl implements ExternalFactorService {

    private static final BigDecimal HUNDRED = BigDecimal.valueOf(100);

    private final ExternalFactorMapper externalFactorMapper;

    public ExternalFactorServiceImpl(ExternalFactorMapper externalFactorMapper) {
        this.externalFactorMapper = externalFactorMapper;
    }

    @Override
    public Map<String, Object> getFactorSeries(Long goodsId, String type, int days) {
        Map<String, Object> result = new HashMap<>();
        if (days <= 0) {
            result.put("code", 400);
            result.put("message", "天数必须大于 0");
            return result;
        }
        if (type == null || type.isBlank()) {
            type = "weather";
        }

        LocalDate startDate = LocalDate.now().minusDays(days);
        List<ExternalFactor> rows;
        if ("index".equals(type)) {
            rows = externalFactorMapper.selectIndexSeries("index_sh000001", startDate);
        } else {
            rows = externalFactorMapper.selectByGoodsAndType(goodsId, type, startDate);
        }

        List<Map<String, Object>> list = new ArrayList<>();
        for (ExternalFactor f : rows) {
            Map<String, Object> item = new LinkedHashMap<>();
            item.put("date", f.getFactorDate());
            switch (type) {
                case "weather" -> {
                    item.put("temperature", f.getValue1());
                    item.put("precipitation", f.getValue2());
                }
                case "inventory" -> {
                    item.put("inventory", f.getValue1());
                    item.put("change", f.getValue2());
                }
                case "index" -> {
                    item.put("close", f.getValue1());
                    item.put("changePct", f.getValue2());
                }
                case "basis" -> {
                    // 基差：value1=现货价，value2=基差率(%)，meta=主力合约代码
                    item.put("spot", f.getValue1());
                    item.put("basisRate", f.getValue2());
                }
                default -> {
                    item.put("value1", f.getValue1());
                    item.put("value2", f.getValue2());
                }
            }
            list.add(item);
        }

        result.put("code", 200);
        result.put("goodsId", goodsId);
        result.put("type", type);
        result.put("count", list.size());
        result.put("unit", unitOf(type));
        result.put("meta", rows.isEmpty() ? null : rows.get(0).getMeta());
        result.put("list", list);
        return result;
    }

    @Override
    public Map<String, Object> getIntel(Long goodsId) {
        Map<String, Object> result = new HashMap<>();
        result.put("code", 200);
        result.put("goodsId", goodsId);
        result.put("weather", buildWeatherIntel(goodsId));
        result.put("inventory", buildInventoryIntel(goodsId));
        result.put("index", buildIndexIntel());
        return result;
    }

    // ================= 各因子的情报摘要 =================

    private Map<String, Object> buildWeatherIntel(Long goodsId) {
        Map<String, Object> info = new HashMap<>();
        LocalDate today = LocalDate.now();
        // 取近 7 天到未来预报的全部记录：既要有当前观测，也要知道预报覆盖到哪天
        List<ExternalFactor> rows = externalFactorMapper.selectByGoodsAndType(
                goodsId, "weather", today.minusDays(7));
        if (rows == null || rows.isEmpty()) {
            info.put("available", false);
            info.put("message", "暂无主产区天气数据");
            return info;
        }

        ExternalFactor current = null;   // 最近一条不晚于今天的观测
        int forecastDays = 0;            // 未来还有多少天预报
        BigDecimal sumT = BigDecimal.ZERO;
        BigDecimal sumP = BigDecimal.ZERO;
        int n = 0;
        for (ExternalFactor f : rows) {
            if (f.getFactorDate() != null && f.getFactorDate().isAfter(today)) {
                forecastDays++;
                continue;   // 未来预报不计入「近 7 日统计」
            }
            current = f;
            if (f.getValue1() != null) {
                sumT = sumT.add(f.getValue1());
                n++;
            }
            if (f.getValue2() != null) {
                sumP = sumP.add(f.getValue2());
            }
        }
        if (current == null) {
            info.put("available", false);
            info.put("message", "主产区天气数据尚未更新到今日");
            return info;
        }

        BigDecimal avgT = n > 0 ? sumT.divide(BigDecimal.valueOf(n), 2, RoundingMode.HALF_UP) : null;
        BigDecimal precip7d = sumP.setScale(2, RoundingMode.HALF_UP);

        info.put("available", true);
        info.put("region", current.getMeta());
        info.put("date", current.getFactorDate());
        info.put("temperature", current.getValue1());
        info.put("precipitation", current.getValue2());
        info.put("avgTemp7d", avgT);
        info.put("precip7d", precip7d);
        info.put("forecastDays", forecastDays);
        info.put("summary", buildWeatherSummary(avgT, precip7d));
        if (forecastDays > 0) {
            info.put("forecastNote", "已有未来 " + forecastDays + " 天天气预报，实时预测会直接使用");
        }
        return info;
    }

    private Map<String, Object> buildInventoryIntel(Long goodsId) {
        Map<String, Object> info = new HashMap<>();
        ExternalFactor latest = externalFactorMapper.selectLatest(goodsId, "inventory");
        if (latest == null || latest.getValue1() == null) {
            info.put("available", false);
            info.put("message", "该品种暂无交易所库存数据");
            return info;
        }

        boolean zeroNow = latest.getValue1().compareTo(BigDecimal.ZERO) == 0;

        // 仓单为 0 属于真实业务情况（全部注销），但不能直接拿来算涨跌幅，
        // 否则会出现「-100%」这种误导性数字。这里只统计近 30 天的「非零」记录来判断趋势。
        LocalDate start = LocalDate.now().minusDays(30);
        List<ExternalFactor> month = externalFactorMapper.selectByGoodsAndType(goodsId, "inventory", start);

        BigDecimal first = null;
        BigDecimal last = null;
        int nonZeroCount = 0;
        for (ExternalFactor f : month) {
            BigDecimal v = f.getValue1();
            if (v == null || v.compareTo(BigDecimal.ZERO) == 0) {
                continue;
            }
            if (first == null) {
                first = v;
            }
            last = v;
            nonZeroCount++;
        }

        if (nonZeroCount < 2) {
            info.put("available", false);
            info.put("message", "该品种近期无有效仓单数据（仓单为 0，可能已注销）");
            return info;
        }

        BigDecimal changePct = null;
        if (first.compareTo(BigDecimal.ZERO) != 0) {
            changePct = last.subtract(first)
                    .divide(first, 6, RoundingMode.HALF_UP)
                    .multiply(HUNDRED)
                    .setScale(2, RoundingMode.HALF_UP);
        }

        info.put("available", true);
        info.put("date", latest.getFactorDate());
        info.put("inventory", latest.getValue1());
        info.put("change", latest.getValue2());
        info.put("changePct30d", changePct);
        info.put("zeroNow", zeroNow);
        if (zeroNow) {
            info.put("summary", "当前仓单为 0（可能已全部注销），近 30 天有效仓单从 "
                    + first.stripTrailingZeros().toPlainString() + " 变为 "
                    + last.stripTrailingZeros().toPlainString());
        } else {
            info.put("summary", buildInventorySummary(changePct));
        }
        return info;
    }

    private Map<String, Object> buildIndexIntel() {
        Map<String, Object> info = new HashMap<>();
        ExternalFactor latest = externalFactorMapper.selectLatestIndex("index_sh000001");
        if (latest == null) {
            info.put("available", false);
            info.put("message", "暂无大盘指数数据");
            return info;
        }
        LocalDate start = LocalDate.now().minusDays(7);
        List<ExternalFactor> week = externalFactorMapper.selectIndexSeries("index_sh000001", start);
        BigDecimal sum = BigDecimal.ZERO;
        int n = 0;
        for (ExternalFactor f : week) {
            if (f.getValue2() != null) {
                sum = sum.add(f.getValue2());
                n++;
            }
        }
        BigDecimal sum7d = n > 0 ? sum.setScale(2, RoundingMode.HALF_UP) : null;

        info.put("available", true);
        info.put("name", latest.getMeta());
        info.put("date", latest.getFactorDate());
        info.put("close", latest.getValue1());
        info.put("changePct", latest.getValue2());
        info.put("changePct7d", sum7d);
        info.put("summary", buildIndexSummary(sum7d));
        return info;
    }

    // ================= 文字小结（给前端直接展示） =================

    private String buildWeatherSummary(BigDecimal avgT, BigDecimal precip7d) {
        if (avgT == null) {
            return "主产区天气数据不足";
        }
        StringBuilder sb = new StringBuilder();
        sb.append("近 7 日均温 ").append(avgT).append("℃");
        if (precip7d != null) {
            sb.append("，累计降水 ").append(precip7d).append("mm");
            if (precip7d.compareTo(BigDecimal.valueOf(50)) > 0) {
                sb.append("，降水偏多，需关注涝害对运输与品质的影响");
            } else if (precip7d.compareTo(BigDecimal.ONE) < 0) {
                sb.append("，持续少雨，需关注旱情对产量的影响");
            }
        }
        return sb.toString();
    }

    private String buildInventorySummary(BigDecimal changePct30d) {
        if (changePct30d == null) {
            return "库存数据积累不足，暂无法判断趋势";
        }
        int cmp = changePct30d.compareTo(BigDecimal.ZERO);
        if (cmp > 0) {
            return "近 30 天库存累计上升 " + changePct30d + "%，供给端偏宽松，对价格形成压力";
        }
        if (cmp < 0) {
            return "近 30 天库存累计下降 " + changePct30d.abs() + "%，供给端偏紧，对价格形成支撑";
        }
        return "近 30 天库存基本持平，供需相对平衡";
    }

    private String buildIndexSummary(BigDecimal changePct7d) {
        if (changePct7d == null) {
            return "大盘数据不足";
        }
        int cmp = changePct7d.compareTo(BigDecimal.ZERO);
        if (cmp > 0) {
            return "近 7 日大盘累计上涨 " + changePct7d + "%，市场风险偏好回升";
        }
        if (cmp < 0) {
            return "近 7 日大盘累计下跌 " + changePct7d.abs() + "%，市场情绪偏谨慎";
        }
        return "近 7 日大盘基本走平";
    }

    private String unitOf(String type) {
        return switch (type) {
            case "weather" -> "℃ / mm";
            case "inventory" -> "手";
            case "index" -> "点 / %";
            case "basis" -> "元/吨 / %";
            default -> "";
        };
    }
}
