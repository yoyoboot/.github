from collections import Counter

def fraction(hit,lines):
    return len(set(hit)&set(lines)),len(set(lines))

def compare(current,prior,files,removed,complete):
    old=Counter(r["key"] for r in prior)
    fresh=Counter(r["key"] for r in current)
    before={r["key"]:r for r in prior}
    result=[]
    for item in current:
        r=dict(item)
        k=r["key"]
        if not complete:
            r["state"]="未判定"
        elif old[k]>1 or fresh[k]>1:
            r["state"]="待核对"
        elif k in before:
            r["state"]="持续"
            r["before"]=before[k]["value"]
        else:
            r["state"]="复发" if k in removed else "新增"
        result.append(r)
    for k,r in before.items():
        if k not in fresh:
            verified=complete and old[k]==1 and all(p in files for p in r["files"])
            result.append(dict(r,state="已恢复" if verified else "未判定",historic=True))
    return result
