# 三层架构细节

## 数据流（一次对话 → 三层各自发生什么）

```
用户消息 ──▶ ① 记忆层：retain 抽取 facts（本地小模型）──▶ facts 表（含实体链接）
          ──▶ ② 思维层：命中 principle / orientation ⇒ 调整裁决（不做检索）
          ──▶ ③ 知识层：fts + 语义双路检索相关文档片段
                      ▲
        统一索引 memory_index.db：记录 last_used、衰减分、命中日志
                      │
   低频（每日/每周）──▶ consolidation：facts 合并成 observations；衰减归档；盲测打分
```

## 为什么「三层分开写」

| 层 | 写入时机 | 写入者 | 失败模式 |
|---|---|---|---|
| 记忆 (fact) | 每轮异步抽取 | 模型 | 噪声累积 → 用衰减 + 归档解决 |
| 思维 (principle) | 只在「踩坑复盘」后 | 模型 + 人工校验 | 过拟合个别案例 → 强制带反例 |
| 思维 (orientation) | 只有用户裁决 | **仅用户** | 被模型覆盖 → 写入权隔离（只读注入） |
| 知识 (doc) | 人工/流水线 | 人 | 过期 → 文档层单独 tokens 与 rescore |

## 检索路径（优先级）

1. **取向 / 原理**（注入，不走检索）—— 决定「怎么判」，必须稳定；
2. **facts**（Hindsight recall，语义+关键词+图遍历+重排）—— 决定「记得什么」；
3. **文档**（FTS5 + 语义）—— 决定「查得到什么」；
4. **原始会话**（FTS）—— 只在需要逐字原文时用。

## 衰减与归档

```
score = 0.45 * recency(last_used) + 0.35 * importance + 0.20 * log(1 + use_count)
recency = exp(-days_idle / 30)
```
- 低于阈值 → `archived=1`（**不删除**，可被检索复活并重置衰减）；
- 归档是**节能**：让注入与检索预算花在活记忆上；
- 每周重算，重算后 `sync_state.facts_at` 记水位。

## 盲测闸门

- 固定盲测集 → 打分脚本 → 出**可比的分数**；
- 纪律：**闸门用完即弃，换新题，不针对错题调参**（否则分数会变成过拟合的自我安慰）。

## Hindsight 启动（本地模型）

```bash
# env 全部在 launchd plist 里，模板见 configs/hindsight-plist.template.xml
hindsight-api --host 127.0.0.1 --port 18888 --idle-timeout 0
```

关键 env（24 个）：

| env | 24GB 机取值 | 说明 |
|---|---|---|
| `HINDSIGHT_API_LLM_PROVIDER` | `ollama` | 切云只需改这一处 + BASE_URL/MODEL |
| `HINDSIGHT_API_LLM_MODEL` | `<4B 模型名>` | retain（高频） |
| `HINDSIGHT_API_CONSOLIDATION_LLM_MODEL` | `<同一个 4B>` | 24GB 机省内存；大内存机可换 7B |
| `HINDSIGHT_API_LLM_OLLAMA_NUM_CTX` | `8192` | **内存第一杀手**，按实测最长上下文×1.3 取 |
| `HINDSIGHT_API_CONSOLIDATION_LLM_MAX_CONCURRENT` | `1` | 防并发多份 KV |
| `HINDSIGHT_API_ENABLE_AUTO_CONSOLIDATION` | `false` | 改成 cron 触发，避开白天抢内存 |

改完 plist 的收尾（launchd **缓存 env**，只 kill 没用）：

```bash
launchctl bootout gui/$(id -u)/com.hermes.hindsight-api; sleep 5; \
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.hermes.hindsight-api.plist; sleep 8; \
curl -s http://127.0.0.1:18888/health
```
