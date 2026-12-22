from model import RULES
from html import escape

def page(title,content,prefix=''):
    return f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Rider · {title}</title>
<style>
*{{box-sizing:border-box}}body{{margin:0;background:#f3f6fa;color:#142745;font:16px/1.65 system-ui,sans-serif}}
main{{max-width:1020px;margin:auto;padding:28px 5%}}nav,section{{display:flex;flex-wrap:wrap;gap:16px;align-items:center}}
nav{{border-bottom:1px solid #d7dfe9;padding-bottom:18px}}nav b{{margin-right:auto;letter-spacing:2px}}
article{{background:white;border:1px solid #dee6ef;border-radius:15px;padding:22px;margin:16px 0;overflow:auto}}
h1,h2,p{{margin:8px 0}}h1{{margin-top:32px}}a{{color:#155ab8;text-decoration:none;font-weight:600}}a:hover{{text-decoration:underline}}
small,footer{{color:#556682}}strong{{font-size:26px;display:block;line-height:1.3;font-variant-numeric:tabular-nums}}
section div{{min-width:105px;flex:1}}section{{margin:22px 0}}.red{{color:#b03930}}.green{{color:#007564}}
table{{border-collapse:collapse;width:100%;white-space:nowrap}}td,th{{padding:9px;text-align:right;border-bottom:1px solid #e5ebf1}}
td:first-child,th:first-child{{text-align:left}}details{{margin-top:16px}}summary{{cursor:pointer}}code{{color:#52617c}}
</style><main><nav><b>RIDER / CI</b><a href="{prefix}./">总览</a><a href="{prefix}quality/">代码质量</a>
<a href="{prefix}allure/">Allure 3 ↗</a></nav><h1>{title}</h1><small>dev-1021　/　北京时间</small>
{content}<footer>公开统计 · 匿名用例仅展示状态，旧批次未采集单条耗时。错误、源码与诊断附件不公开。</footer></main></html>"""

def metrics(items):
    return '<section>'+''.join(f'<div><strong class="{color}">{n}</strong>{k}</div>' for k,n,color in items)+'</section>'

def ratio(a,b):
    return f'{a/b:.2%}' if b else '—'

def ci(r):
    return f'<a href="https://github.com/yoyoboot/.github/actions/runs/{r["run"]}">CI #{r["run"]} ↗</a>'

def card(kind,rows):
    r = next(x for x in rows if x['complete'])
    warn = '' if rows[0]['complete'] else '<p class="red">最新尝试不完整 '+ci(rows[0])+'，下方保留上次完整结果。</p>'
    if kind=='quality':
        s = r['stats']
        title = '代码质量'
        values = [('检查项命中',r['total'],''),('新增',r['changes'].get('新增',0) if r['comparable'] else '—','red'),
                  ('重复率',ratio(s['duplicates'],s['lines']),''),('增量重复率',ratio(s['hits'],s['added']),'green')]
        link = '<a href="quality/">查看规则明细 →</a>'
    else:
        title = '夜间集成测试'
        c = r['counts']
        values = [('用例合计',sum(c.values()),''),('通过',c.get('passed',0),'green'),('失败',c.get('failed',0),'red'),('跳过',c.get('skipped',0),'')]
        link = '<a href="allure/">打开 Allure 3 →</a>'
    delta = '　'.join(f'{escape(k)} {n}' for k,n in r['changes'].items())
    history = ''
    for x in rows:
        if x['complete']:
            summary = f"命中 {x['total']}" if kind=='quality' else f"失败 {x['counts'].get('failed',0)} / {sum(x['counts'].values())}"
            history += f"<tr><td>{x['time']}</td><td>{x['sha'][:10]}</td><td>{summary}</td><td>{ci(x)}</td></tr>"
    details = f'<details><summary>最近完整批次</summary><table>{history}</table></details>'
    return f"""<article><h2>{title}</h2>{warn}<small>{r['time']}　·　{r['sha'][:10]}　·　{r['seconds']//60} 分 {r['seconds']%60} 秒</small>
{metrics(values)}<p>{delta}</p>{link}　　 {ci(r)}{details}</article>"""

def download(links,kind,label):
    item = links['files'][kind]
    url = f"https://github.com/yoyoboot/.github/actions/runs/{links['delivery']}/artifacts/{item['id']}"
    return f"""<a href="{url}" data-expiry="{item['expires_at']}">↓ {label} · {item['size_in_bytes']/1048576:.1f} MB</a>"""

def render(site,reports,links):
    body = f"""<article><h2>Agent 治理包</h2><section>{download(links,'all','下载完整治理包')}
{download(links,'quality','质量包')}{download(links,'nightly','测试包')}</section>
<small>最近完整批次 · 登录 GitHub 下载加密 ZIP · 保留 30 天，至 {links['files']['all']['expires_at'][:10]} UTC</small>
<details><summary>在维护机直接下载并解密</summary>
<p>在项目 src 目录执行，需维护机私钥和已登录的 GitHub CLI。</p>
<pre>python tools/public-build-runner/governance.py --delivery {links['delivery']}</pre>
<small>仅取一种时追加 --kind quality 或 --kind nightly。已下载可追加 --archive 文件路径。</small></details>
<script>for(const a of document.querySelectorAll('[data-expiry]'))if(Date.parse(a.dataset.expiry)<Date.now())a.replaceWith('附件已过期')</script></article>"""
    (site/'index.html').write_text(page('工程质量总览',body+''.join(card(k,reports[k]) for k in ('quality','nightly'))))
    q = next(x for x in reports['quality'] if x['complete'])
    s = q['stats']
    rows = ''
    for rule,count in sorted(q['rules'].items(),key=lambda p:-p[1]):
        new = q['new'].get(rule,0) if q['comparable'] else '—'
        rows += f'<tr><td>{RULES[rule]}　<code>{rule}</code></td><td>{count}</td><td>{new}</td></tr>'
    body = card('quality',reports['quality']).replace('href="quality/"','href="#rules"')
    body += f"""<article id="rules"><h2>规则分布</h2><p>{q['files']:,} 个文件 · .NET / Vue · 对照 {q.get('base','')[:10] or '暂无'}</p>
<p>重复有效行 {s['duplicates']:,} / {s['lines']:,}　·　变更中重复 {s['hits']:,} / {s['added']:,} 行</p>
<small>规则命中供人工评审，不能直接认定为缺陷。重复率排除 DTO 与实体。</small>
<table><tr><th>规则</th><th>总数</th><th>新增</th></tr>{rows}</table></article>"""
    (site/'quality').mkdir(exist_ok=True)
    (site/'quality/index.html').write_text(page('静态分析',body,'../'))
