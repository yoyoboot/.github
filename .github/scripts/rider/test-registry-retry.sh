#!/usr/bin/env bash
set -euo pipefail
source "$(dirname -- "${BASH_SOURCE[0]}")/registry-retry.sh"
GITHUB_STEP_SUMMARY=$(mktemp)
trap 'rm -f "$GITHUB_STEP_SUMMARY"' EXIT
calls=0
delays=()
failures=0
sleep() { delays+=("$1"); }
operation() { calls=$((calls+1)); if (( calls <= failures )); then return 17; fi; }
reset() { calls=0; delays=(); failures="$1"; : > "$GITHUB_STEP_SUMMARY"; }
reset 0
registry_retry "first success" operation
[[ "$calls" == 1 && "${#delays[@]}" == 0 ]]
grep -q 'success (attempt 1/3)' "$GITHUB_STEP_SUMMARY"
reset 1
registry_retry "second success" operation
[[ "$calls" == 2 && "${delays[*]}" == 5 ]]
reset 2
registry_retry "third success" operation
[[ "$calls" == 3 && "${delays[*]}" == '5 15' ]]
grep -q 'success (attempt 3/3)' "$GITHUB_STEP_SUMMARY"
reset 3
if registry_retry "exhausted" operation; then exit 1; else status=$?; fi
[[ "$calls" == 3 && "${delays[*]}" == '5 15' && "$status" == 17 ]]
grep -q 'failed (3/3 attempts, exit 17)' "$GITHUB_STEP_SUMMARY"
IMAGE_PASSWORD='mock-secret'
IMAGE_REGISTRY='registry.invalid'
IMAGE_USERNAME='mock-user'
timeout() { [[ "$1" == '--kill-after=5s' && "$2" == 30s ]]; shift 2; "$@"; }
docker() { [[ "$*" == 'login registry.invalid --username mock-user --password-stdin' ]]; local password; IFS= read -r password; [[ "$password" == "$IMAGE_PASSWORD" ]]; }
registry_retry "login stdin" registry_login
echo 'PASS: 5 registry retry scenarios'
