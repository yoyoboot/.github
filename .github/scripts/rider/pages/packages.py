"""Assemble encrypted evidence only. No CMS private key is available to the runner."""
from concurrent.futures import ThreadPoolExecutor
import json, os, shutil, sys
from pathlib import Path
from build import api, download, site
from view import render
import hashlib

root = Path('bundles')
jobs = ('backend-core','backend-integration','backend-personnel','backend-business',
        'backend-other','integration','frontend','playwright')
parts = ('backend','syntax','frontend','clones')

def gather(kind, record, previous):
    folder = root/kind
    folder.mkdir(parents=True)
    run = record['run']
    def fetch(task):
        number,name,dest = task
        shutil.copyfile(download(number,name)/'report.cms', folder/(dest+'.cms'))
    def available(number):
        return {a['name'] for a in api(f'runs/{number}/artifacts?per_page=100')['artifacts'] if not a['expired']}
    tasks = []
    if kind=='quality':
        names = available(run)
        for part in parts:
            tasks.append((run,f'quality-target-{part}-1',f'target-{part}'))
        if all(f'quality-base-{p}-1' in names for p in parts):
            tasks.extend((run,f'quality-base-{p}-1',f'base-{p}') for p in parts)
        elif record.get('base'):
            match = next((r for r in previous if r.get('sha')==record['base'] and r.get('version')==record['version']),None)
            names = available(match['run']) if match else set()
            if all(f'quality-target-{p}-1' in names for p in parts):
                tasks.extend((match['run'],f'quality-target-{p}-1',f'base-{p}') for p in parts)
    else:
        tasks.extend((run,job+'-1', 'target-'+job) for job in jobs)
        old = record.get('previous')
        if old:
            names = available(old)
            if all(job+'-1' in names for job in jobs):
                tasks.extend((old,job+'-1','base-'+job) for job in jobs)
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(fetch,tasks))
    (folder/'manifest.json').write_text(json.dumps(dict(record=record,branch='dev-1021',
        evidence={dest:number for number,_,dest in tasks}),ensure_ascii=False))

def prepare(reports):
    old = json.loads((site/'downloads.json').read_bytes()) if (site/'downloads.json').exists() else None
    for kind,rows in reports.items():
        current = next(r for r in rows if r['complete'])
        if old and old['runs'][kind]==current['run']:
            shutil.copytree(download(old['delivery'],'governance-'+kind),root/kind)
        else:
            gather(kind,current,rows)
    if any(p.is_symlink() or p.is_file() and p.suffix!='.cms' and p.name!='manifest.json' for p in root.rglob('*')):
        raise ValueError('Unexpected bundle file')

def finish(reports):
    delivery = int(os.environ['GITHUB_RUN_ID'])
    import time
    ids = {int(os.environ[k.upper()+'_ID']):k for k in ('quality','nightly','all')}
    for attempt in range(12):
        artifacts = api(f'runs/{delivery}/artifacts?per_page=100')['artifacts']
        entries = {ids[a['id']]:{k:a[k] for k in ('id','digest','expires_at','size_in_bytes')}
                   for a in artifacts if a['id'] in ids}
        if len(entries)==3:
            break
        time.sleep(5)
    else:
        raise ValueError('GitHub has not indexed the uploaded governance artifacts')
    runs = {k:next(r['run'] for r in rows if r['complete']) for k,rows in reports.items()}
    links = dict(delivery=delivery,runs=runs,files=entries)
    (site/'downloads.json').write_text(json.dumps(links))
    render(site,reports,links)
    receipt = json.loads(Path('receipt.json').read_bytes())
    receipt['hashes'] = {str(f.relative_to(site)):hashlib.sha256(f.read_bytes()).hexdigest()
                         for f in site.rglob('*') if f.is_file()}
    with open(os.environ['GITHUB_OUTPUT'],'a') as out:
        print('receipt='+json.dumps(receipt),file=out)

if __name__=='__main__':
    (prepare if sys.argv[1]=='prepare' else finish)(json.loads((site/'reports.json').read_bytes()))
