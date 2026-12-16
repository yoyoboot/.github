"""Compare anonymous case indices. No test names, arguments or diagnostics leave the private report."""
from collections import Counter
import hmac
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from compare import SCOPES, compare, identity

env = os.environ
INDEX = Path(env["RUNNER_TEMP"]) / "nightly-index-key"
AAD = b"rider-nightly-index-v1"


def derive():
    key = env["SIGNING_KEY"].encode()
    if not key:
        raise ValueError("Missing index key")
    return hmac.digest(key, AAD, "sha256")


def seal(path, value, key):
    nonce = os.urandom(12)
    path.write_bytes(nonce + AESGCM(key).encrypt(nonce, json.dumps(value).encode(), AAD))


def read(path, key):
    data = path.read_bytes()
    return json.loads(AESGCM(key).decrypt(data[:12], data[12:], AAD))


def index():
    key = INDEX.read_bytes()
    job = env["SCOPE"]
    reports = [json.loads(f.read_bytes()) for f in Path("source/src/output/nightly").glob("*.json")]
    if Counter(r["scope"] for r in reports) != Counter(SCOPES[job]):
        raise ValueError("Incomplete reports")
    rows = {}
    for report in reports:
        if report["status"] == "incomplete" or report.get("missingRequired") or report["sha"] != env["TARGET_SHA"]:
            raise ValueError("Incomplete or mismatched revision")
        counts = Counter(row[1] for row in report["cases"])
        if not counts["passed"] or any(counts[k] != report[k] for k in ("passed", "failed", "skipped")):
            raise ValueError("Inconsistent counters")
        seen = Counter()
        for name, state, _ in report["cases"]:
            seen[name] += 1
            case_id = json.dumps([*identity(report["scope"], name), seen[name]]).encode()
            digest = hmac.digest(key, b"case\0" + case_id, "sha256").hex()
            rows[digest] = [state]
    if env["OUTCOME"] != "success" and not any(v == ["failed"] for v in rows.values()):
        raise ValueError("Execution failed outside test assertions")
    seal(Path(job + ".idx"), dict(run=env["GITHUB_RUN_ID"], job=job, rows=rows), key)


def previous(key, before):
    # Only first attempts from this workflow may own a comparable baseline.
    api = 'repos/yoyoboot/.github/actions/artifacts?name=nightly-baseline&per_page=30'
    artifacts = json.loads(subprocess.check_output(["gh", "api", api]))["artifacts"]
    for item in sorted(artifacts, key=lambda a: a["workflow_run"]["id"], reverse=True):
        run = item["workflow_run"]["id"]
        if item["expired"] or run >= int(before):
            continue
        with tempfile.TemporaryDirectory() as dest:
            subprocess.run(["gh", "run", "download", str(run), "-R", "yoyoboot/.github",
                            "-n", "nightly-baseline", "-D", dest], check=True)
            last = read(Path(dest) / "baseline.idx", key)
            if last["run"] != str(run):
                raise ValueError("Mismatched baseline")
            return last


def aggregate():
    key = derive()
    rows = {}
    missing = [scope for scope in SCOPES if not (Path("indices") / (scope + ".idx")).is_file()]
    if missing:
        with open(env["GITHUB_STEP_SUMMARY"], "a") as out:
            print("未形成完整记录，缺少分组 " + ", ".join(missing), file=out)
        print("::warning::Partial results only. No full baseline.")
        return
    for scope in sorted(SCOPES):
        section = read(Path("indices") / (scope + ".idx"), key)
        if section["job"] != scope or section["run"] != env["GITHUB_RUN_ID"]:
            raise ValueError("Wrong scope or run")
        if rows.keys() & section["rows"].keys():
            raise ValueError("Duplicate cases in backend partitions")
        rows.update(section["rows"])
    old = previous(key, env["GITHUB_RUN_ID"])
    counts, changes, prior, past = statistics(rows, old)
    with open(env["GITHUB_STEP_SUMMARY"], "a") as out:
        print("## Rider · 每日质量变化", file=out)
        print("对照运行 " + (old["run"] if old else "暂无完整记录"), file=out)
        print("\n| 指标 | 数量 |\n|---|---:|", file=out)
        for label, value in (counts | changes).items():
            print(f"| {label} | {value} |", file=out)
    prior.update({k: v for k, v in rows.items() if v[0] != "skipped"})
    past.update(k for k, v in rows.items() if v[0] == "failed")
    seal(Path("baseline.idx"), dict(run=env["GITHUB_RUN_ID"], sha=env["TARGET_SHA"], rows=rows,
                                   last=prior, failed=sorted(past)), key)


def statistics(rows, old):
    current = dict(rows=rows, issues=[])
    prior = old["last"] if old else {}
    past = set(old["failed"]) if old else set()
    # Preserve unresolved failures through skips and removals.
    history = ([{"rows": dict.fromkeys(past, ["failed"])}, {"rows": prior}, {"rows": old["rows"]}]
               if old else [])
    changes = Counter(compare(history, current).values())
    counts = Counter(v[0] for v in rows.values())
    return counts, changes, prior, past


def card():
    event = json.loads(Path(env["GITHUB_EVENT_PATH"]).read_text())
    if env["GITHUB_EVENT_NAME"] == "workflow_dispatch":
        run_id = int(event["inputs"]["run_id"])
        run = json.loads(subprocess.check_output(["gh", "api", f"repos/yoyoboot/.github/actions/runs/{run_id}"]))
        if (run["path"] != ".github/workflows/rider-nightly.yml" or run["head_branch"] != "main"
                or run["status"] != "completed" or run["run_attempt"] != 1):
            raise ValueError("Expected a completed main regression")
    else:
        run = event["workflow_run"]
    number = int(run["id"])
    jobs = json.loads(subprocess.check_output(["gh", "api",
        f"repos/yoyoboot/.github/actions/runs/{number}/attempts/1/jobs?per_page=100"]))["jobs"]
    outcomes = {job["name"]: job["conclusion"] for job in jobs}
    full = all(f"test ({scope})" in outcomes for scope in SCOPES)
    if not full and (run["event"] != "schedule" or outcomes.get("plan") == "success" and not any(k.startswith("test (") for k in outcomes)):
        print("Partial run: no group notification.")
        return
    data = dict(run=number, result=run["conclusion"], start=run["run_started_at"], end=run["updated_at"])
    artifacts = json.loads(subprocess.check_output(["gh", "api",
        f"repos/yoyoboot/.github/actions/runs/{number}/artifacts?per_page=100"]))["artifacts"]
    if full and any(item["name"] == "nightly-baseline" for item in artifacts):
        key = derive()
        with tempfile.TemporaryDirectory() as dest:
            subprocess.run(["gh", "run", "download", str(number), "-R", "yoyoboot/.github",
                            "-n", "nightly-baseline", "-D", dest], check=True)
            baseline = read(Path(dest) / "baseline.idx", key)
        if baseline["run"] != str(number):
            raise ValueError("Wrong report")
        old = previous(key, number)
        counts, changes, _, _ = statistics(baseline["rows"], old)
        data.update(counts=counts, changes=changes, sha=baseline.get("sha"), previous=old["run"] if old else None)
    if full:
        try:
            data.update(publish(number, outcomes, artifacts))
        except Exception as exc:
            print(f"::warning::Report publication unavailable ({type(exc).__name__}).")
            data["publishFailed"] = True
    Path("nightly-card.json").write_text(json.dumps(data))


def publish(number, outcomes, artifacts):
    import urllib.request
    from urllib.error import HTTPError

    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args):
            return None

    opener = urllib.request.build_opener(NoRedirect)
    api = "https://api.github.com/repos/yoyoboot/.github/actions"
    links = {}
    for artifact in artifacts:
        scope = artifact["name"].removesuffix("-1")
        if scope not in SCOPES or artifact["name"] != scope + "-1":
            continue
        req = urllib.request.Request(f"{api}/artifacts/{int(artifact['id'])}/zip",
                                     headers={"Authorization": "Bearer " + env["GH_TOKEN"]})
        try:
            opener.open(req, timeout=15).close()
        except HTTPError as redirect:
            if redirect.code != 302:
                raise
            links[scope] = redirect.headers["Location"]
    token = urllib.request.Request(env["ACTIONS_ID_TOKEN_REQUEST_URL"] + "&audience=rider-reports",
        headers={"Authorization": "Bearer " + env["ACTIONS_ID_TOKEN_REQUEST_TOKEN"]})
    with urllib.request.urlopen(token, timeout=15) as response:
        jwt = json.load(response)["value"]
    payload = dict(run=number, links=links, jobs={k: outcomes[f"test ({k})"] for k in SCOPES})
    import time
    for _ in range(36):
        req = urllib.request.Request("https://reports.dev.52abp.com/_publish",
            data=json.dumps(payload).encode(), headers={"Authorization": "Bearer " + jwt,
                                                      "Content-Type": "application/json"})
        with opener.open(req, timeout=25) as response:
            if response.status == 200:
                return json.load(response)
            if response.status != 202:
                raise ValueError("Unexpected publication status")
        payload = dict(run=number)
        time.sleep(2)
    raise TimeoutError("Report generation did not finish")


if __name__ == "__main__":
    if sys.argv[1] == "prepare":
        INDEX.write_bytes(derive())
    elif sys.argv[1] == "index":
        index()
    elif sys.argv[1] == "aggregate":
        aggregate()
    elif sys.argv[1] == "card":
        card()
