
DROP TABLE IF EXISTS goods_category;
CREATE TABLE goods_category(
  id               BIGINT           NOT NULL   AUTO_INCREMENT               COMMENT '分类主键',
  category_name    VARCHAR(50)      NOT NULL                                COMMENT '分类名称',
  category_code    VARCHAR(32)      NOT NULL                                COMMENT '分类编码（唯一）',
  create_time      DATETIME         NOT NULL   DEFAULT CURRENT_TIMESTAMP    COMMENT '创建时间',
  description      VARCHAR(200)     DEFAULT NULL                            COMMENT '分类描述',
  PRIMARY KEY(id),
  UNIQUE KEY uk_category_code(category_code)
  )ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='商品分类表';


DROP TABLE IF EXISTS goods;
CREATE TABLE goods(
  id                BIGINT          NOT NULL   AUTO_INCREMENT               COMMENT '主键',
  goods_code        VARCHAR(32)     NOT NULL                                COMMENT '商品编号（唯一）',
  goods_name        VARCHAR(50)     NOT NULL                                COMMENT '商品名称，如：小麦、猪肉、包菜',
  category_id       BIGINT          NOT NULL                                COMMENT '所属分类，关联goods_category.id',
  source_platform   VARCHAR(50)     DEFAULT NULL                            COMMENT '数据来源平台',
  update_frequency  VARCHAR(20)     DEFAULT NULL                            COMMENT '数据更新频率，如：每日、每小时',
  create_time       DATETIME        NOT NULL    DEFAULT CURRENT_TIMESTAMP   COMMENT '创建时间',
  PRIMARY KEY(id),
  UNIQUE KEY uk_goods_code(goods_code)
  )ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='商品信息表';


DROP TABLE IF EXISTS price_data;
CREATE TABLE price_data(
  id               BIGINT           NOT NULL   AUTO_INCREMENT               COMMENT '主键',
  goods_id         BIGINT           NOT NULL                                COMMENT '关联goods.id',
  price            DECIMAL(14,4)    NOT NULL                                COMMENT '价格',
  price_unit       VARCHAR(20)      NOT NULL                                COMMENT '价格单位：元/公斤、元/吨',
  region           VARCHAR(50)      DEFAULT NULL                            COMMENT '地区：期货数据统一为"全国"',
  price_date       DATE             NOT NULL                                COMMENT '价格对应日期',
  change_rate      DECIMAL(8,4)     DEFAULT NULL                            COMMENT '涨跌幅（%）',
  volume           BIGINT           DEFAULT NULL                            COMMENT '成交量（手）',
  open_interest    BIGINT           DEFAULT NULL                            COMMENT '持仓量（手）',
  source_url       VARCHAR(255)     DEFAULT NULL                            COMMENT '数据来源 URL',
  crawl_time       DATETIME         NOT NULL     DEFAULT CURRENT_TIMESTAMP  COMMENT '抓取时间',
  PRIMARY KEY(id),
  UNIQUE KEY uk_goods_date_region(goods_id,price_date,region)
  )ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='价格数据表';


DROP TABLE IF EXISTS forecast;
CREATE TABLE forecast(
  id               BIGINT           NOT NULL   AUTO_INCREMENT               COMMENT '主键',
  goods_id         BIGINT           NOT NULL                                COMMENT '关联goods.id',
  forecast_date    DATE             NOT NULL                                COMMENT '预测的日期',
  forecast_price   DECIMAL(14,4)    NOT NULL                                COMMENT '预测的价格',
  model_name       VARCHAR(50)      NOT NULL                                COMMENT '预测模型的名称',
  confidence        DECIMAL(5,4)    DEFAULT NULL                            COMMENT '置信度',
  basis_summary    TEXT             DEFAULT NULL                            COMMENT '预测依据摘要',
  create_time      DATETIME         NOT NULL      DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  PRIMARY KEY(id),
  UNIQUE KEY uk_goods_model_date(goods_id,model_name,forecast_date)
)ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='预测结果表';


DROP TABLE IF EXISTS query_log;
CREATE TABLE query_log(
  id               BIGINT           NOT NULL   AUTO_INCREMENT               COMMENT '主键',
  user_id          VARCHAR(64)      DEFAULT NULL                            COMMENT '用户标记',
  session_id       VARCHAR(64)      DEFAULT NULL                            COMMENT '会话标记（多轮对话）',
  query_content    TEXT             NOT NULL                                COMMENT '查询内容',
  intent_type      VARCHAR(30)      DEFAULT NULL                            COMMENT '查询意图分类：趋势/原因/对比/预测',
  response_time_ms INT              DEFAULT NULL                            COMMENT '响应时间',
  create_time      DATETIME         NOT NULL   DEFAULT CURRENT_TIMESTAMP    COMMENT '创建时间',
  PRIMARY KEY(id)
)ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='用户查询记录表';


DROP TABLE IF EXISTS price_alert;
CREATE TABLE price_alert(
  id               BIGINT           NOT NULL   AUTO_INCREMENT               COMMENT '主键',
  goods_id         BIGINT           NOT NULL                                COMMENT '关联goods.id',
  alert_type       VARCHAR(10)      NOT NULL                                COMMENT '告警类型：上涨/下跌',
  change_rate      DECIMAL(8,4)     NOT NULL                                COMMENT '触发时的变化率（%）',
  threshold        DECIMAL(8,4)     NOT NULL                                COMMENT '触发时的阈值（%），快照',
  alert_level      VARCHAR(16)      DEFAULT '5日'                           COMMENT '触发周期：单日/5日',
  alert_status     VARCHAR(10)      NOT NULL     DEFAULT '未处理'            COMMENT '告警状态：未处理/已处理/已忽略',
  notify_channel   VARCHAR(20)      DEFAULT NULL                            COMMENT '通知渠道：站内消息/邮件/企业微信',
  notify_status    VARCHAR(10)      DEFAULT NULL                            COMMENT '通知状态',
  create_time      DATETIME         NOT NULL  DEFAULT CURRENT_TIMESTAMP     COMMENT '告警时间',
  handle_time      DATETIME         DEFAULT NULL                            COMMENT '处理时间',
  alert_date       DATE             NOT NULL                                COMMENT '告警日期（防抖设计）',
  PRIMARY KEY(id),
  UNIQUE KEY uk_goods_type_date(goods_id,alert_type,alert_date)
)ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='价格告警记录表';


DROP TABLE IF EXISTS alert_threshold;
CREATE TABLE alert_threshold(
  id               BIGINT           NOT NULL   AUTO_INCREMENT               COMMENT '主键',
  goods_id         BIGINT           NOT NULL                                COMMENT '关联goods.id',
  up_threshold     DECIMAL(8,4)     NOT NULL   DEFAULT 10.0000              COMMENT '上涨预警阈值（%）',
  down_threshold   DECIMAL(8,4)     NOT NULL   DEFAULT 10.0000              COMMENT '下跌预警阈值（%）',
  create_time      DATETIME         NOT NULL   DEFAULT CURRENT_TIMESTAMP    COMMENT '创建时间',
  update_time      DATETIME         NULL                                    COMMENT '更新时间',
  PRIMARY KEY(id),
  UNIQUE KEY uk_goods(goods_id)
)ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='预警阈值配置表';

-- ============================================================
-- 模型评估结果表（多模型对比用，第 5 周优化新增）
-- 每个商品 × 每个模型一条，记录留出法回测指标与是否最优
-- ============================================================
CREATE TABLE IF NOT EXISTS model_eval(
  id               BIGINT           NOT NULL   AUTO_INCREMENT               COMMENT '主键',
  goods_id         BIGINT           NOT NULL                                COMMENT '关联goods.id',
  model_name       VARCHAR(50)      NOT NULL                                COMMENT '模型名称',
  mae              DECIMAL(14,4)    DEFAULT NULL                            COMMENT '平均绝对误差',
  mape             DECIMAL(10,4)    DEFAULT NULL                            COMMENT '平均绝对百分比误差(%)',
  rmse             DECIMAL(14,4)    DEFAULT NULL                            COMMENT '均方根误差',
  is_best          TINYINT(1)       NOT NULL   DEFAULT 0                     COMMENT '是否最优模型(1是0否)',
  train_size       INT              DEFAULT NULL                            COMMENT '训练样本数',
  test_size        INT              DEFAULT NULL                            COMMENT '测试样本数',
  eval_time        DATETIME         NOT NULL   DEFAULT CURRENT_TIMESTAMP    COMMENT '评估时间',
  PRIMARY KEY(id),
  UNIQUE KEY uk_goods_model(goods_id,model_name)
)ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='模型评估结果表';

-- ============================================================
-- 外部影响因子表
-- 价格不只看自身历史，还受主产区天气、交易所库存、大盘情绪影响。
-- 这些因子作为 XGBoost 的外生特征参与预测，也供前端叠加展示。
-- factor_type: weather(天气) / inventory(库存) / index(大盘指数) / basis(基差)
-- ============================================================
CREATE TABLE external_factor(
  id           BIGINT        NOT NULL   AUTO_INCREMENT                   COMMENT '主键',
  factor_type  VARCHAR(20)   NOT NULL                                    COMMENT '因子类型：weather/inventory/index/basis',
  factor_key   VARCHAR(64)   NOT NULL                                    COMMENT '因子标识，如 weather_34 / inv_34 / index_sh000001',
  goods_id     BIGINT        NULL                                        COMMENT '关联商品id，指数类为NULL',
  factor_date  DATE          NOT NULL                                    COMMENT '因子日期',
  value1       DECIMAL(18,6) NULL                                        COMMENT '主值：均温/库存量/收盘价',
  value2       DECIMAL(18,6) NULL                                        COMMENT '副值：降水量/库存增减/涨跌幅',
  meta         VARCHAR(255)  NULL                                        COMMENT '说明：产区名等',
  create_time  DATETIME      NOT NULL   DEFAULT CURRENT_TIMESTAMP        COMMENT '创建时间',
  PRIMARY KEY(id),
  UNIQUE KEY uk_factor(factor_type,factor_key,factor_date),
  KEY idx_goods_date(goods_id,factor_date),
  KEY idx_type_date(factor_type,factor_date)
)ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='外部影响因子表';


-- ============================================================
-- 预测历史台账表 forecast_history
-- forecast 表每次预测前会被清空重建，只保留"当前"预测；本表用于留存
-- 每一次预测的原始记录，事后与真实行情对上，回答"系统上线以来准不准"。
-- 只记两条线：各品种当期最优模型 + 朴素基线 Naive_last，保证同口径对比。
-- ============================================================
CREATE TABLE forecast_history(
  id             BIGINT        NOT NULL   AUTO_INCREMENT                 COMMENT '主键',
  goods_id       BIGINT        NOT NULL                                  COMMENT '关联商品id',
  model_name     VARCHAR(50)   NOT NULL                                  COMMENT '预测模型名',
  issue_date     DATE          NOT NULL                                  COMMENT '预测做出日',
  target_date    DATE          NOT NULL                                  COMMENT '预测目标日',
  horizon        INT           NOT NULL                                  COMMENT '提前天数(1-7)',
  forecast_price DECIMAL(14,4) NOT NULL                                  COMMENT '预测价',
  base_price     DECIMAL(14,4) NULL                                      COMMENT '预测时的最新价（算方向命中率用）',
  actual_price   DECIMAL(14,4) NULL                                      COMMENT '真实价（到期后回填）',
  ape            DECIMAL(8,4)  NULL                                      COMMENT '绝对百分比误差（%）',
  create_time    DATETIME      NOT NULL   DEFAULT CURRENT_TIMESTAMP      COMMENT '写入时间',
  PRIMARY KEY(id),
  UNIQUE KEY uk_goods_model_issue_target(goods_id,model_name,issue_date,target_date),
  KEY idx_issue(issue_date),
  KEY idx_target(target_date)
)ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='预测历史台账：留存每次预测，用于事后准确度核算';