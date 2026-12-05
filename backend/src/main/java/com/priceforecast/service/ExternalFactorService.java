package com.priceforecast.service;

import java.util.Map;

public interface ExternalFactorService {

    /**
     * 查询某商品某类外部因子的时间序列
     *
     * @param goodsId 商品 id
     * @param type    因子类型：weather / inventory / index
     * @param days    最近多少天
     * @return 含 list 的 Map，字段已按类型语义化（temperature / inventory / close 等）
     */
    Map<String, Object> getFactorSeries(Long goodsId, String type, int days);

    /**
     * 某商品的「市场情报」摘要：天气 / 库存 / 大盘 的最新值与近期趋势
     */
    Map<String, Object> getIntel(Long goodsId);
}
