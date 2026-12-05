package com.priceforecast.service;

import com.priceforecast.entity.QueryLog;

import java.util.List;

public interface QueryLogService {

    /** 记录一条用户查询 */
    void record(QueryLog log);

    /** 查询最近 N 条查询记录 */
    List<QueryLog> listRecent(int limit);
}
