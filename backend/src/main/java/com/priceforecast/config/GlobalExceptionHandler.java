package com.priceforecast.config;

import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestControllerAdvice;

import java.util.HashMap;
import java.util.Map;

/**
 * 全局异常处理器
 * 把业务异常（IllegalArgumentException）统一转成友好的 400 响应，
 * 而不是默认的 500 Internal Server Error。
 * 符合任务书"边界、非法输入、异常场景捕获与友好提示"要求。
 */
@RestControllerAdvice
public class GlobalExceptionHandler {

    @ExceptionHandler(IllegalArgumentException.class)
    @ResponseStatus(HttpStatus.BAD_REQUEST)
    public Map<String, Object> handleIllegalArgument(IllegalArgumentException e) {
        Map<String, Object> body = new HashMap<>();
        body.put("code", 400);
        body.put("message", e.getMessage());
        return body;
    }

    @ExceptionHandler(Exception.class)
    @ResponseStatus(HttpStatus.INTERNAL_SERVER_ERROR)
    public Map<String, Object> handleOther(Exception e) {
        Map<String, Object> body = new HashMap<>();
        body.put("code", 500);
        body.put("message", "系统异常：" + e.getMessage());
        return body;
    }
}
