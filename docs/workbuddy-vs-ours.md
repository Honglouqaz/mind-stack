# WorkBuddy 记忆系统 vs 本栈（逐项对照）

来源：腾讯云开发者社区/虎嗅 的 WorkBuddy 架构拆解 + 官方文档（2026-12 检索）。

## 它的设计

```
层1  Cloud Memory（服务端，只读）
     每天定时从对话总结用户画像 → 会话启动自动注入 <memory> 块
层2  User-level Local Memory
     ~/.workbuddy/MEMORY.md，跨项目，字符预算约 4000，模型可编辑
层3  Workspace Memory
     .workbuddy/memory/YYYY-MM-DD.md  （append-only 每日日志）
     .workbuddy/memory/MEMORY.md      （项目长期结论：技术选型/约定/规则）
     → 超过 30 天的日志被蒸馏进 MEMORY.md 后删除旧文件
另：跨项目模糊回忆交给服务端会话检索（零访问当前会话、服务端排序）
CodeCLI 侧：Typed Memory（YAML frontmatter，4 种类型）
```

**它的精髓是读写权分配**：自动习得的画像**只读**（防篡改/防版本冲突）；显式规则**可写**（保证被精确保留）；
工作区日志**只追加**（保留时间线）。哲学一句话：**记忆分热度，常驻的只有摘要与规则，冷数据落文件。**

## 我们（mind-stack）当前的对应

| 维度 | WorkBuddy | mind-stack | 判定 |
|---|---|---|---|
| 长期记忆本体 | 云端画像 + 本地 MD | Hindsight（本地 SQLite，facts/entities/consolidation） | ✅ 我们更强（可检索、可衰减、可回溯） |
| 常驻上下文 | MEMORY.md（有预算） | MEMORY.md（2200 字符，**当前 98% 满**） | ⚠️ 待整改 |
| 每日时间线 | append-only 日文件 + 30 天蒸馏 | 无（consolidation 是语义合并，不是时间线） | ⏳ 缺一环 |
| 读写权隔离 | 画像只读 / 规则可写 / 日志只追加 | orientation（用户裁决，只读注入）vs principles（可写） | ✅ 同构 |
| 类型化记忆 | Typed Memory（4 类 + YAML） | fact 无 type 字段 | ⏳ 可加 |
| 模糊回忆 | 服务端会话检索 | 本地 recall/reflect + 会话 FTS | ✅ 已覆盖（且不出本机） |
| 项目级记忆 | 工作区 memory/ | 每项目 docs/ + 技能 | ✅ 已有 |
| 成本 | 画像总结在服务端（云端算力） | 全本地 4B，实测 36.7 tok/s | ✅ 省钱但慢 |

## 值得借鉴的三条（按优先级）

1. **MEMORY.md 改成「索引 + 按需读」**：常驻只留标题索引（每行一条），细节落主题文件；预算从 2200 字符
   的「塞满」改成「索引永远装得下」。→ 直接解决我们 98% 满的硬伤。
2. **每日 append-only 日志 + 30 天蒸馏**：给「时间线」补上一环（Hindsight 的 consolidation 是语义合并，
   不能回答「上周三我在做什么」）。落地：`state/daily/YYYY-MM-DD.md`，cron 蒸馏进 facts 后删旧。
3. **fact 加 type 字段**（preference / rule / pitfall / fact）：检索时按 type 加权；偏好类 fact 直接进注入。

## 不建议照搬的

- **云端画像**：我们刻意不出本机（隐私第一），用 Hindsight consolidation 替代；
- **4000 字符预算**：预算给得再大也会满，问题不是额度而是「什么该常驻」。
