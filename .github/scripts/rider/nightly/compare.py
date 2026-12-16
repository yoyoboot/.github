"""Compare complete runs locally. Skips and missing rows retain the last known outcome."""
import json
from collections import Counter

SCOPES = {
    "backend-core": {"Rider.Unit.Tests", "Rider.Domain.Tests", "Rider.Connectors.Tests"},
    "backend-integration": {"Rider.DataExporting.Tests", "Rider.Integration.Tests"},
    "backend-personnel": {"Rider.Tests"}, "backend-business": {"Rider.Tests"},
    "backend-other": {"Rider.Tests"}, "frontend": {"vue"}, "integration": {"postgres"},
    "playwright": set(),
}


def identity(scope, name):
    # Keep previously observed identities across the 2026-12 fixture split.
    if scope == "Rider.Domain.Tests" and ".SalaryRuleExecutionSelectionTests.Execution_selection_" in name:
        scope = "Rider.Tests"
        name = name.replace(".SalaryRuleExecutionSelectionTests.", ".SalaryRuleJobConflictTests.")
    if scope == "Rider.Tests":
        name = name.replace(".KnightAliOssOrganizationGrantTests.", ".KnightAliOssOrganizationPersonnelIntegrationTests.")
    return scope, name


def collect(logs, outcomes):
    issues, rows, shas, owners = [], {}, set(), {}
    for job, expected in SCOPES.items():
        if job not in logs:
            issues.append(f"{job} 缺少附件")
            continue
        reports = [json.loads(line.removeprefix("@@RIDER_CASES@@")) for line in logs[job].splitlines()
                   if line.startswith("@@RIDER_CASES@@")]
        if Counter(r["scope"] for r in reports) != Counter(expected):
            issues.append(f"{job} 工程不完整")
        if outcomes.get(job) not in ("success", "failure"):
            issues.append(f"{job} 已中断")
        if outcomes.get(job) == "failure" and not any(r["failed"] for r in reports):
            issues.append(f"{job} 存在测试断言以外的失败")
        for report in reports:
            shas.add(report["sha"])
            if report.get("fileGaps"):
                issues.append("Vue 未发现或重复分配文件 " + ", ".join(report["fileGaps"]))
            states = Counter(row[1] for row in report["cases"])
            if (report["status"] == "incomplete" or report.get("missingRequired") or not states["passed"]
                    or any(states[s] != report[s] for s in ("passed", "failed", "skipped"))):
                issues.append(f"{job} 结果不完整")
            seen = Counter()
            for name, state, seconds in report["cases"]:
                base = " / ".join(identity(report["scope"], name))
                if owners.setdefault(base, job) != job:
                    issues.append(f"跨组重复 {base}")
                seen[base] += 1
                key = base if seen[base] == 1 else f"{base} #{seen[base]}"
                rows[key] = [state, seconds, job]
    if len(shas) != 1 or None in shas:
        issues.append("提交不唯一或缺失")
    return dict(sha=next(iter(shas), None), issues=issues, rows=rows, jobs=outcomes)


def compare(history, current):
    last, failed = {}, set()
    for previous in history:
        for key, (state, *_) in previous["rows"].items():
            if state == "failed":
                failed.add(key)
            if state != "skipped":
                last[key] = state
    prior = history[-1]["rows"] if history else {}
    delta = {}
    for key, (state, *_) in current["rows"].items():
        if state == "skipped":
            change = "持续跳过" if prior.get(key, [None])[0] == "skipped" else "新增跳过"
        elif state == "failed":
            change = ("持续失败" if last.get(key) == "failed" else "复发" if key in failed
                      else "新增失败" if key in last else "首次发现失败")
        elif last.get(key) == "failed":
            change = "恢复" if not current["issues"] else "待完整复验"
        elif key not in prior:
            change = "新增通过" if history else "首次通过"
        else:
            continue
        delta[key] = change
    for key in prior.keys() - current["rows"].keys():
        delta[key] = "缺失"
    return delta
