from pathlib import Path
import json, os, shutil
env=os.environ
data={k:env[k] for k in ("GITHUB_RUN_ID","GITHUB_RUN_ATTEMPT","GITHUB_EVENT_NAME","PART","REVISION","TARGET","HEAD_SHA","BASE_SHA","RULES","REASON")}
Path("evidence/meta.json").write_text(json.dumps(data))
log=Path(env["RUNNER_TEMP"])/"private.log"
if log.exists() and not Path("evidence/done").exists():
    shutil.copyfile(log,"evidence/error.log")
