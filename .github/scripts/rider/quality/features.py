import hashlib, json, re, sys
from pathlib import Path

root=Path(sys.argv[1])
def signature(lines):
    return hashlib.sha256(re.sub(r"\s+","",''.join(lines)).encode()).hexdigest()[:24]

if sys.argv[-1]=="clones":
    path=root/"jscpd-report.json"
    data=json.loads(path.read_bytes())
    for pair in data["duplicates"]:
        for k in ("firstFile","secondFile"):
            side=pair[k]
            side["feature"]=signature(Path(side["name"]).read_text(errors="replace").splitlines()[side["start"]-1:side["end"]])
        pair.pop("fragment",None)
    path.write_text(json.dumps(data))
else:
    files={}
    import urllib.parse
    for sarif in root.glob("*.sarif"):
        for issue in json.loads(sarif.read_bytes())["runs"][0]["results"]:
            if issue.get("locations"):
                loc=issue["locations"][0]["physicalLocation"]
                p=urllib.parse.unquote(loc["artifactLocation"]["uri"]).split("/source/")[-1]
                if p.startswith("src/") and Path(p).is_file():
                    files.setdefault(p,set()).add(loc["region"]["startLine"])
    if (root/"lint.jsonl").exists():
        for p,rows,_ in map(json.loads,open(root/"lint.jsonl")):
            files[p]={r[1] for r in rows if r[1]}
    features={}
    for p,nums in files.items():
        lines=Path(p).read_text(errors="replace").splitlines()
        features[p]={i:signature(lines[i-1:i]) for i in nums}
    (root/"features.json").write_text(json.dumps(features))
