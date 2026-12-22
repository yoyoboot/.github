import collections, hashlib, json, re
from urllib.parse import unquote

PARTS={'backend','syntax','frontend','clones'}
RULES={'CA1502':'圈复杂度','complexity':'圈复杂度','sonarjs/cognitive-complexity':'认知复杂度',
       'CA1031':'宽泛捕获','IDE0051':'未使用成员','IDE0052':'未读成员','IDE0060':'未用参数',
       'CS0169':'未使用字段','CS0414':'未读字段','CS4014':'未等待任务','CS0162':'不可达',
       'method-lines':'超长方法','max-lines-per-function':'超长方法','class-methods':'类方法数',
       'empty-catch':'空 catch','catch-exit':'捕获后直接退出','no-empty':'空代码块',
       'max-depth':'嵌套深度','@typescript-eslint/no-unused-vars':'未用变量','vue/no-unused-vars':'模板未用变量',
       'sonarjs/no-identical-functions':'相同函数','sonarjs/no-duplicated-branches':'重复分支',
       'no-unreachable':'不可达','no-duplicate-imports':'重复导入','file-lines':'超长文件','clone':'重复代码',
       'MA0049':'类型命名','MA0037':'空语句','MA0039':'分析器提示'}

def module(p):
    return 'Vue' if p.startswith('src/vue/') else '.NET'

def snapshot(parts):
    paths={}
    for part in parts.values():
        if 'paths.json' in part:paths.update(json.loads(part['paths.json']))
    gaps=[p for p in sorted(PARTS) if 'done' not in parts.get(p,{})]
    syn=parts.get('syntax',{})
    be=parts.get('backend',{})
    fe=parts.get('frontend',{})
    cl=parts.get('clones',{})
    cov=json.loads(cl.get('coverage.json',b'{}'))
    effective=cov.pop('marks',{})
    dto={p for p in paths if re.search(r'/(dtos?|entities)/|(?:Dto|Entity)\.\w+$',p,re.I)}
    hunks=collections.defaultdict(set)
    renames={}
    p=old=''
    for line in cl.get('ranges',b'').decode().splitlines():
        if line.startswith('rename from '):old=line[12:]
        if line.startswith('rename to '):renames[old]=line[10:]
        if line.startswith('+++ b/'):p=line[6:]
        match=re.match(r'@@ -[\d,]+ \+(\d+)(?:,(\d+))? @@',line)
        if match and p in paths:
            a=int(match[1]);hunks[p].update(range(a,a+int(match[2] or 1)))
    items=[]
    def add(rule,p,a,b,value=0,symbol='',feature='',other='',lo=0,hi=0):
        if p not in paths:return
        files=[p,other] if other else [p]
        items.append(dict(rule=rule,label=RULES[rule],files=files,start=a,end=b,lo=lo,hi=hi,value=value,
                          symbol=symbol[:140],feature=feature,module=module(p),dto=any(x in dto for x in files)))
    methods={}
    for row in map(json.loads,syn.get('syntax.jsonl',b'').splitlines()):
        p=row['file'];effective[p]=row['effective'];methods[p]=row['methods']
        for f in row['findings']:
            a,b=f['start'],f['end']
            method=next((m for m in methods[p] if m['start']<=a<=m['end']),{})
            add(f['rule'],p,a,b,f['value'],method.get('symbol',f['symbol']))
    features=json.loads(be.get('features.json',b'{}'))
    projects=0
    for name,data in be.items():
        if not name.endswith('.sarif'):continue
        projects+=1
        for issue in json.loads(data)['runs'][0]['results']:
            rule=issue['ruleId']
            if rule not in RULES or not issue.get('locations'):continue
            loc=issue['locations'][0]['physicalLocation']
            p=unquote(loc['artifactLocation']['uri']).split('/source/')[-1]
            a=loc['region']['startLine']
            m=next((m for m in methods.get(p,[]) if m['start']<=a<=m['end']),{})
            value=re.search(r"complexity of '(\d+)'",issue['message']['text'])
            add(rule,p,a,loc['region'].get('endLine',a),int(value[1]) if value else 0,m.get('symbol',''),
                '' if rule=='CA1502' and m else features.get(p,{}).get(str(a),''))
    features=json.loads(fe.get('features.json',b'{}'))
    failures=[]
    linted=set()
    for p,rows,tsx in map(json.loads,fe.get('lint.jsonl',b'').splitlines()):
        linted.add(p)
        for rule,a,b,msg in rows:
            if rule is None:failures.append(p)
            elif rule in RULES:
                n=re.search(r'(?:complexity of |Complexity from |\(|depth of )(\d+)',msg)
                symbol=re.search(r"^(?:Method|Function|Arrow function) '([\w.$]+)'",msg)
                add(rule,p,a,b or a,int(n[1]) if n else 0,symbol[1] if symbol else '',
                    '' if symbol and rule in ('complexity','max-lines-per-function') else features.get(p,{}).get(str(a),''))
    if failures:gaps.append('前端解析 '+str(len(failures)))
    if not paths or set(paths)!=set(effective):gaps.append('有效行覆盖')
    if linted!={p for p in paths if p.startswith('src/vue/')}:gaps.append('ESLint 覆盖')
    if projects==0:gaps.append('编译分析未取得')
    dupe=collections.defaultdict(set)
    for pair in json.loads(cl.get('jscpd-report.json',b'{}')).get('duplicates',[]):
        x,y=pair['firstFile'],pair['secondFile']
        if any(z['name'] not in paths for z in [x,y]):
            gaps.append('重复范围');continue
        if not any(z['name'] in dto for z in [x,y]):
            for side in [x,y]:dupe[side['name']].update(range(side['start'],side['end']+1))
        add('clone',x['name'],x['start'],x['end'],pair['lines'],'',':'.join(sorted([x['feature'],y['feature']])),y['name'],y['start'],y['end'])
        items[-1]['hit']=len({(z['name'],i) for z in (x,y) for i in hunks.get(z['name'],set()) if z['start']<=i<=z['end'] and i in effective.get(z['name'],[])})
    stats=collections.defaultdict(collections.Counter)
    for p,length in paths.items():
        if length>1000:add('file-lines',p,1,length,length)
        lines=set(effective.get(p,[]));new=lines & hunks.get(p,set());hits=dupe.get(p,set())
        if p in dto:continue
        for k in ['全部',module(p)]:
            stats[k].update(lines=len(lines),added=len(new),duplicates=len(lines&hits),hits=len(new&hits))
    return dict(items=items,files=list(paths),stats=stats,issues=sorted(set(gaps)),renames=renames,
                failures=failures,coverage=cov,projects=projects,sdk=be.get('sdk',b'').decode().strip(),
                node=fe.get('node',b'').decode().strip(),dto=len(dto))

def identify(items,mapping):
    for item in items:
        files=sorted(mapping.get(f,f) for f in item['files'])
        item['key']=hashlib.sha256(json.dumps([item['rule'],files,item['symbol'],item['feature']]).encode()).hexdigest()
