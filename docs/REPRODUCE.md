# 零 Event API 复现

> 规则版完整回测不需要购买事件 API。核心是复现 **2025-06-01 → 2026-08-01** 的冻结数据研究。

## 1. 安装

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
# 可选：pip install -e .
```

## 2. 准备冻结样本（约 91MB）

### 自动准备（公开仓库，可匿名下载）

```bash
PYTHONPATH=src python scripts/prepare_data.py
```

程序会：

1. 从 GitHub Release 下载 `luojilongxia-events-ashare-20250601-20260801.tar.gz`
2. 校验 SHA256：`a4eab73a8a4e5b7c23f4215b35181f8c90563b734a8434d491550cbad388d1a3`
3. 解压到 `data/downloads/events_snapshot/`

也可以从浏览器打开 Release，手动下载到 `data/downloads/`：

- Release：https://github.com/StarSailAI/luojilongxia-eventcausal-research/releases/tag/v1.0.0
- 压缩包：https://github.com/StarSailAI/luojilongxia-eventcausal-research/releases/download/v1.0.0/luojilongxia-events-ashare-20250601-20260801.tar.gz

样本许可见根目录 [DATA_LICENSE.md](../DATA_LICENSE.md)：仅研究/教学，禁止商用与二次分发。

## 3. 冒烟（小样本，秒级）

```bash
PYTHONPATH=src python scripts/run_baseline.py --fixture --out artifacts/baseline_fixture
```

## 4. 完整规则版（推荐对照）

```bash
PYTHONPATH=src python scripts/run_baseline.py --out artifacts/baseline_recheck
```

对照锁定结果：

- `artifacts/baseline/metrics.json`
- 预期约：总收益 +65.64%，Sharpe 1.56，约 1584 笔交易
- 研究窗口：2025-06-01 → 2026-08-01

默认实验请写到新目录，不要覆盖 `artifacts/baseline/`（除非加 `--force`）。

## 5. DeepSeek 结构否决版（精筛）

### 只看结果（无需任何 Key）

直接打开：

- `artifacts/baseline_llm_deepseek/report.md`
- `artifacts/baseline_llm_deepseek/metrics.json`

### 重新计算（必须自备 DeepSeek）

```bash
export DEEPSEEK_API_KEY='sk-...'   # https://platform.deepseek.com
PYTHONPATH=src python scripts/run_llm_deepseek.py --out artifacts/baseline_llm_recheck
```

本仓库**不提供**无 Key 的离线重放。默认不要覆盖 `artifacts/baseline_llm_deepseek/`。

## 6. 重建净值对比图

```bash
PYTHONPATH=src python scripts/plot_equity_comparison.py
```

输出：`docs/assets/equity-comparison.png`

## 7. 测试

```bash
pytest -q
```


---

📡 Signals: [free trading signals — daily picks](https://194-242-56-10.sslip.io/m/gh)
