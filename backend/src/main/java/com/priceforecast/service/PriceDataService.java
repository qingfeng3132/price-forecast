package com.priceforecast.service;

import com.priceforecast.entity.PriceData;

import java.time.LocalDate;
import java.util.List;
import java.util.Map;


public interface PriceDataService {

    List<PriceData> queryByGoodsAndDateRange(Long goodsId, LocalDate startDate, LocalDate endDate);

    int batchInsert(List<PriceData> list);

    /**
     * 统计某商品最近 N 天的均价/最高/最低/波动幅度
     */
    Map<String, Object> getStats(Long goodsId, int days);

    /**
     * 多商品价格对比：返回 [{goodsId, goodsName, list:[{date, price}]}]
     */
    List<Map<String, Object>> compareGoods(String goodsIds, int days);

}
