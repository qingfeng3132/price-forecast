package com.priceforecast.controller;

import com.priceforecast.service.ExternalFactorService;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.util.Map;

/**
 * 外部影响因子接口
 *
 * 价格不能只看自身曲线。这些接口把主产区天气、交易所库存、大盘指数
 * 暴露给前端，既用于在价格图上叠加对比，也用于「市场情报」页展示。
 */
@RestController
@RequestMapping("/api/factor")
public class ExternalFactorController {

    private final ExternalFactorService externalFactorService;

    public ExternalFactorController(ExternalFactorService externalFactorService) {
        this.externalFactorService = externalFactorService;
    }

    /**
     * 因子时间序列
     * GET /api/factor?goodsId=34&type=weather&days=90
     * type: weather(天气) / inventory(库存) / index(大盘指数)
     */
    @GetMapping
    public Map<String, Object> series(@RequestParam Long goodsId,
                                      @RequestParam(defaultValue = "weather") String type,
                                      @RequestParam(defaultValue = "90") int days) {
        return externalFactorService.getFactorSeries(goodsId, type, days);
    }

    /**
     * 市场情报摘要：天气 / 库存 / 大盘 的最新值与近期趋势（含文字小结）
     * GET /api/factor/intel?goodsId=34
     */
    @GetMapping("/intel")
    public Map<String, Object> intel(@RequestParam Long goodsId) {
        return externalFactorService.getIntel(goodsId);
    }
}
