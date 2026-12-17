#!/bin/bash
# cron_ollama_mem_guard.sh — ollama 内存上限守卫（上限 4GB）
# 逻辑：连续 2 次巡检（10 分钟间隔）RSS 都 > 4GB 才动手，避免打断正在跑的请求；
#       动作 = 调 ollama API 把已加载模型 keep_alive=0 卸载（不杀服务，下次请求自动冷启）。
LIMIT_KB=4194304   # 4GB
STATE=/opt/data/state/ollama_mem_guard.strikes
API=http://127.0.0.1:11434

RSS=$(ps -axo rss,command | grep -i "[o]llama" | awk '{s+=$1} END {print s+0}')
if [ "${RSS}" -le "${LIMIT_KB}" ]; then
  echo 0 > "${STATE}" 2>/dev/null
  exit 0
fi

N=$(cat "${STATE}" 2>/dev/null || echo 0)
N=$((N + 1))
echo "${N}" > "${STATE}"
if [ "${N}" -lt 2 ]; then
  exit 0
fi

MODELS=$(curl -s -m 8 "${API}/api/ps" | /opt/data/.venv/bin/python3 -c "import json,sys;print(' '.join(m['name'] for m in json.load(sys.stdin).get('models',[])))" 2>/dev/null)
for m in ${MODELS}; do
  curl -s -m 20 "${API}/api/generate" -d "{\"model\":\"${m}\",\"keep_alive\":0}" -o /dev/null
done
sleep 5
echo "⚠️ ollama 内存超 4GB（RSS $((RSS/1024))MB）→ 已卸载: ${MODELS:-无}（连续第 ${N} 次超限）"
echo 0 > "${STATE}"
