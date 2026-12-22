import base64, datetime, hashlib, hmac, json, os, sys, subprocess, time
from pathlib import Path
from urllib import request, parse, error
from plan import PARTS, REPO, save, previous

env=os.environ
api=f"repos/{REPO}/actions"
def get(path):
    return json.loads(subprocess.check_output(["gh","api",api+"/"+path]))

class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self,*args):
        return None

opener=request.build_opener(NoRedirect)

def deliver():
    event=json.loads(Path(env["GITHUB_EVENT_PATH"]).read_bytes())
    automatic=env["GITHUB_EVENT_NAME"]=="workflow_run"
    number=int(event["workflow_run"]["id"] if automatic else event["inputs"]["run_id"])
    run=get(f"runs/{number}")
    if (run["path"]!=".github/workflows/rider-quality.yml" or run["head_branch"]!="main"
        or run["head_repository"]["full_name"]!=REPO or run["status"]!="completed"
        or run["event"] not in ("schedule","workflow_dispatch")):
        raise ValueError("Invalid source workflow")
    attempt=int(run["run_attempt"])
    if run["conclusion"]=="cancelled":
        return
    jobs=get(f"runs/{number}/attempts/{attempt}/jobs?per_page=100")["jobs"]
    allowed={v+"-"+p for v in ("base","target") for p in PARTS}
    status={j["name"]:j["conclusion"] for j in jobs if j["name"] in allowed}
    if not status and run["conclusion"]=="success":
        print("Unchanged, no delivery.")
        return
    if not status:
        raise RuntimeError("No scan evidence")
    print("Resolving encrypted artifacts",flush=True)
    links={}
    for item in get(f"runs/{number}/artifacts?per_page=100")["artifacts"]:
        name=item["name"].removeprefix("quality-").removesuffix(f"-{attempt}")
        if name not in status or item["name"]!=f"quality-{name}-{attempt}" or item["expired"]:
            continue
        req=request.Request(f"https://api.github.com/{api}/artifacts/{int(item['id'])}/zip",
                            headers={"Authorization":"Bearer "+env["GH_TOKEN"]})
        try:
            opener.open(req,timeout=15).close()
        except error.HTTPError as ex:
            if ex.code!=302:raise
            links[name]=ex.headers["Location"]
    print("Requesting OIDC for",len(links),"artifacts",flush=True)
    req=request.Request(env["ACTIONS_ID_TOKEN_REQUEST_URL"]+"&audience=rider-reports",
                        headers={"Authorization":"Bearer "+env["ACTIONS_ID_TOKEN_REQUEST_TOKEN"]})
    with request.urlopen(req,timeout=10) as response:
        token=json.load(response)["value"]
    identity=dict(kind="quality",run=number,attempt=attempt)
    payload=dict(identity,links=links,jobs=status,trigger=run["event"],start=run["run_started_at"],end=run["updated_at"])
    print("Submitting to report gateway",flush=True)
    for i in range(80):
        req=request.Request("https://reports.dev.52abp.com/_publish",data=json.dumps(payload).encode(),
                    headers={"Authorization":"Bearer "+token,"Content-Type":"application/json"})
        try:
            with opener.open(req,timeout=45) as response:
                if response.status==200:
                    result=json.load(response)
                    break
                if response.status!=202:raise ValueError("Invalid receipt")
        except error.HTTPError as ex:
            print("Gateway response",ex.code,"initial" if "links" in payload else "poll",
                  "server",ex.headers.get("Server","unknown")[:35],flush=True)
            if ex.code not in (404,502,503,504) or i>=15:
                raise
            time.sleep(4)
            continue
        except (error.URLError,TimeoutError,ConnectionError) as ex:
            print("Gateway connection",type(getattr(ex,"reason",ex)).__name__,flush=True)
            if i>=12:raise
            time.sleep(4)
            continue
        if i==0:print("Accepted for generation",flush=True)
        payload=identity
        time.sleep(2)
    else:
        raise TimeoutError("Report delivery timeout")
    print("Published",number,"complete",result["complete"],"findings",result["total"])
    if run["event"]=="schedule" and attempt==1 and len(status)==len(PARTS):
        old=previous()
        if not old or int(old["run"])<number:
            save({k:result[k] for k in ("run","sha","version","complete")})
        if automatic and env["GITHUB_RUN_ATTEMPT"]=="1":
            Path("summary.json").write_text(json.dumps(result))

def send():
    r=json.loads(Path("summary.json").read_bytes())
    title="Rider 代码质量 · "+("检查完成" if r["complete"] else "检查不完整")
    lines=["### "+title,f"dev-1021 · {r['sha'][:10]} · {r['seconds']//60} 分 {r['seconds']%60} 秒"]
    if r["comparable"]:
        lines.append(" · ".join(k+" "+str(r["changes"].get(k,0)) for k in ("新增","复发","已恢复","持续")))
    else:
        lines.append("本次发现 "+str(r["total"])+" 项，暂无完整可比数据")
    if r["issues"]: lines.append("待复核："+"、".join(r["issues"]))
    lines.append(f"[质量报告]({r['url']}) ｜ [源码提交](https://github.com/ltm0203/Knight-boss/commit/{r['sha']}) ｜ [CI 运行](https://github.com/{REPO}/actions/runs/{r['run']})")
    stamp=str(int(time.time()*1000))
    secret=env["NOTIFY_SECRET"]
    sign=hmac.digest(secret.encode(),(stamp+"\n"+secret).encode(),hashlib.sha256)
    url=env["NOTIFY_WEBHOOK"]+"&"+parse.urlencode(dict(timestamp=stamp,sign=base64.b64encode(sign)))
    if not url.startswith("https://oapi.dingtalk.com/robot/send?"):raise ValueError("Unexpected endpoint")
    body=dict(msgtype="markdown",markdown=dict(title=title,text="\n\n".join(lines)))
    req=request.Request(url,data=json.dumps(body).encode(),headers={"Content-Type":"application/json"})
    with opener.open(req,timeout=15) as response:
        if json.load(response).get("errcode")!=0:raise ValueError("Notification rejected")
    print("Scheduled quality summary accepted")

if __name__=="__main__":
    try:
        send() if sys.argv[1:]==["send"] else deliver()
    except Exception as exc:
        sys.exit("Quality delivery failed: "+type(exc).__name__+" "+str(getattr(exc,"code","")))
