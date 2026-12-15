#!/usr/bin/env python3
"""Rider component candidates: real source inputs, immutable images, one ACR commit pointer.
Used by the existing public workflow and single-node Compose release. No new service.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

COMPONENTS = {
    "hostapi": ("hostapi", "HOSTAPI_IMAGE"),
    "fengshensyncjob": ("fengshensyncjob", "JOB_IMAGE"),
    "migrator": ("migrator", "MIGRATOR_IMAGE"),
    "vue": ("vueui", "VUE_IMAGE"),
    "uni-app": ("uniapp", "UNIAPP_IMAGE"),
}
BACKEND = {"hostapi", "fengshensyncjob", "migrator"}
ACTIVE_BRANCHES = {"main": "main", "hotfix/lrs-prod-oa": "hotfix-lrs-prod-oa"}
LABEL = "com.chiranyun.rider.release-manifest"
SHA = re.compile(r"[0-9a-f]{40}")
DIGEST = re.compile(r"sha256:[0-9a-f]{64}")
BUILD = re.compile(r"[0-9a-f]{40}-[1-9][0-9]*-[1-9][0-9]*")
VERSION = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+(?:[-+.][A-Za-z0-9.-]+)?")
REPOSITORY = re.compile(r"[a-zA-Z0-9.:-]+/[a-zA-Z0-9_./-]+")

def require(condition, message):
    if not condition:
        raise ValueError(message)

def run(*args, timeout=90):
    result = subprocess.run(args, text=True, encoding="utf-8", errors="replace",
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout)
    if result.returncode:
        raise RuntimeError(f"{args[0]} {args[1]} failed: {result.stderr.strip()}")
    return result.stdout.strip()

def owners(path):
    # Actual release Dockerfiles copy these source inputs. Unknown backend projects,
    # shared build configuration and project references conservatively affect all backend images.
    if path in (".dockerignore", ".gitattributes", "src/VERSION") or path.startswith("src/tools/version/"):
        return set(COMPONENTS)
    if path.rsplit("/", 1)[-1] in ("AGENTS.md", "CONTEXT.md"):
        return set()
    if path.startswith(("src/vue/tests/", "src/uni-app/tests/", "src/aspnet-core/test/")):
        return set()
    if path.startswith("src/vue/"):
        return {"vue"}
    if path.startswith("src/uni-app/"):
        return {"uni-app"}
    if not path.startswith("src/aspnet-core/"):
        return set()
    if path.startswith("src/aspnet-core/src/YoyoBoot.Template.FengShenWinf/"):
        return set()
    if path.endswith((".sln", ".slnx", ".slnf")):
        return set()
    if path.endswith((".csproj", ".props", ".targets")):
        return BACKEND
    roots = {
        "YoyoBoot.Template.Web.Host": "hostapi",
        "YoyoBoot.Template.FengShenSyncJob": "fengshensyncjob",
        "YoyoBoot.Template.Migrator": "migrator",
    }
    for root, image in roots.items():
        prefix = f"src/aspnet-core/src/{root}/"
        if path.startswith(prefix):
            return {image, "uni-app"} if image == "hostapi" and path == prefix + "wait-for-it.sh" else {image}
    return BACKEND

def input_hashes(source):
    # Git tree entries, not a last-commit diff: skipped/failed commits cannot disappear.
    raw = subprocess.check_output(["git", "-C", str(source), "ls-tree", "-r", "-z", "HEAD"])
    hashes = {name: hashlib.sha256(b"rider-component-input/v1\0") for name in COMPONENTS}
    for entry in raw.split(b"\0"):
        if not entry:
            continue
        path = entry.split(b"\t", 1)[1].decode("utf-8")
        for name in owners(path):
            hashes[name].update(entry + b"\0")
    for script in ("build-images.sh", "source-version.sh", "images.json"):
        data = Path(__file__).with_name(script).read_bytes()
        for h in hashes.values():
            h.update(script.encode() + b"\0" + data + b"\0")
    return {name: h.hexdigest() for name, h in hashes.items()}

def parse_record(raw, branch):
    record = json.loads(raw)
    require(isinstance(record, dict) and record.get("schemaVersion") == 1 and
            record.get("branch") == branch and SHA.fullmatch(record.get("sourceRevision", "")),
            "Invalid release candidate identity.")
    images = record.get("images")
    require(isinstance(images, dict) and set(images) == set(COMPONENTS), "Incomplete candidate.")
    for name, image in images.items():
        require(isinstance(image, dict) and DIGEST.fullmatch(image.get("digest", "")) and
                SHA.fullmatch(image.get("revision", "")) and BUILD.fullmatch(image.get("buildId", "")) and
                image["buildId"].startswith(image["revision"] + "-") and
                VERSION.fullmatch(image.get("version", "")) and
                re.fullmatch(r"[0-9a-f]{64}", image.get("input", "")), f"Invalid identity: {name}")
    return record

def marker_ref(repository, branch):
    require(REPOSITORY.fullmatch(repository) and branch in ACTIVE_BRANCHES, "Unsupported candidate channel.")
    return repository + ":release_" + ACTIVE_BRANCHES[branch]

def read_marker(repository, branch, allow_absent=False):
    ref = marker_ref(repository, branch)
    try:
        run("docker", "pull", ref, timeout=120)
    except RuntimeError as error:
        # Bootstrap only if the tag truly does not exist. Auth/transport errors are failures.
        if allow_absent and re.search(r"manifest unknown|manifest[^\n]*not found", str(error), re.I):
            return None, None
        raise
    info = json.loads(run("docker", "image", "inspect", ref))[0]
    return info["Id"], parse_record(info["Config"]["Labels"][LABEL], branch)

def plan(source, repository, branch, target, output, force=False):
    require(run("git", "-C", str(source), "rev-parse", "HEAD") == target, "Source checkout differs from signed request.")
    old_id, old = read_marker(repository, branch, allow_absent=True)
    inputs = input_hashes(source)
    selected = [name for name in COMPONENTS if force or old is None or old["images"][name]["input"] != inputs[name]]
    value = {"branch": branch, "sourceRevision": target, "baseline": old_id, "previous": old,
             "inputs": inputs, "selected": selected}
    Path(output).write_text(json.dumps(value), encoding="utf-8")
    return selected

def registry_call(*args):
    # Use the existing registry retry owner. Diagnostic output goes to stderr,
    # while machine-readable output stays separate.
    helper = str(Path(__file__).with_name("registry-retry.sh"))
    result = subprocess.run(["bash", "-c", 'source "$1"; shift; registry_retry "Registry operation" "$@" >&2',
                             "_", helper, *args], timeout=210)
    require(result.returncode == 0, "Registry operation failed.")

def remote_identity(repository, tag, revision, build_id, input_hash):
    ref = repository + ":" + tag
    # Buildx reports the registry manifest digest and image configuration;
    # pin the digest before inspecting labels to prevent a mutable tag race.
    description = run("docker", "buildx", "imagetools", "inspect", ref)
    found = re.search(r"^Digest:\s+(sha256:[0-9a-f]{64})\s*$", description, re.M)
    require(found, f"Missing registry digest: {tag}")
    digest = found.group(1)
    config = json.loads(run("docker", "buildx", "imagetools", "inspect",
                            repository + "@" + digest, "--format", "{{json .Image}}"))
    labels = config["config"]["Labels"]
    version = labels.get("org.opencontainers.image.version", "")
    require(config.get("os") == "linux" and config.get("architecture") == "amd64" and
            labels.get("org.opencontainers.image.revision") == revision and
            labels.get("com.chiranyun.rider.build-id") == build_id and VERSION.fullmatch(version),
            f"Unexpected uploaded image identity: {tag}")
    return {"digest": digest, "revision": revision, "buildId": build_id, "version": version, "input": input_hash}

def publish(plan_file, references, repository):
    value = json.loads(Path(plan_file).read_text(encoding="utf-8"))
    branch, target = value["branch"], value["sourceRevision"]
    require(branch in ACTIVE_BRANCHES and SHA.fullmatch(target), "Invalid plan.")
    require(os.environ["SOURCE_SHA"] == target and os.environ["SOURCE_REF"] == "refs/heads/" + branch,
            "Plan does not match signed request.")
    selected = value["selected"]
    require(selected and len(set(selected)) == len(selected) and set(selected) <= set(COMPONENTS),
            "Invalid selected components.")
    current_id, current = read_marker(repository, branch, allow_absent=True)
    require(current_id == value["baseline"], "Published candidate changed during build; request a fresh plan.")
    require(current == value["previous"], "Candidate baseline content changed.")
    images = dict(current["images"]) if current else {}
    for name in selected:
        tag = (Path(references) / f"{name}.txt").read_text(encoding="utf-8").strip()
        build_id = tag.removeprefix(name + "_")
        require(tag == name + "_" + build_id and BUILD.fullmatch(build_id) and
                build_id.startswith(target + "-" + os.environ["GITHUB_RUN_ID"] + "-"),
                f"Invalid version reference: {name}")
        images[name] = remote_identity(repository, tag, target, build_id, value["inputs"][name])
    for name in COMPONENTS:
        require(name in images and images[name]["input"] == value["inputs"][name],
                f"Missing current input: {name}")
        if name not in selected:
            # Previously published digest is immutable; verify it is still available.
            run("docker", "buildx", "imagetools", "inspect", repository + "@" + images[name]["digest"])
    record = {"schemaVersion": 1, "branch": branch, "sourceRevision": target, "images": images}
    payload = json.dumps(record, separators=(",", ":"), sort_keys=True)
    parse_record(payload, branch)
    # Compatibility aliases first, committed release marker last. A partial alias
    # failure cannot change the candidate consumed by the new deployment path.
    updated = []
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        try:
            for name in selected:
                tag = name + "_" + ACTIVE_BRANCHES[branch]
                try:
                    registry_call("timeout", "--kill-after=5s", "60s", "docker", "buildx", "imagetools",
                                  "create", "--prefer-index=false", "--tag", repository + ":" + tag,
                                  repository + "@" + images[name]["digest"])
                except (ValueError, RuntimeError, subprocess.TimeoutExpired):
                    output.write(f"failed_tag={tag}\n")
                    raise
                updated.append(tag)
            ref = marker_ref(repository, branch)
            with tempfile.TemporaryDirectory() as temp:
                path = Path(temp)
                (path / "Dockerfile").write_text("FROM scratch\nCOPY release.json /release.json\n", encoding="utf-8")
                (path / "release.json").write_text(payload, encoding="utf-8")
                run("docker", "build", "--platform", "linux/amd64", "--label", LABEL + "=" + payload,
                    "-t", ref, temp)
                registry_call("timeout", "--kill-after=5s", "120s", "docker", "push", ref)
            _, readback = read_marker(repository, branch)
            require(readback == record, "Published candidate readback differs.")
        finally:
            output.write("updated_tags=" + " ".join(updated) + "\n")
    print("Committed complete component candidate: " + target)

def deployment_plan(config, output):
    services = config["services"]
    ref = services["hostapi"]["image"]
    suffix = ":hostapi_" + ACTIVE_BRANCHES["hotfix/lrs-prod-oa"]
    if not ref.endswith(suffix):
        return
    repository = ref.removesuffix(suffix)
    branch = "hotfix/lrs-prod-oa"
    for name, (service, _) in COMPONENTS.items():
        require(services[service]["image"] == repository + ":" + name + "_" + ACTIVE_BRANCHES[branch],
                "Configured images do not all belong to the selected candidate channel.")
    _, record = read_marker(repository, branch)
    Path(output).write_text(json.dumps(record), encoding="utf-8")
    for name, (_, variable) in COMPONENTS.items():
        print(variable + "=" + repository + "@" + record["images"][name]["digest"])

def verify_local(record_file, config):
    record = parse_record(Path(record_file).read_text(encoding="utf-8"), "hotfix/lrs-prod-oa")
    for name, (service, _) in COMPONENTS.items():
        ref = config["services"][service]["image"]
        expected = record["images"][name]
        require(ref.endswith("@" + expected["digest"]), f"Unpinned image: {name}")
        image = json.loads(run("docker", "image", "inspect", ref))[0]
        labels = image["Config"]["Labels"]
        require(image["Os"] == "linux" and image["Architecture"] == "amd64" and
                labels.get("org.opencontainers.image.revision") == expected["revision"] and
                labels.get("org.opencontainers.image.version") == expected["version"] and
                labels.get("com.chiranyun.rider.build-id") == expected["buildId"],
                f"Local image identity mismatch: {name}")
    # Check Vue's actual manifest against Vue, not a backend identity.
    vue = record["images"]["vue"]
    raw = run("docker", "run", "--rm", "--pull", "never", "--network", "none", "--entrypoint", "cat",
              config["services"]["vueui"]["image"], "/usr/share/nginx/html/assets/build.json")
    manifest = json.loads(raw)
    require(manifest.get("buildId") == vue["buildId"] and manifest.get("sourceRevision") == vue["revision"] and
            manifest.get("productVersion") == vue["version"], "Vue manifest does not match pinned Vue image.")

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("plan")
    p.add_argument("source"); p.add_argument("repository"); p.add_argument("branch")
    p.add_argument("target"); p.add_argument("output"); p.add_argument("--full", action="store_true")
    p = sub.add_parser("publish")
    p.add_argument("plan"); p.add_argument("references"); p.add_argument("repository")
    p = sub.add_parser("deploy-env"); p.add_argument("record")
    p = sub.add_parser("verify-local"); p.add_argument("record")
    args = parser.parse_args()
    if args.command == "plan":
        selected = plan(args.source, args.repository, args.branch, args.target, args.output, args.full)
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
            output.write("images=" + json.dumps(selected, separators=(",", ":")) + "\n")
        print("Selected components: " + (", ".join(selected) or "none"))
    elif args.command == "publish":
        publish(args.plan, args.references, args.repository)
    elif args.command == "deploy-env":
        deployment_plan(json.load(sys.stdin), args.record)
    else:
        verify_local(args.record, json.load(sys.stdin))

if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, TypeError, RuntimeError, OSError, subprocess.SubprocessError) as error:
        print(f"Component release refused: {error}", file=sys.stderr)
        sys.exit(1)
