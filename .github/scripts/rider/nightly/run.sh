#!/usr/bin/env bash
set -eu
root=$PWD
export CI=true
log="$RUNNER_TEMP/diagnostics.log"
cd source/src
summary=$GITHUB_STEP_SUMMARY
unset GITHUB_STEP_SUMMARY GITHUB_ENV GITHUB_OUTPUT GITHUB_PATH
finish() {
  result=$?
  trap - EXIT
  set -o pipefail
  {
    echo 'Passed | Failed | Skipped'
    echo '--- | --- | ---'
    for report in output/nightly/*.json; do
      if [[ -f $report ]]; then
        jq -r '[.passed,.failed,.skipped] | map(numbers) | @tsv' "$report" | grep -E '^[0-9[:space:]]+$' | tr '\t' '|' || true
        printf '\n@@RIDER_CASES@@' >> "$log"
        jq -c . "$report" >> "$log"
      fi
    done
  } >> "$summary"
  for profile in output/nightly/*.startup.jsonl; do
    if [[ -f $profile ]]; then
      jq -sc 'group_by(.phase)[] | {phase: .[0].phase, calls: length, totalMs: (map(.elapsedMilliseconds) | add)}' "$profile" >> "$log"
    fi
  done
  for trx in aspnet-core/TestResults/nightly-*/*.trx; do
    if [[ -f $trx ]]; then cat "$trx" >> "$log"; fi
  done
  if [[ -f vue/output/nightly.xml ]]; then cat vue/output/nightly.xml >> "$log"; fi
  printf '\n@@RIDER_REVISION@@%s\n' "$TARGET_SHA" >> "$log"
  gzip -1 "$log"
  openssl cms -encrypt -binary -aes-256-cbc -outform DER -in "$log.gz" \
    -out "$root/report.cms" "$root/.github/scripts/rider/nightly/report.crt" "$root/.github/scripts/rider/nightly/report-171.crt"
  exit "$result"
}
trap finish EXIT
{
  sudo rm -rf /usr/local/lib/android /opt/ghc /usr/local/.ghcup /opt/hostedtoolcache/CodeQL
  df -h .
  case "$SCOPE" in
    backend-*) pwsh -NoProfile -File .github/scripts/nightly/backend.ps1 ;;
    integration) bash .github/scripts/nightly/services.sh ;;
    frontend|playwright)
      npm install -g pnpm@12.16.1
      pnpm --dir vue install --frozen-lockfile
      offline() { bash .github/scripts/nightly/offline.sh "$@"; }
      if [[ $SCOPE == playwright ]]; then
        pnpm --dir ui-tests-playwright install --frozen-lockfile
        pnpm --dir ui-tests-playwright exec playwright install --with-deps chromium --only-shell
        offline node ui-tests-playwright/scripts/nightly-recruitment.mjs
      else
        rc=0
        offline env TZ=Asia/Shanghai NODE_OPTIONS=--no-experimental-webstorage pnpm --dir vue test:unit:all --reporter=default --reporter=junit --outputFile=output/nightly.xml || rc=1
        python3 .github/scripts/nightly/report.py vue vue/output/nightly.xml || rc=1
        if offline pnpm --dir vue type:check:project; then
          echo "Vue type check and proxy verification passed" >> "$summary"
        else
          echo "Vue type check or proxy verification failed" >> "$summary"
          rc=1
        fi
        if offline pnpm --dir vue build; then
          echo "Vue production build passed" >> "$summary"
        else
          echo "Vue production build failed" >> "$summary"
          rc=1
        fi
        exit "$rc"
      fi ;;
    *) exit 2 ;;
  esac
} >"$log" 2>&1
