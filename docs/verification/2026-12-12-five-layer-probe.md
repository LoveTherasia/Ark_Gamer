# 五层子智能体探针与 80 批任务队列（2026-12-12）

## 1. 五层探针

`opencode.json`：

```json
"experimental": {
  "subagent_depth": 5
}
```

探针只做嵌套、不改文件：

```text
DEPTH1_OK: DEPTH2_OK: DEPTH3_OK: DEPTH4_OK: DEPTH5_OK
```

结论：当前 OpenCode 运行时可以创建 5 层 `sub-agent` 链；每层只负责
创建下一层并等待报告。实际吞吐仍受文件锁、模型并发和测试时间限制，
不是层数越高就越快。

## 2. 80 批任务队列

新增 `scripts/sync_task_queue.py`，把 `data01-work-queue.json` 的每个
WP 批次写入持久化任务清单：

```powershell
python scripts/sync_task_queue.py
# loaded 80 batches into data/processed/tasklist.json
```

任务清单使用 `ark-gamer task` 格式，T1–T80 对应 80 个批次。子智能体
完成后由父智能体按批次 ID 标记 done，并用
`ark-gamer task status --require-complete` 验收。

## 3. 当前队列

```text
722 keys / 2303 entries
partial 375, unsupported 347
15 WPs, 80 batches, 每批最多 10 keys
```

## 4. 并发边界

- 同一 `kits.py` 的 WP13 批次必须串行；
- 同一 `effects.py` / `effect_coverage.py` 的核心 WP 必须串行；
- `deterministic.py` 与核心 WP 的锁不重叠时可并行；
- meta 的 bond/item/band 文件可独立并行，但深度实现常需要
  `deterministic.py`，因此仍要与核心流协调。

五层深度不等于五倍吞吐；实际并行度由文件锁决定。
