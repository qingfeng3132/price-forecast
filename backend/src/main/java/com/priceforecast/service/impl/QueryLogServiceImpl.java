package com.priceforecast.service.impl;

import com.priceforecast.entity.QueryLog;
import com.priceforecast.mapper.QueryLogMapper;
import com.priceforecast.service.QueryLogService;
import org.springframework.stereotype.Service;

import java.util.List;

@Service
public class QueryLogServiceImpl implements QueryLogService {

    private final QueryLogMapper queryLogMapper;

    public QueryLogServiceImpl(QueryLogMapper queryLogMapper) {
        this.queryLogMapper = queryLogMapper;
    }

    @Override
    public void record(QueryLog log) {
        queryLogMapper.insert(log);
    }

    @Override
    public List<QueryLog> listRecent(int limit) {
        return queryLogMapper.selectRecent(limit);
    }
}
