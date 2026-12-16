import base64
import hmac
import json
import os
import re
import time
from urllib.request import Request, urlopen

repo = "ltm0203/Knight-boss"
ref = "refs/heads/dev-1021"
groups = ["backend-core", "backend-integration", "backend-personnel", "backend-business", "backend-other"]
jobs = groups + ["frontend", "integration", "playwright"]


def validate(data, secret, head):
    fields = "protocol source_repository source_ref source_sha scope issued_at request_id".split()
    if set(data) != set(fields + ["signature"]) or not all(isinstance(v, str) for v in data.values()):
        raise ValueError("Invalid request")
    if (not secret or data["protocol"] != "rider-nightly/v1" or data["source_repository"] != repo
            or data["source_ref"] != ref or data["source_sha"] != head
            or not re.fullmatch(r"\d+-\d+", data["request_id"])
            or not re.fullmatch(r"\d{10}", data["issued_at"])
            or abs(time.time() - int(data["issued_at"])) > 600):
        raise ValueError("Unexpected or expired request")
    body = "".join(data[key] + "\n" for key in fields)
    expected = base64.b64encode(hmac.digest(secret.encode(), body.encode(), "sha256")).decode()
    if not hmac.compare_digest(expected, data["signature"]):
        raise ValueError("Invalid signature")
    return data["scope"]


if __name__ == "__main__":
    with open(os.environ["GITHUB_EVENT_PATH"]) as stream:
        event = json.load(stream)
    request = Request(f"https://api.github.com/repos/{repo}/git/ref/heads/dev-1021",
                      headers={"Authorization": "Bearer " + os.environ["SOURCE_TOKEN"]})
    with urlopen(request, timeout=30) as response:
        sha = json.load(response)["object"]["sha"]
    scope = (validate(event["client_payload"], os.environ["SIGNING_KEY"], sha)
             if os.environ["GITHUB_EVENT_NAME"] == "repository_dispatch"
             else (event.get("inputs") or {}).get("scope", "all"))
    if scope not in jobs + ["all", "backend"] or not re.fullmatch("[0-9a-f]{40}", sha):
        raise ValueError("Invalid scope or revision")
    skip = False
    if os.environ["GITHUB_EVENT_NAME"] == "schedule":
        from history import derive, previous
        import subprocess
        try:
            last = previous(derive(), os.environ["GITHUB_RUN_ID"])
            skip = bool(last and last.get("sha") == sha)
            if skip:
                print("Same revision as the last complete regression. Skipping tests and notification.")
        except subprocess.CalledProcessError:
            print("::warning::No accessible comparison evidence. Running all suites.")
    with open(os.environ["GITHUB_OUTPUT"], "a") as out:
        print("skip=" + str(skip).lower(), file=out)
        print("sha=" + sha, file=out)
        print("jobs=" + json.dumps(jobs if scope == "all" else groups if scope == "backend" else [scope]), file=out)
