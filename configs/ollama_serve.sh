#!/bin/bash
# ollama_serve.sh —— 本地 LLM 服务（Ollama，:11434）
# 模型落 /opt/data/models/ollama（别落 ~/.ollama，怕系统盘被清）；registry 要代理，本地请求不过代理。
export OLLAMA_HOST=127.0.0.1:11434
export OLLAMA_MODELS=/opt/data/models/ollama
export HTTPS_PROXY=http://127.0.0.1:7890 HTTP_PROXY=http://127.0.0.1:7890
export NO_PROXY=127.0.0.1,localhost
# ★2026-12-17 省内存：hindsight retain=4B(3.9GB)、consolidation=7B(6-7GB) 一天只跑几次。
#   KEEP_ALIVE=60s → 最后一次调用后 1 分钟卸载（4B 冷启动只多 ~0.4s）；
#   MAX_LOADED_MODELS=1 → 同一时刻只留一个模型，7B 上场时 4B 让位，绝不叠加占内存。
export OLLAMA_KEEP_ALIVE=60s
export OLLAMA_MAX_LOADED_MODELS=1
# ★2026-12-17 内存硬上限 4GB（hindsight 两档模型都换成 4B，权重 2.5GB）：
#   KV 量化 q8_0 砍半 KV 缓存、NUM_PARALLEL=1 防多份 KV、FLASH_ATTENTION 必须开才支持 KV 量化
export OLLAMA_FLASH_ATTENTION=1
export OLLAMA_KV_CACHE_TYPE=q8_0
export OLLAMA_NUM_PARALLEL=1
export PATH="/opt/data/tools/ollama/Ollama.app/Contents/Resources:$PATH"
mkdir -p "$OLLAMA_MODELS"
exec /opt/data/tools/ollama/Ollama.app/Contents/Resources/ollama serve
