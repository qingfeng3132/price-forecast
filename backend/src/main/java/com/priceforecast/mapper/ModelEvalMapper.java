package com.priceforecast.mapper;

import com.priceforecast.entity.ModelEval;
import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;
import org.apache.ibatis.annotations.Select;

import java.util.List;

@Mapper
public interface ModelEvalMapper {

    /**
     * 查询某商品所有模型的评估结果
     * 排序：MAPE 小的在前（NULL 排最后），便于前端直接展示排名
     */
    @Select("SELECT * FROM model_eval WHERE goods_id = #{goodsId} " +
            "ORDER BY mape IS NULL, mape ASC")
    List<ModelEval> selectByGoods(@Param("goodsId") Long goodsId);

    /**
     * 查询某商品当前最优模型名（is_best=1）
     * 无评估数据时返回 null
     */
    @Select("SELECT model_name FROM model_eval WHERE goods_id = #{goodsId} AND is_best = 1 LIMIT 1")
    String selectBestModelName(@Param("goodsId") Long goodsId);
}
