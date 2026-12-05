package com.priceforecast.config;

import org.springframework.context.annotation.Configuration;
import org.springframework.web.servlet.config.annotation.CorsRegistry;
import org.springframework.web.servlet.config.annotation.WebMvcConfigurer;

/**
 * 全局跨域配置
 * 前端（Vue 开发服务器 5173 / Agent 服务 8002 / 实时预测 8001）需要访问后端 8080，
 * 浏览器同源策略会拦截跨域请求，这里放开 CORS 允许前端调用。
 */
@Configuration
public class CorsConfig implements WebMvcConfigurer {

    @Override
    public void addCorsMappings(CorsRegistry registry) {
        registry.addMapping("/api/**")          // 只放开 /api 路径
                .allowedOriginPatterns("*")      // 允许所有来源（开发环境）
                .allowedMethods("GET", "POST", "PUT", "DELETE", "OPTIONS")
                .allowedHeaders("*")
                .allowCredentials(false)
                .maxAge(3600);
    }
}
