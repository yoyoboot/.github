import base64, hashlib, hmac, json, os, time
from urllib import request, parse, error

env = os.environ
base = 'https://yoyoboot.github.io/.github/'
receipt = json.loads(env['RECEIPT'])

def fetch(name,digest):
    for attempt in range(15):
        url = base+name.removesuffix('index.html')+'?delivery='+env['GITHUB_RUN_ID']+'-'+str(attempt)
        try:
            with request.urlopen(url,timeout=20) as response:
                body = response.read()
            if hashlib.sha256(body).hexdigest()==digest:
                print('Verified',name,len(body))
                return body
        except (error.URLError,TimeoutError):
            pass
        time.sleep(5)
    raise ValueError('Public content mismatch: '+name)

def deliver(reports):
    titles = {'quality':'代码质量','nightly':'每日回归'}
    title = 'Rider · '+('质量与回归报告已上线' if len(receipt['changed'])>1 else titles[receipt['changed'][0]])
    lines = ['### '+title, f'[报告总览]({base}) · dev-1021']
    for kind in receipt['changed']:
        r = reports[kind][0]
        ci = f"https://github.com/yoyoboot/.github/actions/runs/{r['run']}"
        link = base
        if not r['complete']:
            text = '本次不完整，首页保留上次完整结果'
        elif kind=='quality':
            link += 'quality/'
            text = f"命中 {r['total']} 项"
            if r['comparable']:
                text += ' · '+' · '.join(k+' '+str(r['changes'].get(k,0)) for k in ('新增','复发','已恢复','持续'))
        else:
            link += 'allure/'
            c = r['counts']
            text = f"通过 {c.get('passed',0)} · 失败 {c.get('failed',0)} · 跳过 {c.get('skipped',0)}"
        lines.append(f"**{titles[kind]}** · {r['time']} 北京时间 · {r['seconds']//60} 分 {r['seconds']%60} 秒")
        lines.append(text)
        commit = f" ｜ [提交 {r['sha'][:8]}](https://github.com/ltm0203/Knight-boss/commit/{r['sha']})" if r.get('sha') else ''
        lines.append(f"[{titles[kind]}报告]({link}){commit} ｜ [CI #{r['run']}]({ci})")
    stamp=str(int(time.time()*1000))
    secret=env['NOTIFY_SECRET']
    sign=hmac.digest(secret.encode(),(stamp+'\n'+secret).encode(),hashlib.sha256)
    url=env['NOTIFY_WEBHOOK']+'&'+parse.urlencode(dict(timestamp=stamp,sign=base64.b64encode(sign)))
    if not url.startswith('https://oapi.dingtalk.com/robot/send?'):
        raise ValueError('Unexpected endpoint')
    body=dict(msgtype='markdown',markdown=dict(title=title,text='\n\n'.join(lines)))
    req=request.Request(url,data=json.dumps(body).encode(),headers={'Content-Type':'application/json'})
    with request.urlopen(req,timeout=15) as response:
        code=json.load(response).get('errcode')
        if code!=0:
            raise ValueError(f'Notification rejected: {code}')
    print('DingTalk Markdown accepted, errcode=0')

for name,digest in receipt['hashes'].items():
    content = fetch(name,digest)
    if name=='reports.json':
        reports=json.loads(content)
if receipt['send']:
    deliver(reports)
