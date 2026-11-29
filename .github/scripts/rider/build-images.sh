#!/usr/bin/env bash
set -euo pipefail

script_dir="$(dirname -- "${BASH_SOURCE[0]}")"
manifest="$script_dir/images.json"
source "$script_dir/source-version.sh"
image="${1:?Pass an image name.}"
dockerfile=$(jq -ber --arg image "$image" '.[$image] // error("Unknown Rider image: " + $image)' "$manifest")

product_version=$(rider_source_version source "$SOURCE_SHA")
build_id="${SOURCE_SHA}-${GITHUB_RUN_ID}-${GITHUB_RUN_ATTEMPT}"
local_tag="rider-local/${image}:${SOURCE_SHA}"
printf 'product_version=%s\nbuild_id=%s\n' "$product_version" "$build_id" >> "$GITHUB_OUTPUT"
version_arg=()
if [[ "$product_version" != unknown ]]; then
    version_arg=(--build-arg "RIDER_PRODUCT_VERSION=$product_version")
fi
docker buildx build --platform linux/amd64 --provenance=false --sbom=false --load \
    --file "source/$dockerfile" --tag "$local_tag" \
    --build-arg "SOURCE_REVISION=$SOURCE_SHA" --build-arg "RIDER_BUILD_ID=$build_id" "${version_arg[@]}" source
if [[ "$product_version" != unknown ]]; then
    docker image inspect "$local_tag" --format '{{json .Config.Labels}}' |
        jq -e --arg version "$product_version" --arg revision "$SOURCE_SHA" --arg build "$build_id" \
            '.["org.opencontainers.image.version"] == $version and
             .["org.opencontainers.image.revision"] == $revision and
             .["com.chiranyun.rider.build-id"] == $build' >/dev/null
fi
printf -- '- %s: built (`%s`) · %s · %s\n' "$image" "$local_tag" "$product_version" "$build_id" >> "$GITHUB_STEP_SUMMARY"
printf 'local_tag=%s\nversion_tag=%s\n' "$local_tag" "${image}_${build_id}" >> "$GITHUB_OUTPUT"
