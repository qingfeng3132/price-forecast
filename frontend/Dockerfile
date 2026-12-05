# 前端镜像：Node 构建静态资源 → Nginx 托管 + 反向代理
# 构建：docker build -t price-forecast-frontend ./frontend
#
# 关键：三个接口地址在【构建期】注入。容器内走 Nginx 同源代理，
# 因此后端置为空串（请求 /api/...），Agent 走 /agent，实时服务走 /rt。

# ---------- 构建阶段 ----------
FROM node:22-alpine AS build
WORKDIR /app

COPY package.json package-lock.json ./
RUN npm ci

COPY . .

ARG VITE_BACKEND_BASE=""
ARG VITE_REALTIME_BASE=/rt
ARG VITE_AGENT_BASE=/agent
ENV VITE_BACKEND_BASE=$VITE_BACKEND_BASE \
    VITE_REALTIME_BASE=$VITE_REALTIME_BASE \
    VITE_AGENT_BASE=$VITE_AGENT_BASE

RUN npm run build

# ---------- 运行阶段 ----------
FROM nginx:1.27-alpine

COPY deploy/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html

EXPOSE 80
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
    CMD wget -q --spider http://127.0.0.1/ || exit 1

CMD ["nginx", "-g", "daemon off;"]
