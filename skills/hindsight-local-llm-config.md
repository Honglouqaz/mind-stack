---
name: hindsight-local-llm-config
description: Use when tuning Hindsight's local LLM models or memory caps.
version: 1.0.0
author: Hermes (honglou)
license: CC-BY-NC-4.0
metadata:
  hermes:
    tags: [hindsight, ollama, memory, launchd, macos]
    related_skills: [memory-system, local-ai-media-stack]
---

# Hindsight + ollama 本地模型配置（按机器内存选配置）

## When to Use（何时用）
- 要给 Hindsight 换本地模型（retain/consolidation 分档）、压内存、或排查「内存又超限」。
- 要把 Hindsight 从云 provider 切到本地 ollama（或反过来）。

## 一、内存怎么算（先算再配，别拍脑袋）
`峰值 ≈ 权重 + KV缓存 + 计算缓冲(~0.4-0.5GB)`；**KV 缓存按 num_ctx 预分配**，是超限主因。

| 模型（q4_K_M） | 权重 | KV@8K(q8_0) | KV@16K(q8_0) | KV@32K(q8_0) |
|---|---|---|---|---|
| qwen3:4b-instruct-2507 | 2.5GB | ~0.65GB | ~1.3GB | ~2.6GB |
| qwen2.5:7b-instruct | 4.7GB | ~1.0GB | ~2.0GB | ~4.0GB |

实测（2026-12-17，Mac mini 24GB）：4B + NUM_CTX=16384 → 峰值 **4.3GB**，4GB 上限被守卫抓到一次；同模型 NUM_CTX=8192 → **~3.3GB**。
→ **4GB 上限装不下任何 7B**（权重就 4.7GB）；要 4GB 上限就必须 consolidation 也换 4B。

## 二、配置矩阵（不同配置 → 不同模型）

| 机器 | retain | consolidation | NUM_CTX | 建议上限 |
|---|---|---|---|---|
| 24GB Mac（本机） | qwen3:4b-instruct-2507-q4_K_M | **同一个 4B**（省掉换模型重载） | 8192 | 4GB |
| 32–64GB | 4B | qwen2.5:7b-instruct | 16384 | 8GB |
| 无 GPU / 低配 | 4B | 走云 provider（如 opencode-go deepseek-flash） | 8192 | 3GB |
| 全云托管 | — | — | — | 不设 |

- retain 高频 → 用小模型；consolidation 低频 → 可用大模型，但**必须配 MAX_LOADED_MODELS=1**，否则两模型叠加。
- NUM_CTX 取「实测最长上下文 ×1.3」：本机实测一次 consolidation 用到 6364 tokens → 8192 够。

## 三、ollama 侧 4 个开关（写在 serve 启动脚本里）
```bash
export OLLAMA_KEEP_ALIVE=60s          # 用完 1 分钟卸载，不常驻
export OLLAMA_MAX_LOADED_MODELS=1     # 绝不叠加两个模型
export OLLAMA_FLASH_ATTENTION=1       # KV 量化必须开
export OLLAMA_KV_CACHE_TYPE=q8_0      # KV 缓存砍半
export OLLAMA_NUM_PARALLEL=1          # 不要多份 KV
```

## 四、内存守卫（比「上限 env」更硬）
ollama 没有「内存上限」这个参数，硬上限只能靠外部守卫：
- 巡检 `ps -axo rss,command | grep [o]llama` 合计，超限**连续 2 次**（10 分钟间隔，避免打断正在跑的请求）才动手。
- 动作 = `POST /api/ps` 取已加载模型 → `POST /api/generate {model, keep_alive:0}` **卸载模型**（不杀服务，下次请求自动冷启）。
- 静默策略：只在动手时输出（cron 才推消息）。
- 注意：**hindsight API 自身另占 ~1.1GB**（embedding+rerank 本地模型，peak_rss 见 WORKER_STATS），不在 ollama 限额里，报数要分开说。

## 五、launchd 五个坑（都真踩过）
1. **plist 权限必须 644**，600 → `Bootstrap failed: 5: Input/output error`。
2. **launchd 缓存 env**：改完 plist 只 `kill` 进程没用（旧 env 复活）；必须 `bootout` + `bootstrap`。
3. **bootout 后立刻 bootstrap 会撞竞态**（也报 5）→ `sleep ≥5` 再 bootstrap。
4. 网关/受管进程内 `launchctl bootstrap|bootout` 会被守卫拦 → 写成一条命令交给用户独立终端跑。
5. 应急：网关内可 `source <plist 导出的 env 文件>` 手起 `hindsight-api --host 127.0.0.1 --port 18888 --idle-timeout 0` 兜底（env 用 plistlib 从 plist 导出，600 权限，**不回显密钥**）。

```bash
# 改完 plist 的标准收尾（用户终端）
launchctl bootout gui/$(id -u)/com.hermes.hindsight-api; sleep 5; \
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.hermes.hindsight-api.plist; sleep 8; \
curl -s http://127.0.0.1:18888/health; echo; \
ps eww -p $(pgrep -f "hindsight-api --host" | head -1) | tr ' ' '\n' | grep -E "NUM_CTX|CONSOLIDATION_LLM_MODEL"
```

## 六、校验清单
```bash
curl -s http://127.0.0.1:18888/health                      # 200
launchctl list | grep -i hindsight                        # 有 pid
ollama ps                                                 # 空载时无模型；加载时看 SIZE 是否超上限
ps eww -p $(pgrep -f 'hindsight-api --host' | head -1) | tr ' ' '\n' | grep -E 'NUM_CTX|LLM_MODEL'
grep WORKER_STATS logs/hindsight-api.out.log | tail -1     # pending=0 + peak_rss_mb
```

## 七、相关文件
- `~/Library/LaunchAgents/com.hermes.hindsight-api.plist`（24 个 env，全部 provider/model/base_url 都在这里）
- `scripts/ollama_serve.sh`（ollama 启动 + 4 个开关）
- `scripts/cron_ollama_mem_guard.sh`（每 10 分钟守卫）
- `scripts/hindsight_reload.sh`（改完 plist 的提醒器）
- 多模型实验：`ollama list` 里 qwen3:4b-instruct-2507-q4_K_M / qwen2.5:7b-instruct / qwen3:8b
