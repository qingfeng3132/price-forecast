package com.priceforecast.mapper;

import com.priceforecast.entity.PriceData;
import org.apache.ibatis.annotations.Insert;
import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;
import org.apache.ibatis.annotations.Select;

import java.time.LocalDate;
import java.util.List;
import java.util.Map;

@Mapper
public interface PriceDataMapper {
    @Select("SELECT * FROM price_data " +
            "WHERE goods_id = #{goodsId} " +
            "AND price_date >= #{startDate} " +
            "AND price_date <= #{endDate} " +
            "ORDER BY price_date ASC")
    List<PriceData> selectByGoodsAndDateRange(
            @Param("goodsId") Long goodsId,
            @Param("startDate") LocalDate startDate,
            @Param("endDate") LocalDate endDate);

    /**
     * 插入一条价格数据，重复(goods_id + price_date)则更新价格，实现幂等
     * 任务书要求"去重"，这里用 MySQL 的 ON DUPLICATE KEY UPDATE 兜底
     */
    @Insert("INSERT INTO price_data (goods_id, price, price_unit, region, price_date, source_url) " +
            "VALUES (#{goodsId}, #{price}, #{priceUnit}, #{region}, #{priceDate}, #{sourceUrl}) " +
            "ON DUPLICATE KEY UPDATE price = VALUES(price), price_unit = VALUES(price_unit), region = VALUES(region)")
    int insert(PriceData priceData);

    /**
     * 统计某商品某时间段的均价/最高/最低/条数（聚合查询）
     * 用 Map 接结果，因为 AVG/MAX/MIN 返回 BigDecimal、COUNT 返回 Long，类型不一致
     */
    @Select("SELECT AVG(price) AS avg_price, MAX(price) AS max_price, " +
            "MIN(price) AS min_price, COUNT(*) AS cnt " +
            "FROM price_data WHERE goods_id = #{goodsId} " +
            "AND price_date >= #{startDate} AND price_date <= #{endDate}")
    Map<String, Object> selectStats(
            @Param("goodsId") Long goodsId,
            @Param("startDate") LocalDate startDate,
            @Param("endDate") LocalDate endDate);

    /**
     * 查多个商品的原始价格序列（用于多商品对比）
     * goodsIds 用 ${} 拼接（IN 子句），Service 层会先做数字白名单校验防注入
     */
    @Select("SELECT goods_id AS goodsId, price, price_date AS priceDate " +
            "FROM price_data WHERE goods_id IN (${goodsIds}) " +
            "AND price_date >= #{startDate} AND price_date <= #{endDate} " +
            "ORDER BY goods_id, price_date ASC")
    List<Map<String, Object>> selectForCompare(
            @Param("goodsIds") String goodsIds,
            @Param("startDate") LocalDate startDate,
            @Param("endDate") LocalDate endDate);
}
