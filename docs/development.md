# 开发指南

## 1. 环境

- Python 3.11+（CI 覆盖 3.11 与 3.13）
- Windows 10/11（PC 端功能）；核心包与测试可在 macOS/Linux 运行
- Node.js ≥ 22（仅 stronghold-mcp 需要）

Windows PowerShell：

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
```

macOS/Linux：

```bash
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
```

可选依赖：

```powershell
python -m pip install -e ".[sandbox]"   # MCP stdio
python -m pip install -e ".[vision]"    # mss / OpenCV / pywin32
```

## 2. 常用命令

```powershell
ark-gamer info
ark-gamer enemy list
ark-gamer enemy stats --id enemy.example.husk
ark-gamer decision demo
ark-gamer decision demo --json
ark-gamer knowledge import
ark-gamer knowledge search 先锋
ark-gamer knowledge graph operator.example.vanguard --depth 2
ark-gamer simulate --observation .external/round-verification/precombat.observation.json --data-dir .external/Stronghold-Protocol-033/data
pytest
ruff check .
ruff format --check .
```

一键检查：

```powershell
.\scripts\check.ps1
```

```bash
./scripts/check.sh
```

## 3. 目录约定

- `src/ark_gamer/schemas/`：纯数据契约，不导入业务模块。
- `src/ark_gamer/<layer>/`：业务实现；跨层只通过 schemas 交互。
- `data/examples/`：可提交的结构示例，必须标注非真实数据。
- `data/raw/`、`data/processed/`、`data/captures/`：本地数据，默认不入库。
- `.external/`：本地第三方源码（如 stronghold-mcp），默认不入库。
- `tests/`：按模块命名；外部数据用 fixture 读取示例文件。
- `docs/adr/`：影响架构的决策必须写 ADR。

## 4. 新增数据契约

1. 在 `schemas/` 定义 Pydantic 模型，默认 `extra="forbid"`。
2. 为必填字段提供合理默认值，或在同一 PR 更新所有构造点。
3. 增加示例 JSON 与测试（含非法输入）。
4. 更新 `docs/schema.md`。
5. 若破坏兼容性，提升 `SCHEMA_VERSION`。

## 5. 新增动作

1. 在 `schemas/action.py` 添加模型并加入判别联合。
2. 在 `decision/rules.py` 添加硬约束。
3. 在 `decision/candidates.py` 决定是否生成候选（可先不生成）。
4. 在 `sandbox/stronghold.py` 添加 wire 翻译。
5. 在 `presentation/terminal.py` 添加可读标签。
6. 增加 schema / 规则 / 翻译测试。

## 6. 新增沙盒字段

1. 先用 `ark-gamer sandbox observe --include-raw --json` 保存一份脱敏 observation。
2. 在 `map_stronghold_observation` 中增加映射；缺失时写 `missing_fields`。
3. 更新示例 observation 与 `test_stronghold_mapping.py`。
4. 不要用 `model_construct` 绕过校验。
5. 记录上游版本；字段可能随 0.4.0 变化。

## 7. 数据与隐私

- 不提交 `.env`、截图、对局记录、SQLite 数据库。
- 保存真实 observation 前必须脱敏：玩家名、房间号、token、cookie。
- 游戏凭据只经环境变量/`.env` 传入，不写入日志。
- `data/examples/` 中的数值均为结构示例，不得冒充真实数据。

## 8. 测试

```powershell
pytest -q
pytest --cov=ark_gamer --cov-report=term-missing
```

要求：

- 新增行为至少一个正向测试和一个失败/边界测试。
- 外部依赖（MCP、截图、OCR）通过协议/fake 注入，不在单元测试中启动真实游戏。
- 真实服务器验证记录写入 `docs/roadmap.md` 或单独的验证报告，不写成自动测试。

## 9. stronghold-mcp 开发

参考上游 README：

```powershell
git clone https://github.com/yuzelingsha/stronghold-mcp.git C:\tools\stronghold-mcp
cd C:\tools\stronghold-mcp
npm install
# 按上游文档启动 driver / 配置游戏服务器
```

然后：

```powershell
ark-gamer sandbox probe --command node --arg C:/tools/stronghold-mcp/mcp/index.js
ark-gamer sandbox observe --command node --arg C:/tools/stronghold-mcp/mcp/index.js
```

MCP 会执行它从服务器下载的战斗模拟源码；只连接你信任的服务器。详见上游 `docs/architecture.md` 与 `docs/deploy.md`。

本仓库把第三方源码放在 `.external/`（已 gitignore）。2026-11-22 的验证结果：

```text
stronghold-mcp 单测：228 pass / 2 fail / 1 skipped
  - 2 fail 为 Windows 临时目录 rename EPERM，上游测试问题
  - 1 skipped 需要游戏源码（STRONGHOLD_SRC）
ark-gamer sandbox probe：成功列出 10 个 MCP 工具
本地 Stronghold-Protocol 0.3.3：建房、开局、准备期观察、g.buy、资金 4→2
```

本地服务器启动（作战/训练需要插件）：

```powershell
cd .external/Stronghold-Protocol-033
npm install
$env:HOST = "127.0.0.1"
$env:PORT = "3000"
$env:SP_PLUGIN_SCRIPTS = "trusted"
$env:SP_NO_BROWSER = "1"
node server/index.js
```

服务器监听 `0.0.0.0` 时 `trusted` 插件会被禁用；`HOST=127.0.0.1` 才会启用。完整记录见 [`verification/2026-11-22-live-server.md`](verification/2026-11-22-live-server.md)。

### 9.1 真实数据

```powershell
ark-gamer enemy real --data-dir .external/Stronghold-Protocol-033/data `
  --id enemy_1007_slime --mode mode_single_normal --round 1
```

`data/stronghold_data.py` 读取真实 `enemies.json` / `config.json`，不依赖示例倍率表。

### 9.2 真实沙盒训练

```powershell
.\.venv\Scripts\python.exe scripts\sandbox_train.py --rounds 2 --max-actions 6
```

轨迹与策略写入 `data/processed/training/`（已 gitignore）。当前是 2 回合 smoke test，策略质量未评估；详见 [`training.md`](training.md)。

### 9.3 Python 确定性模拟器

```powershell
ark-gamer simulate `
  --observation .external/round-verification/precombat.observation.json `
  --data-dir .external/Stronghold-Protocol-033/data

.\.venv\Scripts\python.exe scripts\calibrate_simulator.py
.\.venv\Scripts\python.exe scripts\evaluate_deployment_policy.py --seeds 30
```

当前 core 已执行真实数据中的数值效果与选中技能；同回合 baseline 4/5、effects 5/5，但伤害结构仍偏离。详见 [`simulator.md`](simulator.md)。

## 10. Windows 终端编码

如果中文输出出现乱码，先切换代码页或启用 UTF-8：

```powershell
chcp 65001
$env:PYTHONUTF8 = "1"
```

Rich 会自动检测终端能力；CI 与测试不依赖具体终端编码。

## 11. 提交前检查

- [ ] `ruff check .`
- [ ] `ruff format --check .`
- [ ] `pytest`
- [ ] 示例/文档未包含真实凭据或截图
- [ ] 影响架构的改动已写 ADR
- [ ] 版本字段与兼容性已确认
