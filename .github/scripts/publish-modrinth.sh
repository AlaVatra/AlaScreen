#!/usr/bin/env bash
#
# Upload one loader's jar to Modrinth as its own version.
#
# Called once per Minecraft line and loader. Separate versions rather than one with
# several files, because Modrinth attaches dependencies to a VERSION: the Fabric
# build requires Fabric API and the NeoForge and Forge builds do not, and a shared
# version could only be wrong for some of them.
#
# Reads from the environment, so nothing is interpolated into this script by the
# workflow: MODRINTH_TOKEN, MODRINTH_PROJECT, VERSION, MC, JAR.
#
# Usage: publish-modrinth.sh <fabric|neoforge|forge>

set -uo pipefail

LOADER="${1:-}"

case "$LOADER" in
    fabric|neoforge|forge) ;;
    *) echo "::error::usage: publish-modrinth.sh <fabric|neoforge|forge>"; exit 2 ;;
esac

for required in MODRINTH_TOKEN MODRINTH_PROJECT VERSION MC JAR; do
    if [ -z "${!required:-}" ]; then
        echo "::error::$required is empty"
        exit 2
    fi
done

[ -f "$JAR" ] || { echo "::error::no such jar: $JAR"; exit 1; }
[ -s NOTES.md ] || { echo "::error::NOTES.md is missing or empty"; exit 1; }

# This version's changelog: the shared notes plus the blocks for this loader only.
LOADER_NOTES="$(mktemp)"
bash "$(dirname "$0")/notes-for-loader.sh" "$LOADER" NOTES.md > "$LOADER_NOTES" \
    || { echo "::error::could not render the notes for $LOADER"; exit 1; }

# Fabric API (P7dR8mSH) is a hard dependency of the Fabric build and irrelevant to
# the NeoForge and Forge ones, which is the whole reason these are separate versions.
#
# The Fabric file is also the Quilt file: Quilt Loader reads fabric.mod.json and runs
# the same jar, so it is tagged with both loaders rather than uploaded twice. The
# Quilt floor (the Quilt build that provides the Fabric Loader version this jar asks
# for) is stated in the project description, not here.
case "$LOADER" in
    fabric)
        DEPENDENCIES='[{"project_id": "P7dR8mSH", "dependency_type": "required"}]'
        LOADERS='["fabric", "quilt"]'
        NAME="Ala Screen $VERSION [Fabric $MC]" ;;
    neoforge)
        DEPENDENCIES='[]'
        LOADERS='["neoforge"]'
        NAME="Ala Screen $VERSION [NeoForge $MC]" ;;
    forge)
        DEPENDENCIES='[]'
        LOADERS='["forge"]'
        NAME="Ala Screen $VERSION [Forge $MC]" ;;
esac

DATA=$(jq -n \
    --arg name "$NAME" \
    --arg version_type "${VERSION_TYPE:-release}" --arg version_number "$VERSION+$LOADER-$MC" \
    --rawfile changelog "$LOADER_NOTES" \
    --arg project_id "$MODRINTH_PROJECT" \
    --arg game_version "$MC" \
    --argjson loaders "$LOADERS" \
    --argjson dependencies "$DEPENDENCIES" \
    '{
      name: $name,
      version_number: $version_number,
      changelog: $changelog,
      dependencies: $dependencies,
      game_versions: [$game_version],
      version_type: $version_type,
      loaders: $loaders,
      featured: false,
      status: "listed",
      project_id: $project_id,
      file_parts: ["file"],
      primary_file: "file"
    }')

# curl --fail-with-body would hide the retry, so the loop is by hand: the response
# body is printed on every attempt. Modrinth says exactly what is wrong, and losing
# that costs a whole release cycle.
for attempt in 1 2 3 4 5; do
    code=$(curl -sS --connect-timeout 20 --max-time 180 \
        -o modrinth_resp.json -w '%{http_code}' -X POST \
        https://api.modrinth.com/v2/version \
        -H "Authorization: $MODRINTH_TOKEN" \
        -H "User-Agent: AlaMine-Team-Org/AlaScreen-release/1.0" \
        --form-string "data=$DATA" \
        -F "file=@$JAR")

    if [ "$code" -ge 200 ] && [ "$code" -lt 300 ]; then
        echo "Modrinth $LOADER upload OK (HTTP $code)"
        exit 0
    fi

    echo "::warning::Modrinth $LOADER attempt $attempt failed with HTTP $code; body:"
    cat modrinth_resp.json || true
    [ "$attempt" -lt 5 ] && sleep 15
done

echo "::error::Modrinth $LOADER upload failed after 5 attempts (last HTTP $code)."
exit 1
