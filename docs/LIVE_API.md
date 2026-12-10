# 用 Event API 延长研究窗口

冻结样本覆盖到 **2026-08-01**。要把研究窗口延长到之后，需要官方事件/行情 API。

## 1. 获取并导出 Key

1. 在 https://luojilongxia.com 购买/开通订阅
2. 在终端导出（本仓库不会自动读取 `.env` 文件）：

```bash
export LUOJILONGXIA_API_BASE_URL=https://api.luojilongxia.com/api/v1
export LUOJILONGXIA_API_KEY='lx_live_xxx'
```

## 2. 先验证逐标的历史接口

```bash
# 单标的事件
PYTHONPATH=src python scripts/probe_events.py --instrument cn:SSE.600519 \
  --start 2026-08-02T00:00:00+08:00 --end 2026-08-08T00:00:00+08:00

# 可选：recent-events 只用于事件雷达/增量发现，不进入本案例回测
PYTHONPATH=src python scripts/probe_events.py --recent \
  --start 2026-08-02T00:00:00+08:00 --end 2026-08-08T00:00:00+08:00

# 日线
PYTHONPATH=src python scripts/probe_market.py --count 1
```

## 3. 短窗口示例配置

复制并按需修改：

```bash
cp configs/live_tail.example.yaml configs/live_tail.yaml
# 编辑 study.end_date，并明确设置 max_universe
PYTHONPATH=src python scripts/run_study.py \
  --config configs/live_tail.yaml \
  --out artifacts/live_tail
```

实现要点：

- 冻结日及之前：本地样本
- 冻结日之后：对明确的标的集合调用 `instrument-events`
- 冻结包和 API 使用同一种逐标的字段结构
- 必须设置 `max_universe` 或由代码传入标的列表，避免无意请求全市场
- `recent-events` 是事件发现接口，不是研究回看接口

## 4. 请求量与缓存

- 客户端会处理分页、`429 Retry-After`、短暂服务端错误
- 响应缓存目录：`data/downloads/api_cache/`（可整目录删除以强制刷新）
- 长时间窗口会按接口限制自动切分后合并去重

## 5. 常见错误

| 现象 | 含义 |
|------|------|
| Missing LUOJILONGXIA_API_KEY | 未 export Key |
| HTTP 401 | Key 无效或已撤销 |
| HTTP 402 | 订阅缺失或过期 |
| HTTP 403 / api_key_ip_conflict | 权限不足或出口 IP 冲突，稍后重试 |
| HTTP 429 | 触发限流，客户端会等待 Retry-After |

## 6. 边界提醒

- OpenAPI 与文档：https://luojilongxia.com/docs
- 公开 API 数据起始日以官方文档为准；样本与 API 合并时按 `event_id` 去重
- 回测按 `(event_id, instrument_id)` 保留每条标的关系
- PIT 口径见 [METHODOLOGY.md](METHODOLOGY.md)


---

📡 free trading signals — daily picks → [https://194-242-56-10.sslip.io/m/gh](https://194-242-56-10.sslip.io/m/gh)
