# -*- coding: utf-8 -*-
"""150「最后使用者为准」同步断言：照抄/基准推送/同写入者不动/首开照抄/计时中保护/409 裁决。假云端=route fulfill（按真实规则记写入者）。"""
import json, sys, time
from playwright.sync_api import sync_playwright

BASE = 'http://127.0.0.1:8417/index.html'
results = []
def check(n, c): results.append((n, bool(c))); print(('PASS ' if c else 'FAIL ') + n)

class Cloud:
    def __init__(self, data, writer, wts, ver=7): self.data, self.writer, self.wts, self.ver, self.posts, self.fail_first = data, writer, wts, ver, [], False
    def handle(self, route):
        req = route.request
        if req.method == 'GET':
            d = dict(self.data); d['_writer'] = self.writer; d['_wts'] = self.wts
            route.fulfill(status=200, content_type='application/json', body=json.dumps({'ok': 1, 'data': d, 'ver': self.ver}))
        else:
            self.posts.append({'url': req.url, 'body': json.loads(req.post_data or '{}')})
            if self.fail_first:
                self.fail_first = False; route.fulfill(status=409, content_type='application/json', body='{"ok":0}'); return
            q = dict(p.split('=', 1) for p in req.url.split('?')[1].split('&') if '=' in p)
            self.data = dict(self.posts[-1]['body']); self.writer = q.get('w', ''); self.wts = int(q.get('wt', '0')); self.ver += 1
            route.fulfill(status=200, content_type='application/json', body=json.dumps({'ok': 1, 'ver': self.ver}))

def ls(p, k): return p.evaluate("(k) => localStorage.getItem(k)", k)
def run(pw, cloud, seed_js, wait=1500):
    b = pw.chromium.launch(); ctx = b.new_context()
    ctx.route('**/wbsync/**', cloud.handle)
    ctx.add_init_script("if (!localStorage.getItem('__seeded')) { localStorage.setItem('__seeded','1'); (" + seed_js + ")(); }")
    p = ctx.new_page(); p.goto(BASE); p.wait_for_timeout(wait)
    return b, p

NOW = int(time.time() * 1000)
Y = int(time.time() * 1000) - 26 * 3600 * 1000   # 昨天(12-05)的一个真实时间戳——假的 1970 时间戳会被「按开始日归位」自愈搬走
cloud_data = {'checkins': ['2026-12-05'], 'timer_segments': {'2026-12-05': [{'start': Y, 'end': Y + 60000, 'duration': 60, 'subject': '数学'}]}}
def stale(lts): return """() => { localStorage.setItem('wblocal_dev','me'); localStorage.setItem('wblocal_lts', String(%d));
  localStorage.setItem('wb_checkins', JSON.stringify(['2026-12-04','2026-12-06']));
  localStorage.setItem('wb_timer_segments', JSON.stringify({'2026-12-06':[{'start': Date.now()-60000,'end': Date.now(),'duration':60,'subject':'数学'}]})); }""" % lts

with sync_playwright() as pw:
    c = Cloud(json.loads(json.dumps(cloud_data)), 'other', NOW); b, p = run(pw, c, stale(NOW - 1000000))
    ck = json.loads(ls(p, 'wb_checkins')); seg = json.loads(ls(p, 'wb_timer_segments'))
    check('T1 照抄云端(12-06 清掉、12-05 到位)', '2026-12-06' not in ck and '2026-12-05' in seg and '2026-12-06' not in seg)
    check('T1 照抄后不回推', len(c.posts) == 0)
    check('T1 云端仍是对方的写入者', c.writer == 'other')
    b.close()

    c = Cloud(json.loads(json.dumps(cloud_data)), 'other', NOW - 5000000); b, p = run(pw, c, stale(NOW))
    check('T2 本地保留', '2026-12-06' in json.loads(ls(p, 'wb_checkins')))
    check('T2 整库推送 mode=full 带身份', len(c.posts) == 1 and 'mode=full' in c.posts[0]['url'] and 'w=me' in c.posts[0]['url'])
    check('T2 推送体=本地全量(含 12-06 段)', bool(c.posts) and '2026-12-06' in c.posts[0]['body'].get('timer_segments', {}))
    check('T2 推送不带实时计时状态', bool(c.posts) and 'timer_state' not in c.posts[0]['body'])
    b.close()

    c = Cloud(json.loads(json.dumps(cloud_data)), 'me', NOW); b, p = run(pw, c, stale(NOW - 1000))
    check('T3 同写入者不照抄不推送', len(c.posts) == 0 and '2026-12-06' in json.loads(ls(p, 'wb_checkins')))
    b.close()

    c = Cloud(json.loads(json.dumps(cloud_data)), 'other', NOW); b, p = run(pw, c, "() => {}")
    check('T4 首开设备照抄云端且不回推', json.loads(ls(p, 'wb_checkins')) == ['2026-12-05'] and len(c.posts) == 0)
    check('T4 分配了设备身份', bool(ls(p, 'wblocal_dev')))
    b.close()

    c = Cloud(json.loads(json.dumps(cloud_data)), 'other', NOW)
    b, p = run(pw, c, stale(NOW - 1000000).replace("})); }", "})); localStorage.setItem('wb_timer_state', JSON.stringify({running:true,start:123})); }"))
    check('T5 计时中实时状态保留', json.loads(ls(p, 'wb_timer_state')).get('running') is True)
    b.close()

    c = Cloud(json.loads(json.dumps(cloud_data)), '', 0); b, p = run(pw, c, "() => {}")
    check('T7 过渡期(云端无写入者)空白设备照抄且不回推', json.loads(ls(p, 'wb_checkins')) == ['2026-12-05'] and len(c.posts) == 0)
    b.close()
    c = Cloud({}, '', 0); b, p = run(pw, c, stale(NOW))
    check('T8 云端全空时本地推上去成为基准', len(c.posts) == 1 and c.writer == 'me')
    b.close()
    c = Cloud(json.loads(json.dumps(cloud_data)), 'other', NOW - 5000000); c.fail_first = True
    b, p = run(pw, c, stale(NOW), wait=3500)
    check('T6 409 后按时间戳裁决重推', len(c.posts) == 2 and c.writer == 'me' and '2026-12-06' in c.data.get('timer_segments', {}))
    b.close()

f = [n for n, ok in results if not ok]
print('\n==== %d/%d PASS ====' % (len(results) - len(f), len(results)))
sys.exit(1 if f else 0)
