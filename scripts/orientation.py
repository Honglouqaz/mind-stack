#!/usr/bin/env python3
"""orientation.py — 取向库（用户裁决层，优先级高于通用方法论）。

为什么单开一层：视频里那句「当外部方法论冲突时，AI 会不知道听谁的 —— 你告诉它你的取向，
它才慢慢偏向你的价值选择」。冲突裁决目前只留在对话里，下次同样的分歧还要重问一遍。
所以把**用户拍过的板**存成表，检索时排在 principles 之前注入。

表 orientations(id, scope, ruling, kw, why, source, decided_at, hits, last_used, status)
用法：orientation.py list | add --scope --ruling --kw --why --source | match "问题文本"
"""
import argparse
import os
import sqlite3
import sys
import time

BASE = '/opt/data'
DB = os.path.join(BASE, 'memory_index.db')

DDL = """CREATE TABLE IF NOT EXISTS orientations(
    id TEXT PRIMARY KEY, scope TEXT, ruling TEXT, kw TEXT, why TEXT, source TEXT,
    decided_at TEXT, hits INTEGER DEFAULT 0, last_used TEXT, status TEXT DEFAULT 'active')"""

SEEDS = [
    dict(id='o:冲突取值', scope='数据/记忆',
         ruling='同一事实出现两个版本时，取时间较晚的那条为终值，较早的视为当时快照；不确定就不写进结论。',
         kw='冲突,两个版本,不一致,矛盾,哪个对,快照,终值',
         why='S1 覆盖率 50.0% vs 37.5% 那次：较晚 = 更晚的快照',
         source='conflicts #1-#4 处理 2026-12-16'),
    dict(id='o:战略取舍', scope='战略',
         ruling='视频/短剧类生成项目让位；先做能落地的项目与接小单。七猫两本长篇《至圣唐》《神泣》过稿是长期重点。',
         kw='战略,优先级,做什么,先做,视频,短剧,长篇,七猫,变现',
         why='用户 2026-12-16 明确战略顺序',
         source='USER.md · 长期目标优先级'),
    dict(id='o:交易方向', scope='量化',
         ruling='做多为主（launch/main_up/bottom_building），做空只在 top_building/retreat，极强逼空跳过开空；只做主线，左侧必等右侧确认。',
         kw='开仓,做多,做空,方向,仓位,止损,止盈,入场,逼空,主线',
         why='用户交易框架（92 科比 + 三层资金流）',
         source='USER.md · 交易'),
    dict(id='o:对外动作', scope='合规',
         ruling='投标/报价/发客户消息/发布/付款一律等用户本人点发，Agent 不代批不代发。',
         kw='发布,投标,报价,付款,客户,外发,私信',
         why='Notion 22.12 红线',
         source='SOUL.md §七.6'),
    dict(id='o:资源按需', scope='资源',
         ruling='视频/模型服务按需启停，不常驻占硬件；能用一行不写十行，能按需不常驻。',
         kw='显存,GPU,服务,常驻,启停,占用,资源,模型',
         why='用户原话「不要白白占用硬件资源」',
         source='SOUL.md §二·附 新功能标准'),
    dict(id='o:记忆瘦身', scope='记忆',
         ruling='MEMORY/USER 只留长期有效条目，过时内容归档到 docs 并删掉；逼近字符上限就精简。',
         kw='记忆,容量,上限,精简,过时,MEMORY,USER',
         why='两份记忆一度 2177/2200、1374/1375 满仓',
         source='docs/memory_archive_20261216.md'),
    dict(id='o:研究纪律', scope='研究',
         ruling='外部建议先查证据再采纳；盲测集用完即弃、换新闸门，不逐题调参（否则等于作弊）。',
         kw='盲测,benchmark,评测,调参,验证,证据,闸门',
         why='BLIND2/BLIND3/BLIND4 都被诊断污染过',
         source='docs/retrieval_blind_fix_20261216.md'),
]


def conn():
    c = sqlite3.connect(DB, timeout=30)
    c.row_factory = sqlite3.Row
    c.execute(DDL)
    return c


def seed(c):
    n = 0
    for d in SEEDS:
        if c.execute('SELECT 1 FROM orientations WHERE id=?', (d['id'],)).fetchone():
            continue
        c.execute('INSERT INTO orientations(id,scope,ruling,kw,why,source,decided_at) VALUES(?,?,?,?,?,?,?)',
                  (d['id'], d['scope'], d['ruling'], d['kw'], d['why'], d['source'],
                   time.strftime('%Y-%m-%dT%H:%M:%S')))
        n += 1
    c.commit()
    return n


def match(c, q, limit=2):
    q = (q or '')
    out = []
    for r in c.execute("SELECT * FROM orientations WHERE status='active'").fetchall():
        kws = [k.strip() for k in (r['kw'] or '').split(',') if k.strip()]
        if any(k in q for k in kws):
            out.append(r)
    return out[:limit]


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest='cmd')
    sub.add_parser('list')
    p_add = sub.add_parser('add')
    for k in ('id', 'scope', 'ruling', 'kw', 'why', 'source'):
        p_add.add_argument('--' + k, default='')
    p_m = sub.add_parser('match')
    p_m.add_argument('query')
    a = ap.parse_args()
    c = conn()
    print('seeded %d' % seed(c))
    if a.cmd == 'add' and a.ruling:
        c.execute('INSERT OR REPLACE INTO orientations(id,scope,ruling,kw,why,source,decided_at) '
                  'VALUES(?,?,?,?,?,?,?)',
                  (a.id or ('o:' + a.ruling[:8]), a.scope, a.ruling, a.kw, a.why, a.source,
                   time.strftime('%Y-%m-%dT%H:%M:%S')))
        c.commit()
        print('取向已存：%s' % a.ruling[:60])
    elif a.cmd == 'match':
        for r in match(c, a.query):
            print('%s [%s] %s' % (r['id'], r['scope'], r['ruling']))
    else:
        for r in c.execute('SELECT id,scope,ruling,hits,status FROM orientations ORDER BY id'):
            print('%-10s [%-6s] hits=%-3s %s' % (r['id'], r['scope'], r['hits'], r['ruling'][:60]))


if __name__ == '__main__':
    main()
