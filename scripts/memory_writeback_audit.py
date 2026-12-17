#!/usr/bin/env python3
"""memory_writeback_audit.py — 记忆写回体检（补 DSH 六层里"每个写回链都要体检"那一环）。

治什么：MEMORY.md / USER.md 里写死的东西会随时间腐烂——路径被挪、脚本被改名、cron 被删、
skill 被归档、端口改了，但记忆还照着旧的指挥，导致"照着记忆干，干出来是错的"。

检查项：
  1. 记忆里出现的绝对路径（/opt/data/...、/opt/hermes/...）是否仍存在
  2. 提到的 scripts/xxx.y 是否仍在 /opt/data/scripts/
  3. 提到的 cron job id（12 位 hex）是否仍在 cron/jobs.json
  4. 提到的 skill 名是否还有对应目录
  5. 字符数是否逼近上限（memory 2200 / user 1375）
输出：只在有问题时打印（cron no_agent 静默通过）；--verbose 打印完整报告。
"""
import argparse
import json
import os
import re
import sys

BASE = '/opt/data'
MEM = os.path.join(BASE, 'memories/MEMORY.md')
USR = os.path.join(BASE, 'memories/USER.md')
JOBS = os.path.join(BASE, 'cron/jobs.json')
SKILLS = os.path.join(BASE, 'skills')
LIMITS = {MEM: 2200, USR: 1375}

# ★[2026-11-13 修复] 原来用 [\w./\-]，而 Python 的 \w 默认匹配 Unicode 汉字 ⇒
#   MEMORY.md 里「装/opt/data无效(网关python -P...)」会被解析成路径 `/opt/data无效`，
#   「/opt/hermes/.venv」前面紧跟中文时也会粘连 ⇒ 每天误报「路径不存在」2 处。
#   改成显式 ASCII 字符集，路径必然断在中文/全角标点之前。
PATH_RE = re.compile(r'(/(?:opt|volume1|usr|etc)/[A-Za-z0-9_./\-]+|~/[A-Za-z0-9_./\-]+)')
# ASCII-only char class: Python's \w matches CJK, so \b would glue Chinese text
# onto the filename ("扫码qr_login.py") and report a false "脚本不在 scripts/".
SCRIPT_RE = re.compile(r'([A-Za-z0-9_\-]+\.(?:py|sh))')
JOBID_RE = re.compile(r'\b([0-9a-f]{12})\b')


def load_jobs():
    try:
        d = json.load(open(JOBS, encoding='utf-8'))
        js = d if isinstance(d, list) else d.get('jobs', [])
        return {j.get('id') for j in js if j.get('id')}
    except Exception:
        return set()


def skill_names():
    out = set()
    for root, dirs, files in os.walk(SKILLS):
        if 'SKILL.md' in files:
            out.add(os.path.basename(root))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--verbose', action='store_true')
    a = ap.parse_args()

    job_ids = load_jobs()
    skills = skill_names()
    problems = []
    warnings = []   # ★ 提示级：要用户知道，但不该让 cron 判失败

    for path in (MEM, USR):
        if not os.path.exists(path):
            problems.append('❌ 记忆文件不存在: %s' % path)
            continue
        txt = open(path, encoding='utf-8').read()
        n = len(txt)
        lim = LIMITS.get(path, 2200)
        ratio = n / lim
        if a.verbose:
            print('== %s: %d/%d 字符（%.0f%%）' % (os.path.basename(path), n, lim, ratio * 100))
        # ★[2026-10-31] 原逻辑：>90% 记成 problem ⇒ exit 1 ⇒ cron 判 error ⇒ 每 15 分钟被
        #   巡检捡起来升级成 P0（一天刷十几条）。容量紧张是「该整理了」的提示，不是断链，
        #   更不是故障。
        # ★[2026-11-11] 再收一次：原来 ≥97% 仍记 problem → exit 1。实测 USER.md 到 99.4%
        #   （1367/1375）就触发，连败 3 次。问题是「记忆快满了」是**脚本成功发现的结论**，
        #   而 exit 1 的语义是「脚本自己执行失败」—— 两者混用会让 cron 把「该整理了」
        #   当成「工具坏了」，连败刷屏，真正的故障反而被噪音淹没。
        #   所以一律归 warnings（exit 0），但 97% 以上文案加重，确保推出来时够刺眼。
        if ratio >= 0.97:
            warnings.append('❗ %s 已用 %.0f%%（%d/%d），几乎无余量，新增记忆会被挤掉 —— '
                            '需要整理（脚本本身正常，这是体检结论不是故障）'
                            % (os.path.basename(path), ratio * 100, n, lim))
        elif ratio > 0.85:
            warnings.append('ℹ️ %s 已用 %.0f%%（%d/%d），建议整理腾余量（提示级，不算故障）'
                            % (os.path.basename(path), ratio * 100, n, lim))

        # 1) 绝对路径
        for p in set(PATH_RE.findall(txt)):
            p2 = p.rstrip('.,);`')
            if p2.startswith('~'):
                p2 = os.path.expanduser(p2)
            if len(p2) < 6:
                continue
            # 允许通配（如 cookies/<p>/main.json）跳过
            if '<' in p2 or '*' in p2:
                continue
            if p2.startswith('/volume1') or p2.startswith('/Hermes'):
                continue          # 宿主侧路径，容器内本就不可见
            if not os.path.exists(p2):
                problems.append('❌ 路径不存在: %s（%s 里引用了）' % (p2, os.path.basename(path)))

        # 2) 脚本名
        for s in set(SCRIPT_RE.findall(txt)):
            # ★[2026-11-18 修误报] 两类不该报「脚本不在 scripts/」：
            #   ① 包的 __init__.py（如 plugins/hindsight/__init__.py）——它是包标记，本来就不在 scripts/；
            #   ② 文本里是带目录前缀的引用（xxx/yyy.py），且从未以 scripts/ 裸名出现 ⇒ 指的是别处的文件。
            if s.startswith('__') and s.endswith('__'):
                continue
            if re.search(r'[A-Za-z0-9_\-]+/' + re.escape(s), txt) and ('scripts/' + s) not in txt:
                continue
            cand = os.path.join(BASE, 'scripts', s)
            if not os.path.exists(cand):
                # 子目录白名单：hooks 2026-11-02 迁入、brain (principles/mem_index/score) 2026-12 迁入
                if any(os.path.exists(os.path.join(BASE, 'scripts', sub, s))
                       for sub in ('hooks', 'brain')):
                    continue
                # 全局找一找，给出迁移线索
                hit = None
                for root, _d, files in os.walk(BASE):
                    if s in files:
                        hit = os.path.join(root, s)
                        break
                    if root.count(os.sep) - BASE.count(os.sep) > 3:
                        continue
                problems.append('❌ 脚本不在 scripts/: %s%s' % (s, ('（在 %s）' % hit) if hit else ''))

        # 3) cron job id
        for jid in set(JOBID_RE.findall(txt)):
            if job_ids and jid not in job_ids:
                problems.append('❌ cron job 已不存在: %s（%s 里引用了）' % (jid, os.path.basename(path)))

        # 4) skill 名（只认形如 crypto-quant-system 这种带连字符的长名，避免误判英文单词）
        MODEL_KW = ('deepseek', 'glm', 'qwen', 'mimo', 'kimi', 'gpt', 'claude', 'gemini', 'grok', 'longcat', 'minimax')
        for cand in set(re.findall(r'(?<![-\w])([a-z][a-z0-9]+(?:-[a-z0-9]+){2,})\b', txt)):
            if any(k in cand for k in ('http', 'www')):
                continue
            if any(cand.startswith(k) for k in MODEL_KW):
                continue
            if cand in skills:
                continue
            if re.search(r'\.(py|sh|md|json|db|log)$', cand):
                continue
            # skills 下任何文件/目录同名也算有效引用（如 datahub-dashboard refs/xxx）
            found = False
            for root, dirs, files in os.walk(SKILLS):
                if cand in dirs or any(f.startswith(cand) for f in files):
                    found = True
                    break
            if found:
                continue
            # 只报"看起来是 skill 名"的候选
            if cand.count('-') >= 2:
                problems.append('⚠️ 可能失效的 skill 引用: %s' % cand)

    for w in dict.fromkeys(warnings):
        print(w)
    if problems:
        seen, uniq = set(), []
        for p in problems:
            if p not in seen:
                seen.add(p)
                uniq.append(p)
        print('🧠 记忆写回体检发现 %d 处问题：' % len(uniq))
        for p in uniq[:20]:
            print('  ' + p)
        if len(uniq) > 20:
            print('  … 其余 %d 处省略' % (len(uniq) - 20))
        return 1
    if a.verbose:
        print('✅ 记忆写回体检通过（路径 / 脚本 / cron id / skill 引用全部有效）')
    return 0


if __name__ == '__main__':
    sys.exit(main())
