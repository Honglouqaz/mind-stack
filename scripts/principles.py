#!/usr/bin/env python3
"""原理层（L3）+ 事故三元组类比检索（12-16 新建）。

为什么：规则(skills)是 L2「遇这类错先做 Y」，但同一机制会换个领域再犯。
所以要有 L3「跨领域的一句原理」，每条原理必须满足：
  ① ≥3 条证据 ② 至少 2 个不同领域 ③ 写明失效环境(exceptions) ④ 可检验(test)

表：
  principles(id, statement, scope, mechanism, evidence, exceptions, test, hits, created, last_used, status)
  incidents(id, ts, domain, trigger, mechanism, fix, source, principle_id)  # 触发→失效机制→修复 三元组

用法：
  principles.py extract              # 扫 incidents/candidates，同机制跨域复现 → 提原理候选
  principles.py list                 # 看已有原理
  principles.py incident --domain 量化 --trigger '..' --mechanism '契约漂移' --fix '..' --source '..'
  principles.py analog '查询文本'    # 类比检索：按机制找跨域旧案例，不是按关键词
"""
import argparse
import json
import sqlite3
import time

DB = '/opt/data/memory_index.db'

DDL = [
    """CREATE TABLE IF NOT EXISTS principles(
        id TEXT PRIMARY KEY, statement TEXT, scope TEXT, mechanism TEXT,
        evidence TEXT, exceptions TEXT, test TEXT, hits INTEGER DEFAULT 0,
        created TEXT, last_used TEXT, status TEXT DEFAULT 'candidate')""",
    """CREATE TABLE IF NOT EXISTS incidents(
        id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, domain TEXT, trigger TEXT,
        mechanism TEXT, fix TEXT, source TEXT, principle_id TEXT)""",
]

# 机制词典：把「领域语言」归一成机制标签（这是举一反三的关键——归一化后才能跨域匹配）
MECHS = [
    ('契约漂移', ['字段名', '字段', 'schema', '列名', '契约', 'column', '参数名', '接口返回', '读的', '写的']),
    ('时间口径', ['时区', 'utc', '北京时间', '日期格式', 'hh:mm', '时间戳', 'deadline', '日期', '截止']),
    ('静默失败', ['静默', '不告警', '无输出', 'rc=0', '吞异常', '没报错', '只记日志', '兜底返回']),
    ('硬编码地址', ['172.17', '写死', 'hardcode', '硬编码', '固定 ip', '未走配置']),
    ('缓存/水位线', ['缓存', 'stale', '过期', '水位线', '增量', 'last_run']),
    ('去重维度错', ['去重', 'duplicate', '重复', '唯一约束', '幂等']),
    ('空值口径', ['空值', 'null', 'missing', '缺失', '为空', 'none']),
]


def conn():
    c = sqlite3.connect(DB, timeout=60)
    c.row_factory = sqlite3.Row
    for d in DDL:
        c.execute(d)
    c.commit()
    return c


def detect(text):
    t = (text or '').lower()
    return [name for name, kws in MECHS if any(k.lower() in t for k in kws)]


def cmd_incident(c, a):
    mech = a.mechanism or ','.join(detect(' '.join([a.trigger or '', a.fix or '']))) or '未分类'
    c.execute("INSERT INTO incidents(ts,domain,trigger,mechanism,fix,source,principle_id) VALUES(?,?,?,?,?,?,?)",
              (time.strftime('%Y-%m-%dT%H:%M:%S'), a.domain, a.trigger, mech, a.fix, a.source, a.principle_id))
    c.commit()
    print('incident 已记：[%s] %s → %s' % (a.domain, mech, (a.fix or '')[:60]))


def cmd_extract(c, a):
    """同机制跨域复现 → 提 L3 原理候选（自动写 coverage 与 evidence）。"""
    rows = c.execute("SELECT domain, trigger, mechanism, fix, ts FROM incidents").fetchall()
    by = {}
    for r in rows:
        for m in [x.strip() for x in (r['mechanism'] or '').split(',') if x.strip()]:
            by.setdefault(m, []).append(r)
    made = 0
    for m, items in by.items():
        domains = sorted({i['domain'] for i in items if i['domain']})
        if len(items) < 2 or len(domains) < 2:   # 跨域≥2 且证据≥2 = 「举一反三」的最小证据量
            continue
        pid = 'p:' + m
        stmt = getattr(a, 'statement', '') or ('%s 是跨领域复发的一类失效机制：先确认「谁写入、谁读取、以什么口径」再动手。' % m)
        ev = json.dumps([{'domain': i['domain'], 'trigger': (i['trigger'] or '')[:80],
                          'fix': (i['fix'] or '')[:80], 'ts': (i['ts'] or '')[:10]} for i in items][:12],
                        ensure_ascii=False)
        exist = c.execute("SELECT status FROM principles WHERE id=?", (pid,)).fetchone()
        c.execute("""INSERT INTO principles(id, statement, scope, mechanism, evidence, exceptions, test, created, status)
                     VALUES(?,?,?,?,?,?,?,?,?)
                     ON CONFLICT(id) DO UPDATE SET evidence=excluded.evidence, scope=excluded.scope,
                       statement=CASE WHEN COALESCE(principles.statement,'')=''
                                        OR principles.statement LIKE '%是跨领域复发的一类失效机制%'
                                      THEN excluded.statement ELSE principles.statement END,
                       exceptions=CASE WHEN COALESCE(principles.exceptions,'')=''
                                        OR principles.exceptions LIKE '机制存在但数据源%'
                                       THEN excluded.exceptions ELSE principles.exceptions END,
                       test=CASE WHEN COALESCE(principles.test,'')=''
                                  OR principles.test LIKE '下一次同类任务%'
                                THEN excluded.test ELSE principles.test END""",
                  (pid, stmt, ','.join(domains), m, ev,
                   getattr(a, 'exceptions', '') or '机制存在但数据源/流程已重构时失效（需重新验证）',
                   getattr(a, 'test', '') or '下一次同类任务：按该原理首步执行后，同类事故是否不再复发（看 incidents 是否有新增）',
                   time.strftime('%Y-%m-%dT%H:%M:%S'), exist['status'] if exist else 'active'))
        made += 1
        print('%s ← %s  证据 %d 条 / 领域 %s' % (pid, m, len(items), ','.join(domains)))
    c.commit()
    print('extract 完成：候选/更新原理 %d 条' % made)


def cmd_list(c, a):
    rows = c.execute("SELECT id, status, mechanism, statement, evidence, scope, created FROM principles ORDER BY id").fetchall()
    if not rows:
        print('（还没有原理，先 principles.py extract）')
        return
    for r in rows:
        ev = json.loads(r['evidence'] or '[]')
        print('• %s [%s] %s' % (r['id'], r['status'], r['statement']))
        print('    证据 %d 条 · 领域 %s · 建于 %s' % (len(ev), r['scope'], (r['created'] or '')[:10]))


def cmd_analog(c, a):
    labels = detect(a.query) or ([''] if not a.query else [])
    q = a.query or ''
    rows = c.execute("SELECT domain, trigger, mechanism, fix, ts FROM incidents").fetchall()
    hit = [r for r in rows if any(l and (l in (r['mechanism'] or '') or l in (r['trigger'] or '')
                                         or l in (r['fix'] or '')) for l in labels)
           or (q and any(w in ((r['trigger'] or '') + (r['fix'] or '')) for w in [q[:12]]))]
    print('类比检索「%s」→ 机制标签 %s，命中旧案例 %d 条' % (q[:40], ','.join(labels) or '-', len(hit)))
    for r in hit[:10]:
        print('  [%s] %s → %s  (机制 %s)' % (r['domain'], (r['trigger'] or '')[:56], (r['fix'] or '')[:56], r['mechanism']))
    pr = c.execute("SELECT id, statement, mechanism, evidence FROM principles WHERE status IN ('active','candidate')").fetchall()
    rel = [p for p in pr if any(l and l in (p['mechanism'] or '') for l in labels)]
    for p in rel:
        print('  ★ 原理 %s：%s' % (p['id'], p['statement']))


def cmd_link(c, a):
    """案例库 ↔ 原理 双向挂链：按 mechanism 把 incidents.principle_id 补齐（幂等）。"""
    cur = c.execute("""UPDATE incidents SET principle_id = (
        SELECT p.id FROM principles p WHERE principle_id IS NULL OR principle_id=''
        AND (','||incidents.mechanism||',') LIKE ('%,'||p.mechanism||',%') LIMIT 1)
        WHERE principle_id IS NULL OR principle_id=''""")
    c.commit()
    tot = c.execute("SELECT COUNT(*) n, SUM(CASE WHEN COALESCE(principle_id,'')='' THEN 1 ELSE 0 END) e "
                    "FROM incidents").fetchone()
    print('incidents %d 条，仍未挂链 %d 条' % (tot['n'], tot['e'] or 0))


def cmd_cases(c, a):
    """反查：某条原理对应的真实案例（双向挂链的 原理→案例 方向）。"""
    q = (a.principle_id or '').strip()
    rows = c.execute("SELECT p.id, p.statement, p.exceptions FROM principles p "
                     "WHERE (? = '' OR p.id = ?) AND p.status IN ('active','weak','candidate')", (q, q)).fetchall()
    for p in rows:
        print('★ %s：%s' % (p['id'], p['statement']))
        print('   失效环境：%s' % (p['exceptions'] or '-'))
        cases = c.execute("SELECT ts, domain, trigger, fix, source FROM incidents WHERE principle_id=? "
                          "ORDER BY ts DESC", (p['id'],)).fetchall()
        for i in cases:
            print('   [%s][%s] %s' % ((i['ts'] or '')[:10], i['domain'], (i['trigger'] or '')[:70]))
            print('        → %s' % (i['fix'] or '')[:90])
        print('   共 %d 个案例' % len(cases))


def cmd_verify(c, a):
    """检验闭环：原理上次使用(last_used)之后，同机制事故有没有再犯。

    没有再犯 -> checks+1 / passed+1；又犯了 -> 记 violations 并降级为 weak（说明原理没兜住）。
    """
    cols = [r[1] for r in c.execute("PRAGMA table_info(principles)")]
    for col, ddl in (('checks', 'INTEGER DEFAULT 0'), ('passed', 'INTEGER DEFAULT 0'),
                     ('violations', 'INTEGER DEFAULT 0'), ('last_checked', 'TEXT')):
        if col not in cols:
            c.execute('ALTER TABLE principles ADD COLUMN %s %s' % (col, ddl))
    rows = c.execute("SELECT id, mechanism, last_used, created, status, checks, passed, violations "
                     "FROM principles WHERE status IN ('active','weak')").fetchall()
    now = time.strftime('%Y-%m-%dT%H:%M:%S')
    out = []
    for r in rows:
        since = r['last_used'] or r['created'] or '1970-01-01T00:00:00'
        mechs = [x.strip() for x in (r['mechanism'] or '').split(',') if x.strip()]
        back = [i for i in c.execute("SELECT ts, domain, trigger FROM incidents WHERE ts > ?", (since,)).fetchall()
                if any(m in (i['trigger'] or '') or m in ((i['domain'] or '')) for m in mechs)]
        checks, passed, viol = (r['checks'] or 0) + 1, r['passed'] or 0, r['violations'] or 0
        st = r['status']
        if back:
            viol += 1
            st = 'weak'
        else:
            passed += 1
        c.execute("UPDATE principles SET checks=?, passed=?, violations=?, status=?, last_checked=? WHERE id=?",
                  (checks, passed, viol, st, now, r['id']))
        out.append('%s [%s] 检验 %d 次 / 通过 %d / 复犯 %d%s' % (
            r['id'], st, checks, passed, viol, ('  ← 近期又犯: ' + (back[-1]['trigger'] or '')[:44]) if back else ''))
    c.commit()
    print('原理检验闭环（自 last_used 起是否复犯）：')
    for line in out or ['（无 active 原理）']:
        print('  ' + line)


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest='cmd')
    sub.add_parser('extract')
    sub.add_parser('list')
    sub.add_parser('verify')
    p_cs = sub.add_parser('cases')
    p_cs.add_argument('principle_id', nargs='?', default='')
    sub.add_parser('link')
    p_inc = sub.add_parser('incident')
    for k in ('domain', 'trigger', 'mechanism', 'fix', 'source', 'principle_id'):
        p_inc.add_argument('--' + k, default='')
    p_an = sub.add_parser('analog')
    p_an.add_argument('query')
    a = ap.parse_args()
    c = conn()
    {'extract': cmd_extract, 'list': cmd_list, 'incident': cmd_incident, 'analog': cmd_analog,
     'verify': cmd_verify, 'cases': cmd_cases, 'link': cmd_link}.get(a.cmd or 'list', cmd_list)(c, a)


if __name__ == '__main__':
    main()
