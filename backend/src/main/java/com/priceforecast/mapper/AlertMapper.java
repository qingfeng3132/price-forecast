package com.priceforecast.mapper;

import com.priceforecast.entity.AlertThreshold;
import com.priceforecast.entity.PriceAlert;
import org.apache.ibatis.annotations.Insert;
import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;
import org.apache.ibatis.annotations.Select;
import org.apache.ibatis.annotations.Update;

import java.time.LocalDate;
import java.util.List;
import java.util.Map;

@Mapper
public interface AlertMapper {

    // ===== price_alert 告警记录 =====

    /** 查询某商品的告警记录（按时间倒序） */
    @Select("SELECT * FROM price_alert WHERE goods_id = #{goodsId} ORDER BY create_time DESC")
    List<PriceAlert> selectAlertsByGoods(@Param("goodsId") Long goodsId);

    /** 查询全部告警记录（按时间倒序） */
    @Select("SELECT * FROM price_alert ORDER BY create_time DESC")
    List<PriceAlert> selectAllAlerts();

    // ===== alert_threshold 阈值配置 =====

    /** 查询某商品的阈值配置 */
    @Select("SELECT * FROM alert_threshold WHERE goods_id = #{goodsId}")
    AlertThreshold selectThresholdByGoods(@Param("goodsId") Long goodsId);

    /** 查询全部阈值配置 */
    @Select("SELECT * FROM alert_threshold")
    List<AlertThreshold> selectAllThresholds();

    /** 插入阈值配置（无则插入） */
    @Insert("INSERT INTO alert_threshold (goods_id, up_threshold, down_threshold) " +
            "VALUES (#{goodsId}, #{upThreshold}, #{downThreshold})")
    int insertThreshold(AlertThreshold threshold);

    /** 更新阈值配置 */
    @Update("UPDATE alert_threshold SET up_threshold = #{upThreshold}, down_threshold = #{downThreshold}, " +
            "update_time = CURRENT_TIMESTAMP WHERE goods_id = #{goodsId}")
    int updateThreshold(AlertThreshold threshold);

    // ===== 告警管理（第 5 周新增）=====

    /** 更新告警状态（未处理/已处理/已忽略），并记录处理时间 */
    @Update("UPDATE price_alert SET alert_status = #{status}, handle_time = CURRENT_TIMESTAMP WHERE id = #{id}")
    int updateAlertStatus(@Param("id") Long id, @Param("status") String status);

    /**
     * 分页 + 多条件筛选查询告警记录
     * 用 <script> 动态 SQL，条件为空时跳过对应过滤
     */
    @Select("<script>" +
            "SELECT * FROM price_alert WHERE 1=1 " +
            "<if test='goodsId != null'> AND goods_id = #{goodsId}</if> " +
            "<if test='alertType != null and alertType != \"\"'> AND alert_type = #{alertType}</if> " +
            "<if test='status != null and status != \"\"'> AND alert_status = #{status}</if> " +
            "<if test='startDate != null'> AND alert_date &gt;= #{startDate}</if> " +
            "<if test='endDate != null'> AND alert_date &lt;= #{endDate}</if> " +
            "ORDER BY create_time DESC " +
            "LIMIT #{offset}, #{pageSize}" +
            "</script>")
    List<PriceAlert> selectAlertsPage(
            @Param("goodsId") Long goodsId,
            @Param("alertType") String alertType,
            @Param("status") String status,
            @Param("startDate") LocalDate startDate,
            @Param("endDate") LocalDate endDate,
            @Param("offset") int offset,
            @Param("pageSize") int pageSize);

    /** 统计符合条件的告警总数（与 selectAlertsPage 同条件，用于分页 total） */
    @Select("<script>" +
            "SELECT COUNT(*) FROM price_alert WHERE 1=1 " +
            "<if test='goodsId != null'> AND goods_id = #{goodsId}</if> " +
            "<if test='alertType != null and alertType != \"\"'> AND alert_type = #{alertType}</if> " +
            "<if test='status != null and status != \"\"'> AND alert_status = #{status}</if> " +
            "<if test='startDate != null'> AND alert_date &gt;= #{startDate}</if> " +
            "<if test='endDate != null'> AND alert_date &lt;= #{endDate}</if> " +
            "</script>")
    long countAlerts(
            @Param("goodsId") Long goodsId,
            @Param("alertType") String alertType,
            @Param("status") String status,
            @Param("startDate") LocalDate startDate,
            @Param("endDate") LocalDate endDate);

    /** 按状态统计告警数量（用于看板统计卡片） */
    @Select("SELECT alert_status AS status, COUNT(*) AS cnt FROM price_alert GROUP BY alert_status")
    List<Map<String, Object>> countByStatus();

    /** 按类型统计告警数量（上涨/下跌） */
    @Select("SELECT alert_type AS type, COUNT(*) AS cnt FROM price_alert GROUP BY alert_type")
    List<Map<String, Object>> countByType();
}
