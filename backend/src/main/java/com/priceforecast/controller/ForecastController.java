package com.priceforecast.controller;

import com.priceforecast.entity.Forecast;
import com.priceforecast.service.ForecastService;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.util.List;
import java.util.Map;

@RestController
@RequestMapping("/api/forecast")
public class ForecastController {

    private final ForecastService forecastService;

    public ForecastController(ForecastService forecastService) {
        this.forecastService = forecastService;
    }

    /**
     * 查询某商品的未来 7 天预测（自动使用回测最优模型）
     * GET /api/forecast?goodsId=4
     */
    @GetMapping
    public List<Forecast> getForecast(@RequestParam Long goodsId) {
        return forecastService.getFutureForecast(goodsId);
    }

    /**
     * 多模型对比：返回各模型回测指标 + 未来 7 天预测曲线 + 最优模型
     * GET /api/forecast/compare?goodsId=4
     */
    @GetMapping("/compare")
    public Map<String, Object> compareModels(@RequestParam Long goodsId) {
        return forecastService.compareModels(goodsId);
    }

    /**
     * 预测准确度核算（基于真实到期数据，不是回测推演值）
     * GET /api/forecast/accuracy?days=30
     */
    @GetMapping("/accuracy")
    public Map<String, Object> accuracy(@RequestParam(defaultValue = "30") Integer days) {
        return forecastService.getAccuracy(days);
    }
}
