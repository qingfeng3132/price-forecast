# 后端镜像：多阶段构建（Maven 编译 → JRE 运行）
# 构建：docker build -t price-forecast-backend ./backend
# 运行：docker run -p 8080:8080 -e SPRING_DATASOURCE_URL=... price-forecast-backend

# ---------- 构建阶段 ----------
FROM maven:3.9-eclipse-temurin-21 AS build
WORKDIR /build

# 先只拷 pom，利用镜像层缓存：依赖不变时不必重下
COPY pom.xml .
# go-offline 偶尔会因可选依赖解析失败而中断，失败不影响后续构建（只是失去缓存加速）
RUN mvn -B -q dependency:go-offline || true

COPY src ./src
# 镜像构建跳过测试（测试在 CI 里跑，避免构建慢且依赖 DB）
RUN mvn -B -q clean package -DskipTests

# ---------- 运行阶段 ----------
FROM eclipse-temurin:21-jre
WORKDIR /app

ENV TZ=Asia/Shanghai \
    JAVA_OPTS="-Xms256m -Xmx512m -XX:+UseG1GC"

COPY --from=build /build/target/*.jar app.jar

EXPOSE 8080
# 健康检查依赖 actuator，Day 2 接入后可改为 /actuator/health
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 \
    CMD bash -c 'echo > /dev/tcp/127.0.0.1/8080' || exit 1

ENTRYPOINT ["sh", "-c", "java $JAVA_OPTS -jar /app/app.jar"]
