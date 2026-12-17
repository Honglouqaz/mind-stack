# mind-stack —— 记忆 · 思维 · 知识 三层 AI 认知栈

一套**完全本地、可自托管**的 AI 长期认知系统：把「AI 记住什么（记忆）」「AI 怎么想（思维）」「AI 知道什么（知识）」
拆成三层，各自有独立的存储、写入规则与检索路径，再在上层用统一索引把它们缝在一起。

> 本仓库只包含**架构、脚本与配置模板**，不含任何个人数据。所有示例值均为占位符。

## 为什么不是「一个大 prompt + 一个向量库」

见过太多「记忆系统」最后退化成三件事之一：塞满的 MEMORY.md、检索不回去的向量库、或者每轮都重新总结一遍。
本栈的设计出发点是三条硬约束：

| 约束 | 做法 |
|---|---|
| **上下文有预算** | 常驻上下文的只有「索引 + 规则」，细节落文件按需读（学 WorkBuddy 的索引/主题文件分层） |
| **记忆必须能改变行为** | 事实（fact）进检索、规则（principle）进注入、偏差（orientation）进裁决，三者写入路径不同 |
| **必须能遗忘** | 每条记忆带 `last_used` 与衰减分；长期未用自动进归档，不让三个月前和昨天同权 |

## 三层架构

```
                      ┌─────────────────────────────────────────────┐
   注入层（每轮上下文）│  MEMORY.md 索引 · principles 规则 · orientations │
                      └───────────────▲─────────────────────────────┘
                                      │ 注入（预算受控）
   ┌──────────────────┬───────────────┴───────┬─────────────────────┐
   │  ① 记忆层         │  ② 思维层              │  ③ 知识层            │
   │  Hindsight (SQLite)│  principles / orientation │  docs + vault + skills │
   │  facts · entities  │  「什么情况下怎么判」   │  Markdown 语料         │
   │  consolidation     │  用户裁决 > 通用规则    │  FTS + 语义 + 表        │
   └────────┬─────────┴───────────┬───────────┴──────────┬──────────┘
            │ 抽取/巩固/回写        │ 提取/校验/案例         │ 文档索引
   ┌────────▼─────────────────────▼──────────────────────▼──────────┐
   │            统一索引 memory_index.db（实体ID 与 Hindsight 同源）    │
   │   facts / docs / tokens / usage / 衰减 / 归档 / 盲测闸门 score    │
   └────────────────────────────────────────────────────────────────┘
            ▲                                        ▲
     本地 LLM（ollama）                        外部源：会话 / 录音 / 文档
```

### ① 记忆层 —— Hindsight（本地 SQLite）

- **fact**：从对话/录音里抽取的原子事实，带实体链接、时间锚点、置信度。
- **consolidation**：后台把零散 fact 合并成稳定的 observation；本栈把它放在**低频**任务上。
- **两段模型**：`retain`（高频抽取）用小模型，`consolidation`（低频归纳）可上大模型 —— 具体见
  [`skills/hindsight-local-llm-config.md`](skills/hindsight-local-llm-config.md) 的配置矩阵。
- 全部本地推理：ollama + q4_K_M 量化模型，24GB Mac 可跑，内存上限靠外部守卫兜底。

### ② 思维层 —— principles / orientations

| 文件 | 作用 | 写入权 |
|---|---|---|
| `scripts/principles.py` | 从失败案例中提取**可证伪的原理**（含适用条件、反例、置信度），并提供 `extract / list / verify / cases / link` 子命令 | 模型可写，但每条必须带案例与反例 |
| `scripts/orientation.py` | **取向**（用户裁决过的偏好：凌驾于一般规则之上），注入顺序先于 principles | 只有用户裁决可写 |

> 关键设计：**「取向先于原理」**——用户拍板过的事，不再被通用规则推翻。这是把「谁是决策者」写进系统结构里。

### ③ 知识层 —— docs / vault / skills

- Markdown 语料（笔记、教案、技能），走 **FTS5 + 本地语义向量**双路检索；
- 大表数据（行情、健康、料号）留在 SQLite，不进上下文，查时按需取；
- 与记忆层通过**同一套实体 ID**（Hindsight UUID）互跳：点开一个实体能同时看到事实、文档、用量。

### 统一索引 memory_index.db

- 事实 / 文档 / token / 调用统计 / 衰减分 / 归档状态全部一张库；
- **衰减**：`score = f(重要度, 最近使用, 出现次数)`，低于阈值进归档（可复活）；
- **盲测闸门** `scripts/score.py`：用固定盲测集打分，纪律是「用完即弃换新闸门，不逐题调参」，避免自欺。

## 与 WorkBuddy 记忆系统的对照（借鉴点）

| WorkBuddy 做法 | 本栈现状 | 采纳 |
|---|---|---|
| 三层记忆（云画像 / 用户 MEMORY.md / 工作区 `.workbuddy/memory/`） | Hindsight facts + MEMORY.md + docs | ✅ 已同构；差额在「工作区级」 |
| 用户级 MEMORY.md 有 **字符预算**（~4000）且常驻 | 本栈 2200 字符，**利用率 98%** | ⚠️ 待整改：改成「索引 + 主题文件按需读」 |
| 每日日志 **append-only** + 30 天蒸馏进 MEMORY.md | 有 hindsight consolidation，无「按日文件时间线」 | ⏳ 可加 |
| 自动习得画像 **只读**（防本地篡改）/ 显式规则 **可写** | orientations（用户裁决）只读 vs principles 可写 | ✅ 同构 |
| 类型化记忆（YAML frontmatter 分 4 类） | fact 无类型字段 | ⏳ 可给 fact 加 `type`（preference/rule/pitfall/fact）做检索加权 |
| 跨项目模糊回忆走**服务端**会话检索 | 本地 Hindsight `recall/reflect` + 会话 FTS | ✅ 已覆盖，无需上云 |

细节对照与落地清单见 [`docs/workbuddy-vs-ours.md`](docs/workbuddy-vs-ours.md)。

## 目录

```
mind-stack/
├── README.md
├── docs/
│   ├── architecture.md          # 三层设计、数据流、衰减与盲测
│   └── workbuddy-vs-ours.md     # 与 WorkBuddy 记忆系统逐项对照 + 待办
├── configs/
│   ├── ollama_serve.sh          # 本地 LLM 启动（4 个内存开关）
│   └── hindsight-plist.template.xml  # launchd 模板（24 个 env，全部占位符）
├── scripts/
│   ├── principles.py            # 思维层：原理提取/校验/案例
│   ├── orientation.py           # 思维层：用户裁决取向
│   ├── memory_writeback_audit.py # 记忆写回体检（漂移/断链检测）
│   └── cron_ollama_mem_guard.sh # 本地 LLM 内存守卫（超限才卸载，静默）
└── skills/
    └── hindsight-local-llm-config.md  # 配置矩阵：不同机器 → 不同模型（含实测数据）
```

## 快速开始

```bash
# 1) 本地 LLM（ollama）+ 内存开关
bash configs/ollama_serve.sh            # 后台常驻：OLLAMA_KEEP_ALIVE=60s 等

# 2) Hindsight（记忆层）：见 docs/architecture.md 的启动段
#    关键 env：LLM_PROVIDER=ollama、LLM_MODEL=<4B>、CONSOLIDATION_LLM_MODEL=<4B|7B>、
#              LLM_OLLAMA_NUM_CTX=8192（24GB 机）

# 3) 思维层
python3 scripts/principles.py list
python3 scripts/orientation.py list

# 4) 体检
python3 scripts/memory_writeback_audit.py
```

## 实测数据（2026-12，Apple Silicon 24GB）

| 项 | 数值 |
|---|---|
| 本地抽取模型 qwen3:4b (q4_K_M) 权重 | 2.5 GB |
| 7B 模型权重（为什么 4GB 上限装不下 7B） | 4.7 GB |
| 4B + NUM_CTX=16384 峰值 | 4.3 GB（超 4GB 上限，守卫触发） |
| 4B + NUM_CTX=8192 峰值 | ≈3.3 GB |
| 本地生成速度（4B，CPU+GPU 混合） | ~36.7 tok/s |
| Hindsight API 自身常驻（embedding+rerank） | ≈1.1 GB |
| 空载 ollama 常驻 | ~40 MB（模型空闲 60s 即卸载） |

## 免责声明 / License

- 本项目为**个人自建系统**的架构与脚本分享，按「现状」提供，**不保证**适用于你的场景，不含任何服务承诺。
- 不包含任何个人数据、密钥或第三方账号信息；`configs/` 中全部为占位符。
- 允许学习、修改、自用；**商业使用请先联系作者**（见仓库 Issues）。
- 涉及第三方服务（Hindsight / ollama / 各 LLM）请遵守各自许可与当地法律；本仓库不对使用后果负责。
