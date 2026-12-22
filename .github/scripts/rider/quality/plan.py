"""Immutable quality plan. Only an authenticated full scheduled receipt permits skipping."""
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
from urllib.request import Request, urlopen
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

env = os.environ
PARTS = ["backend", "syntax", "frontend", "clones"]
DOMAIN = b"rider-quality-schedule-v1"
REPO = "yoyoboot/.github"


def cipher():
    secret = env["SIGNING_KEY"]
    if not secret:
        raise ValueError("Missing key")
    return AESGCM(hmac.digest(secret.encode(), DOMAIN, "sha256"))


def save(value):
    nonce = os.urandom(12)
    Path("quality.idx").write_bytes(nonce+cipher().encrypt(nonce,json.dumps(value).encode(),DOMAIN))


def previous():
    records = json.loads(subprocess.check_output(["gh","api",
        f"repos/{REPO}/actions/artifacts?name=quality-index&per_page=30"]))["artifacts"]
    for artifact in sorted(records,key=lambda x:x["id"],reverse=True):
        if artifact["expired"]:
            continue
        with tempfile.TemporaryDirectory() as folder:
            subprocess.run(["gh","run","download",str(artifact["workflow_run"]["id"]),"-R",REPO,
                            "-n","quality-index","-D",folder],check=True)
            raw=Path(folder,"quality.idx").read_bytes()
            return json.loads(cipher().decrypt(raw[:12],raw[12:],DOMAIN))
    return {}


def source(path):
    request=Request("https://api.github.com/repos/ltm0203/Knight-boss/"+path,
                    headers={"Authorization":"Bearer "+env["SOURCE_TOKEN"]})
    with urlopen(request,timeout=30) as response:
        return json.load(response)


def check_base(base,head):
    if not re.fullmatch("[0-9a-f]{40}",base):
        raise ValueError("Expected a full SHA")
    if source(f"compare/{base}...{head}?per_page=1")["status"] not in ("identical","ahead"):
        raise ValueError("Comparison must be an ancestor of dev-1021")


def plan():
    event=json.loads(Path(env["GITHUB_EVENT_PATH"]).read_text())
    inputs=event.get("inputs") or {}
    scope=inputs.get("scope","all")
    if set(inputs)-{"scope","base"} or scope not in PARTS+["all"]:
        raise ValueError("Invalid scan request")
    head=source("git/ref/heads/dev-1021")["object"]["sha"]
    root=Path(__file__).parent
    fingerprint=hashlib.sha256()
    for p in sorted(root.glob("*")):
        if p.is_file() and p.name!="notify.py":
            fingerprint.update(p.read_bytes())
    version=fingerprint.hexdigest()
    last=previous()
    same=last.get("version")==version
    manual=env["GITHUB_EVENT_NAME"]=="workflow_dispatch"
    base=inputs.get("base") or (last.get("sha","") if same and last.get("complete") else "")
    if base:
        check_base(base,head)
    reason="explicit" if inputs.get("base") else "scheduled" if base else "changed" if last and not same else "incomplete" if last else "first"
    skip=not manual and same and last.get("complete") and last.get("sha")==head
    tasks=PARTS if scope=="all" else [scope]
    matrix=[{"part":part,"revision":rev} for rev in (["target","base"] if base and manual and base!=head else ["target"]) for part in tasks]
    with open(env["GITHUB_OUTPUT"],"a") as out:
        for k,v in dict(head=head,base=base,reason=reason,version=version,skip=str(bool(skip)).lower(),
                        matrix=json.dumps(matrix)).items():
            print(f"{k}={v}",file=out)


if __name__=="__main__":
    plan()
