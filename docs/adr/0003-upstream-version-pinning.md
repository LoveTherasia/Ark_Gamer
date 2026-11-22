# ADR-0003：锁定上游版本与显式失败

- 状态：接受
- 日期：2026-11-22

## 背景

规划稿 v0.2 以 stronghold-mcp / Stronghold-Protocol 0.3.x 为基线。核对上游时发现：

- `stronghold-mcp` 仍声明适配 0.3.x（`>=0.3.0 <0.4.0`）；
- `Stronghold-Protocol` 已于 2026-11-15 发布 0.4.0（规程·序列Ⅰ），新增干员、盟约、装备区规则与字段；
- observation / action 字段可能随版本变化；
- 战斗模拟必须与服务器使用同一份源码，否则结果不可信。

## 决策

1. 所有适配器、示例与训练记录都必须带 `data_version`。
2. 未确认版本时，不把示例数据当作真实数据。
3. 模拟器未校准前显式抛错，不返回“看起来合理”的结果。
4. 阶段 0 完成真实服务器验证后，再决定锁定 0.3.x 还是迁移 0.4.0。
5. 若迁移 0.4.0，必须重新跑字段清单、动作表、敌人属性表与模拟器校准。

## 结果

优点：

- 避免把 0.3.x 的字段/规则静默用于 0.4.0；
- 训练轨迹可追溯；
- 上游变化时能定位受影响模块。

代价：

- 短期内需要维护版本分支/适配层；
- 示例数据不能直接用于真实训练；
- 阶段 0 验收被真实服务器可用性阻塞。

## 更新（2026-11-22）

- `sandbox probe` 已对真实 stronghold-mcp 验证 stdio 传输，列出 10 个工具。
- observation 映射已对照上游真实测试数据校准。
- 已在本地 Stronghold-Protocol 0.3.3 服务器上完成准备期观察 + 购买动作。
- 数据层已版本化：默认 `act3autochess@V3_1`（0.4.0 / 规程），保留
  `act2autochess@V2_2`（0.3.3）；`data versions` / `data check-update` 可检测更新。
- 规程真实服务器房间、组队流程与 0.4.0 模拟器规则仍待验证。

## 相关

- [`docs/roadmap.md`](../roadmap.md)
- [`docs/development.md`](../development.md)
- 上游：<https://github.com/yuzelingsha/stronghold-mcp>
- 上游：<https://github.com/sganggs/Stronghold-Protocol>
