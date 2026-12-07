#!/usr/bin/env bash
# Source from the Rider image workflow. Retry only registry operations, never compilation.
registry_retry() {
    local label="$1" attempt status=0 delay
    shift
    for attempt in 1 2 3; do
        echo "$label (attempt $attempt/3)"
        if "$@"; then
            if [[ -n "${GITHUB_STEP_SUMMARY:-}" ]]; then
                printf -- '- %s: success (attempt %s/3)\n' "$label" "$attempt" >> "$GITHUB_STEP_SUMMARY"
            fi
            return 0
        else
            status=$?
        fi
        if (( attempt < 3 )); then
            if (( attempt == 1 )); then delay=5; else delay=15; fi
            echo "::warning::$label failed (exit $status). Retrying in ${delay}s."
            sleep "$delay"
        fi
    done
    if [[ -n "${GITHUB_STEP_SUMMARY:-}" ]]; then
        printf -- '- %s: failed (3/3 attempts, exit %s)\n' "$label" "$status" >> "$GITHUB_STEP_SUMMARY"
    fi
    echo "::error::$label failed after 3 attempts (exit $status)."
    return "$status"
}

registry_login() {
    printf '%s\n' "$IMAGE_PASSWORD" | timeout --kill-after=5s 30s docker login "$IMAGE_REGISTRY" --username "$IMAGE_USERNAME" --password-stdin
}
