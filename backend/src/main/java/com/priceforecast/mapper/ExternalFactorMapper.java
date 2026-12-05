package com.priceforecast.mapper;

import com.priceforecast.entity.ExternalFactor;
import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;
import org.apache.ibatis.annotations.Select;

import java.time.LocalDate;
import java.util.List;

@Mapper
public interface ExternalFactorMapper {

    /**
     * 查询某商品某类型因子在指定日期之后的时间序列
     */
    @Select("SELECT id, factor_type, factor_key, goods_id, factor_date, value1, value2, meta, create_time " +
            "FROM external_factor " +
            "WHERE goods_id = #{goodsId} AND factor_type = #{factorType} AND factor_date >= #{startDate} " +
            "ORDER BY factor_date ASC")
    List<ExternalFactor> selectByGoodsAndType(@Param("goodsId") Long goodsId,
                                              @Param("factorType") String factorType,
                                              @Param("startDate") LocalDate startDate);

    /**
     * 查询某商品某类型因子的最新一条记录
     */
    @Select("SELECT id, factor_type, factor_key, goods_id, factor_date, value1, value2, meta, create_time " +
            "FROM external_factor " +
            "WHERE goods_id = #{goodsId} AND factor_type = #{factorType} " +
            "ORDER BY factor_date DESC LIMIT 1")
    ExternalFactor selectLatest(@Param("goodsId") Long goodsId,
                                @Param("factorType") String factorType);

    /**
     * 查询大盘指数时间序列（全局因子，goodsId 为 null）
     */
    @Select("SELECT id, factor_type, factor_key, goods_id, factor_date, value1, value2, meta, create_time " +
            "FROM external_factor " +
            "WHERE factor_type = 'index' AND factor_key = #{factorKey} AND factor_date >= #{startDate} " +
            "ORDER BY factor_date ASC")
    List<ExternalFactor> selectIndexSeries(@Param("factorKey") String factorKey,
                                           @Param("startDate") LocalDate startDate);

    /**
     * 查询大盘指数最新一条
     */
    @Select("SELECT id, factor_type, factor_key, goods_id, factor_date, value1, value2, meta, create_time " +
            "FROM external_factor " +
            "WHERE factor_type = 'index' AND factor_key = #{factorKey} " +
            "ORDER BY factor_date DESC LIMIT 1")
    ExternalFactor selectLatestIndex(@Param("factorKey") String factorKey);
}
