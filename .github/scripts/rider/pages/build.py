import datetime as dt
import hashlib, json, os, re, shutil, subprocess, sys, tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
import view

root = Path(__file__).resolve().parent
site = Path('site')
tmp = Path(os.environ['RUNNER_TEMP'])
repo = 'yoyoboot/.github'
event = json.loads(Path(os.environ['GITHUB_EVENT_PATH']).read_bytes())
auto = 'workflow_run' in event
inputs = event.get('inputs') or {}
source = str(event['workflow_run']['id']) if auto else inputs['source']

def api(path):
    return json.loads(subprocess.check_output(['gh','api',f'repos/{repo}/actions/{path}']))

def download(number, name):
    dest = Path(tempfile.mkdtemp(dir=tmp))
    subprocess.run(['gh','run','download',str(number),'-R',repo,'-n',name,'-D',dest],check=True)
    return dest

def restore():
    for a in api('artifacts?name=rider-pages-state&per_page=30')['artifacts']:
        if a['expired']:
            continue
        number = a['workflow_run']['id']
        run = api(f'runs/{number}')
        if (run['path']=='.github/workflows/rider-pages.yml' and run['head_branch']=='main'
            and run['head_repository']['full_name']==repo and run['status']=='completed'
            and run['conclusion']=='success'):
            shutil.copytree(download(number, a['name']),site)
            return json.loads((site/'reports.json').read_bytes())
    if source!='migration':
        raise ValueError('No prior site available. Restore the published archive before updating.')
    site.mkdir()
    return {'quality':[], 'nightly':[]}

def nightly(number):
    sys.path.insert(0,str(root.parent/'nightly'))
    import history
    key = history.derive()
    data = history.read(download(number,'nightly-baseline')/'baseline.idx', key)
    if data['run']!=str(number) or not re.fullmatch('[a-f0-9]{40}',data['sha']):
        raise ValueError('Mismatched nightly baseline')
    old = history.previous(key, number)
    counts, changes, _, _ = history.statistics(data['rows'], old)
    suite = ET.Element('testsuite',name='Rider',tests=str(len(data['rows'])),
                       failures=str(counts['failed']),skipped=str(counts['skipped']),errors='0')
    for digest, (status,*rest) in sorted(data['rows'].items()):
        if not re.fullmatch('[a-f0-9]{64}',digest) or status not in ('failed','skipped','passed'):
            raise ValueError('Unexpected anonymous index')
        case = ET.SubElement(suite,'testcase',classname='Rider',name='Case '+digest[:20])
        if rest:
            case.set('time',str(float(rest[0])))
        if status=='failed':
            ET.SubElement(case,'failure',message='Failure details are private')
        if status=='skipped':
            ET.SubElement(case,'skipped')
    work = Path(tempfile.mkdtemp(dir=tmp))
    tests = work/'junit'
    tests.mkdir()
    ET.ElementTree(suite).write(tests/'TEST-Rider.xml',encoding='utf-8')
    config = work/'allurerc.json'
    config.write_text(json.dumps(dict(name=f'Rider · dev-1021 · {number}',
                      plugins={'awesome':{'options':{'singleFile':True}}})))
    public_env = {k:os.environ[k] for k in ('PATH','HOME','RUNNER_TEMP')}
    subprocess.run(['npm','install','--prefix',work,'--ignore-scripts','--no-audit','--no-fund',
                    'allure@3.34.1'],check=True,env=public_env,cwd=work)
    output = work/'output'
    subprocess.run(['node',work/'node_modules/allure/cli.js','generate',tests,'-c',config,'-o',output],
                   check=True,cwd=work,env=public_env)
    stats = json.loads((output/'summary.json').read_bytes())['stats']
    if any(stats.get(k,0)!=counts[k] for k in ('passed','failed','skipped')):
        raise ValueError('Allure counters differ')
    (site/'allure').mkdir(exist_ok=True)
    shutil.copyfile(output/'index.html',site/'allure/index.html')
    print('Verified Allure',number,dict(counts))
    return dict(complete=True,sha=data['sha'],counts=counts,changes=changes,previous=int(old['run']) if old else None)

def collect(number):
    run = api(f'runs/{number}')
    kind = {f'.github/workflows/rider-{k}.yml':k for k in ('quality','nightly')}[run['path']]
    if (run['head_repository']['full_name']!=repo or run['head_branch']!='main'
        or run['status']!='completed' or run['run_attempt']!=1):
        raise ValueError('Expected a completed main run')
    names = {a['name'] for a in api(f'runs/{number}/artifacts?per_page=100')['artifacts'] if not a['expired']}
    if kind=='quality' and number==51119894209:
        data = json.loads((root/'seed.json').read_bytes())
        if data['run']!=number or sum(data['rules'].values())!=data['total']:
            raise ValueError('Invalid migration totals')
    elif kind=='nightly' and 'nightly-baseline' in names:
        data = nightly(number)
    else:
        jobs = {j['name'] for j in api(f'runs/{number}/jobs?per_page=100')['jobs']}
        if kind=='quality' and all('target-'+p in jobs for p in ('syntax','backend','frontend','clones')):
            from quality_report import collect as quality
            data = quality(run,download,names)
        elif run['event']=='schedule' and run['conclusion']=='failure':
            data = dict(complete=False)
        elif auto:
            print('Unchanged or partial run. No delivery.')
            sys.exit(0)
        else:
            raise ValueError('No full report found')
    start,end = [dt.datetime.fromisoformat(run[k].replace('Z','+00:00')) for k in ('run_started_at','updated_at')]
    data.update(run=number,seconds=int((end-start).total_seconds()),
                time=start.astimezone(dt.timezone(dt.timedelta(hours=8))).strftime('%Y-%m-%d %H:%M'))
    return kind,data,run['event']=='schedule'

def main():
    reports = restore()
    changed = []
    send = inputs.get('notify')=='true'
    for number in ([51119894209,50927828039] if source=='migration' else [int(source)]):
        if any(rows and rows[0]['run']>number for rows in reports.values() if any(x['run']==number for x in rows)):
            raise ValueError('Cannot roll back a published report')
        kind,data,scheduled = collect(number)
        rows = reports[kind]
        if rows and rows[0]['run']>number:
            raise ValueError('Stale report')
        if auto and rows and rows[0]['run']==number:
            return
        rows = [data]+[x for x in rows if x['run']!=number]
        complete = [x for x in rows if x['complete']][:30]
        reports[kind] = complete if data['complete'] else [data]+complete
        changed.append(kind)
        send |= auto and scheduled and os.environ['GITHUB_RUN_ATTEMPT']=='1'
    view.render(site,reports)
    (site/'reports.json').write_text(json.dumps(reports,ensure_ascii=False))
    hashes = {str(f.relative_to(site)):hashlib.sha256(f.read_bytes()).hexdigest() for f in site.rglob('*') if f.is_file()}
    receipt = dict(hashes=hashes,changed=changed,send=send)
    with open(os.environ['GITHUB_OUTPUT'],'a') as out:
        print('receipt='+json.dumps(receipt),file=out)
        print('publish=yes',file=out)

if __name__=='__main__':
    main()
