from collections import Counter
import json, re, sys
from pathlib import Path
from model import PARTS, identify, snapshot
from seal import read

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'quality'))
import plan
from compare import compare as compare_items

def collect(run, download, names):
    number = run['id']
    groups = {'target': {}, 'base': {}}
    meta = None
    for rev in groups:
        for part in PARTS:
            name = f'pages-{rev}-{part}-1'
            if name not in names:
                continue
            data = read(download(number, name)/'evidence.idx', number, name)
            info = json.loads(data['meta.json'])
            if (info['GITHUB_RUN_ID'] != str(number) or info['REVISION'] != rev or info['PART'] != part
                or info['HEAD_SHA'] != info['TARGET' if rev == 'target' else 'BASE_SHA']
                or not re.fullmatch('[0-9a-f]{40}', info['TARGET'])
                or not re.fullmatch('[0-9a-f]{40}|', info['BASE_SHA'])
                or not re.fullmatch('[0-9a-f]{64}', info['RULES'])
                or meta and any(info[k]!=meta[k] for k in ('TARGET','BASE_SHA','RULES'))):
                raise ValueError('Mismatched quality input')
            meta = info
            groups[rev][part] = data
    if not meta:
        raise ValueError('Missing quality evidence')
    now = snapshot(groups['target'])
    sha, base, version = meta['TARGET'], meta['BASE_SHA'], meta['RULES']
    saved = plan.previous()
    prior = None
    if groups['base']:
        prior = snapshot(groups['base'])
    elif base == sha:
        prior = now
    elif base and saved.get('sha') == base and saved.get('version') == version:
        prior = saved.get('snapshot')
    if (now['issues'] or run['conclusion'] != 'success' or (base and not prior)
        or prior and (prior.get('issues') or any(prior[k]!=now[k] for k in ('sdk','node')))):
        return dict(complete=False, sha=sha)
    current = now['items']
    identify(current, {})
    old = [dict(i) for i in (prior or {}).get('items', [])]
    identify(old, now['renames'])
    removed = set((prior or {}).get('removed', []))
    rows = compare_items(current, old, set(now['files'])|set(now['renames']), removed, bool(prior))
    if run['event']=='schedule' and number > int(saved.get('run',0)):
        removed.update(i['key'] for i in rows if i['state']=='已恢复')
        removed.difference_update(i['key'] for i in current)
        private = {k:now[k] for k in ('items','node','sdk','stats')}
        private['removed'] = sorted(removed)
        plan.save(dict(sha=sha, version=version, complete=True, run=number, snapshot=private))
    return dict(complete=True, sha=sha, base=base, version=version, comparable=bool(prior),
                stats=now['stats']['全部'], files=len(now['files']), total=len(current),
                changes=Counter(i['state'] for i in rows), rules=Counter(i['rule'] for i in current),
                new=Counter(i['rule'] for i in rows if i['state']=='新增'))
