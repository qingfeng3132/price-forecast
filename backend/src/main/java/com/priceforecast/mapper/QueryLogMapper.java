package com.priceforecast.mapper;

import com.priceforecast.entity.QueryLog;
import org.apache.ibatis.annotations.Insert;
import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Select;

import java.util.List;

@Mapper
public interface QueryLogMapper {

    /** 插入一条查询记录（id 自增、create_time 默认由数据库生成） */
    @Insert("INSERT INTO query_log (user_id, session_id, query_content, intent_type, response_time_ms) " +
            "VALUES (#{userId}, #{sessionId}, #{queryContent}, #{intentType}, #{responseTimeMs})")
    int insert(QueryLog log);

    /** 查询最近 N 条查询记录（按时间倒序），供前端展示 */
    @Select("SELECT * FROM query_log ORDER BY create_time DESC LIMIT #{limit}")
    List<QueryLog> selectRecent(int limit);
}
