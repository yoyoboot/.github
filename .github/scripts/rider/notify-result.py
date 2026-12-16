import base64
import datetime
import hashlib
import hmac
import json
import os
import re
import urllib.parse
import urllib.request
from pathlib import Path

env = os.environ
webhook = env.get('NOTIFY_WEBHOOK', '')
secret = env.get('NOTIFY_SECRET', '')
if not webhook or not secret:
    print('::notice::Rider notification skipped: configure the DingTalk webhook and signing secret.')
    raise SystemExit(0)

parsed = urllib.parse.urlsplit(webhook)
if parsed.scheme != 'https' or parsed.netloc != 'oapi.dingtalk.com' or parsed.path != '/robot/send':
    print('::warning::Rider notification webhook is not a supported DingTalk robot URL.')
    raise SystemExit(1)

def send(title, lines):
    now = datetime.datetime.now(datetime.timezone.utc)
    timestamp = str(int(now.timestamp() * 1000))
    signature = hmac.digest(secret.encode(), (timestamp + '\n' + secret).encode(), hashlib.sha256)
    suffix = urllib.parse.urlencode({'timestamp': timestamp, 'sign': base64.b64encode(signature).decode()})
    uri = parsed._replace(query=f'{parsed.query}&{suffix}', fragment='').geturl()
    payload = {'msgtype': 'markdown', 'markdown': {'title': title, 'text': '\n\n'.join(lines)}}
    request = urllib.request.Request(uri, data=json.dumps(payload, ensure_ascii=False).encode(),
                                     headers={'Content-Type': 'application/json'}, method='POST')
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            receipt = json.load(response)
        if receipt.get('errcode') != 0:
            raise ValueError('DingTalk rejected the message')
    except (OSError, ValueError, AttributeError):
        print('::warning::Rider DingTalk notification failed. The original workflow result is unchanged.')
        raise SystemExit(1)
    print('Rider DingTalk notification sent.')

beijing = datetime.timezone(datetime.timedelta(hours=8))
now = datetime.datetime.now(beijing)


def heading(title, label, stage):
    return [f'### {title} · Knight-boss', f'📍 {label}：{stage}',
            f'🕒 通知时间：{now:%Y-%m-%d %H:%M:%S}（北京时间）']


if env.get("NIGHTLY_CARD"):
    report = json.loads(Path(env["NIGHTLY_CARD"]).read_text())
    run = int(report["run"])
    start, end = (datetime.datetime.fromisoformat(report[field].replace("Z", "+00:00")).astimezone(beijing)
                  for field in ("start", "end"))
    minutes, seconds = divmod(int((end - start).total_seconds()), 60)
    status = "✅ 通过" if report["result"] == "success" else "❌ 需要关注"
    if "counts" not in report or report.get("issues"):
        status = "⚠️ 报告不完整"
    title = "Rider 每日回归 · " + status
    lines = [f"### {title}", f"dev-1021 · {start:%Y-%m-%d %H:%M} 北京时间 · {minutes} 分 {seconds} 秒"]
    if "counts" in report:
        counts, changes = report["counts"], report["changes"]
        lines.append(" · ".join(f"{label} **{counts.get(key, 0)}**" for key, label in
                                (("passed", "通过"), ("failed", "失败"), ("skipped", "跳过"))))
        if report.get("previous"):
            lines.append(f"对比 #{int(report['previous'])}")
            for group in (("新增失败", "首次发现失败", "复发"), ("持续失败", "恢复", "缺失")):
                lines.append(" · ".join(f"{key} {changes.get(key, 0)}" for key in group))
        elif not report.get("issues"):
            lines.append("首次完整基线")
    else:
        lines.append("本次未形成完整基线，请查看失败或中断的作业。")
    if report.get("issues"):
        lines.append("未完成分组：" + "、".join(report["issues"]))
    if report.get("publishFailed"):
        lines.append("HTML 发布未完成，请查看 CI 运行。")
    links = []
    if report.get("url"):
        links.append(f"[查看测试报告]({report['url']})")
    if report.get("sha"):
        links.append(f"[查看提交 {report['sha'][:10]}](https://github.com/ltm0203/Knight-boss/commit/{report['sha']})")
    links.append(f"[CI 运行 #{run}](https://github.com/yoyoboot/.github/actions/runs/{run})")
    lines.append(" ｜ ".join(links))
    send(title, lines)
    if report.get("publishFailed"):
        raise SystemExit(1)
    raise SystemExit(0)

if 'CD_RESULT' in env:
    status = env['CD_RESULT']
    ok = status == 'success'
    icon, result = {'success': ('✅', '成功'), 'failure': ('❌', '失败'),
                    'cancelled': ('⏹️', '取消'), 'timed_out': ('❌', '超时')}[status]
    preview = '【历史预览】' if env['CD_PREVIEW'] == '1' else ''
    title = f'{preview}{icon} Rider 171 测试部署{result}'
    phases = {'runner': ('Runner 接入与授权', '暂无'),
              'preflight': ('环境预检', 'Runner 接入与授权'),
              'release': ('镜像拉取、迁移与服务启动', '环境预检'),
              'health': ('健康检查', '环境预检、发布脚本')}
    stage, done = phases[env['CD_PHASE']]
    lines = heading(title, '部署阶段', '健康检查通过' if ok else stage)
    mode = '手动部署' if env['CD_EVENT'] == 'workflow_dispatch' else '自动部署'
    lines += ['📦 分支：main', f"👤 触发人：{env['CD_ACTOR']} · {mode}"]
    start, end = int(env['CD_START']), int(env['CD_END'])
    if end >= start > 0:
        first, last = (datetime.datetime.fromtimestamp(t, beijing) for t in (start, end))
        minutes, seconds = divmod(end - start, 60)
        lines.append(f'⏱️ 部署时间：{first:%Y-%m-%d %H:%M:%S} → {last:%Y-%m-%d %H:%M:%S}（耗时 **{minutes} 分 {seconds} 秒**）')
    if ok:
        lines += ['**部署结果**', '✅ 数据库迁移完成', '✅ 后端 API 正常', '✅ 管理端 Vue 正常',
                  '✅ 移动端 UniApp 正常', '✅ 风神同步 Job 正常', '✅ 网关健康检查通过',
                  '[进入测试环境](https://rider-dev.dev.52abp.com/)']
    else:
        lines.append(f'已确认完成：{done}。请查看部署日志核实现场。')
    lines.append(f'[查看部署日志](https://github.com/ltm0203/Knight-boss/actions/runs/{int(env["CD_RUN"])})')
    send(title, lines)
    raise SystemExit(0)

repo, run_id = env['GITHUB_REPOSITORY'], env['GITHUB_RUN_ID']
run_url = f"{env['GITHUB_SERVER_URL']}/{repo}/actions/runs/{run_id}"
publish = env['BUILD_MODE'] == 'publish'
release_branch = env['SOURCE_REF'].removeprefix('refs/heads/')
deployment = {'main-lrs-prod': '生产环境', 'hotfix/lrs-prod-oa': '170 热修环境'}.get(release_branch, '171')
build_result = env['BUILD_RESULT']
publish_result = env.get('PUBLISH_RESULT')
no_changes = env.get('SELECTED_IMAGES') == '[]'
success = no_changes or (build_result == 'success' and (not publish or publish_result == 'success'))
superseded = publish and success and env.get('CURRENT_SOURCE') == 'false'
updated = env.get('UPDATED_TAGS', '').split()
all_images = list(json.loads(Path(__file__).with_name('images.json').read_text(encoding='utf-8')))
selected = json.loads(env['SELECTED_IMAGES']) if env.get('SELECTED_IMAGES') else all_images
image_total = len(selected)

failures = []
upload_timeouts = 0
build_steps = []
image_jobs = {}
jobs_url = f"{env['GITHUB_API_URL']}/repos/{repo}/actions/runs/{run_id}/jobs?filter=latest&per_page=30"
try:
    request = urllib.request.Request(jobs_url, headers={'Authorization': 'Bearer ' + env['ACTIONS_TOKEN']})
    with urllib.request.urlopen(request, timeout=10) as response:
        jobs = json.load(response)['jobs']
    for job in jobs:
        name = job['name']
        if name.startswith('build-images ('):
            service = name.removeprefix('build-images (').rstrip(')').split(',', 1)[0]
            steps = {step['name']: step for step in job.get('steps', [])}
            image_jobs[service] = steps
            build_step = steps.get('Compile and build image', {})
            if build_step.get('conclusion') != 'skipped' and build_step.get('started_at'):
                build_steps.append(build_step)
        if job['conclusion'] in ('success', 'skipped', None):
            continue
        if name.startswith('build-images ('):
            built = build_step.get('conclusion') == 'success'
            phase = '版本镜像上传' if publish and built else '镜像构建'
            timed_out = phase == '版本镜像上传' and steps.get('Version image upload timed out', {}).get('conclusion') == 'success'
            upload_timeouts += int(timed_out)
            outcome = '超时' if timed_out else '失败'
            login_failed = steps.get('Log in for version upload', {}).get('conclusion') == 'failure'
            item = f'{service} 镜像仓库登录失败（最多3次尝试）' if login_failed else f'{service} {phase}{outcome}'
            failures.append((item, phase, job['html_url']))
        elif name == 'publish-images':
            failed_tag = env.get('FAILED_TAG')
            item = f'`{failed_tag}` 更新失败' if failed_tag else '固定标签发布失败'
            if any(step['name'] == 'Log in for fixed tag publication' and step['conclusion'] == 'failure' for step in job.get('steps', [])):
                item = '固定标签发布前镜像仓库登录失败（最多3次尝试）'
            failures.append((item, '固定标签发布', job['html_url']))
except (OSError, ValueError, KeyError):
    print('::warning::Unable to read Rider job details; sending overall result.')

if no_changes:
    title = 'Rider 无应用镜像变化'
    stage = '按影响范围检查'
    detail = '已有成功候选的组件输入未变化，本次不构建或发布应用镜像。'
elif superseded:
    title = '⏭️ Rider 固定标签更新已跳过'
    stage = '固定标签发布'
    detail = f'进入发布阶段时，{release_branch} 已有更新提交。本次版本镜像保留，固定标签未更新。'
elif success:
    title = '✅ Rider 镜像发布成功' if publish else '✅ Rider 构建验证通过'
    stage = '固定标签发布' if publish else '分支验证'
    detail = '分支验证完成，镜像留在构建 runner。'
    if publish:
        detail = '171 测试镜像已就绪。' if release_branch == 'main' else f'{deployment} 等待手动部署。'
    if publish and image_total < len(all_images):
        detail += ' 未变化组件复用原有效镜像。'
elif publish and build_result == 'success':
    title = '❌ Rider 固定标签发布失败'
    stage = '固定标签发布'
    detail = f'本次发布未完成，{deployment} 等待整批标签更新成功。'
elif publish and failures and all(stage == '版本镜像上传' for _, stage, _ in failures):
    title = '❌ Rider 版本镜像上传超时' if upload_timeouts == len(failures) else '❌ Rider 版本镜像上传失败'
    stage = '版本镜像上传'
    detail = '版本镜像上传未完成，固定标签尚未更新。'
else:
    title = '❌ Rider 镜像构建失败' if publish else '❌ Rider 构建验证失败'
    stage = '镜像构建' if publish else '分支验证'
    detail = '请查看失败项的构建日志。固定标签尚未更新。' if publish else '请查看失败项的构建日志。'

branch = env['SOURCE_REF'].removeprefix('refs/heads/')
branch = re.sub(r'([\\`*_{}\[\]()#+.!|<>])', r'\\\1', branch)
source_repo = 'ltm0203/Knight-boss'
source_url = f"{env['GITHUB_SERVER_URL']}/{source_repo}"
sha = env['SOURCE_SHA']
stage_label = '跳过阶段' if superseded else '失败阶段' if publish and not success else '阶段'
lines = heading(title, stage_label, stage)
build_timing = '无需构建' if no_changes else ('未开始' if len(image_jobs) == image_total and not build_steps else '暂无记录')
if build_steps and all(step.get('completed_at') for step in build_steps):
    try:
        started = min(datetime.datetime.fromisoformat(step['started_at']) for step in build_steps)
        finished = max(datetime.datetime.fromisoformat(step['completed_at']) for step in build_steps)
        minutes, seconds = divmod(int((finished - started).total_seconds()), 60)
    except (ValueError, TypeError):
        print('::warning::Unable to read build timing; sending overall result.')
    else:
        started = started.astimezone(beijing)
        finished = finished.astimezone(beijing)
        end_format = '%H:%M:%S' if started.date() == finished.date() else '%Y-%m-%d %H:%M:%S'
        build_timing = f'{started:%Y-%m-%d %H:%M:%S} → {finished:{end_format}}（耗时 **{minutes} 分 {seconds} 秒**）'
lines.append(f'⏱️ 构建时间：{build_timing}')
lines.append(f'📂 源码仓库：[{source_repo}]({source_url})')
product_version = env.get('PRODUCT_VERSION') or 'unknown'
lines.append(f'🏷️ 产品版本：{product_version}')
lines.append(f'🛠️ 构建运行：{run_id}／{env.get("GITHUB_RUN_ATTEMPT", "unknown")}')
actor = env.get('SOURCE_ACTOR', '')
if actor:
    label = '推送者' if env['SOURCE_EVENT'] == 'push' else '发起人'
    profile = f"{env['GITHUB_SERVER_URL']}/"
    profile += 'apps/' + actor.removesuffix('[bot]') if actor.endswith('[bot]') else actor
    display = actor.replace('[', r'\[').replace(']', r'\]')
    lines.append(f'👤 {label}：[{display}]({profile})')
lines += [f'📦 分支：{branch}', f'📝 提交：[{sha}]({source_url}/commit/{sha})',
          f"🔗 {'发布日志' if publish else '构建日志'}：[GitHub Actions #{run_id}]({run_url})"]
results = []
if not no_changes and (build_result == 'success' or len(image_jobs) == image_total):
    built_count = image_total if build_result == 'success' else sum(
        steps.get('Compile and build image', {}).get('conclusion') == 'success' for steps in image_jobs.values())
    results.append(f'{built_count} / {image_total} 镜像构建通过')
    if publish:
        uploaded_count = image_total if build_result == 'success' else sum(
            steps.get('Push version image', {}).get('conclusion') == 'success' for steps in image_jobs.values())
        results.append(f'{uploaded_count} / {image_total} 版本镜像已上传')
if publish and build_result == 'success' and not superseded:
    results.append(f'{len(updated)} / {image_total} 固定标签已更新')
if image_total < len(all_images):
    results.append(f'{len(all_images)-image_total} 个组件复用已有制品')
if results:
    lines.append('📊 结果：' + '，'.join(results))
if publish and not success and updated:
    lines.append('📦 已更新：' + '、'.join(f'`{tag}`' for tag in updated))
for item, phase, url in failures:
    label = '查看发布日志' if phase == '固定标签发布' else '查看任务日志'
    lines.append(f'❗ 失败项：{item}。[{label}]({url})')
if publish or not failures:
    lines.append(('🧭 跳过原因：' if superseded else '🧭 说明：') + detail)

if publish and success and not superseded and not no_changes and release_branch == 'main':
    lines.append('[部署最新测试镜像到 171](https://github.com/ltm0203/Knight-boss/actions/workflows/deploy-test.yml)')
send(title, lines)
