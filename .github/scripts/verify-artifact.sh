#!/usr/bin/env bash
#
# Look inside the jar before anyone downloads it.
#
# These are the same checks the release workflow runs, available locally so a
# broken artifact is found while it is still cheap to fix - before the tag, not
# after three platforms have a copy of it.
#
# Usage: verify-artifact.sh <version> [tree] [loader] [minecraft-line]
#        tree defaults to the current directory; loader to "fabric" (or neoforge,
#        forge); the line to
#        `mc` in gradle.properties. Every line is a file in gradle/mc/.
#        The jar is expected at <tree>/<loader>/build/libs/alascreen-<loader>-<mc>-<version>.jar
# Exit:  0 good, 1 something is wrong, 2 unusable input.

set -uo pipefail

VERSION="${1:-}"
TREE="${2:-.}"
LOADER="${3:-fabric}"
MC="${4:-}"

if [ -z "$VERSION" ]; then
    echo "usage: $(basename "$0") <version> [tree] [loader] [minecraft-line]" >&2
    exit 2
fi

case "$LOADER" in
    fabric|neoforge|forge) ;;
    *) echo "verify: unknown loader '$LOADER' (fabric, neoforge or forge)" >&2; exit 2 ;;
esac

cd "$TREE" || { echo "verify: cannot enter $TREE" >&2; exit 2; }

command -v unzip >/dev/null 2>&1 || { echo "verify: unzip is not on PATH" >&2; exit 2; }

prop() { grep -E "^$1=" "$2" 2>/dev/null | head -1 | cut -d= -f2- | tr -d '\r'; }

[ -n "$MC" ] || MC="$(prop mc gradle.properties | tr -d '[:space:]')"
[ -n "$MC" ] || { echo "verify: no Minecraft line given and no mc= in gradle.properties" >&2; exit 2; }
LINE_FILE="gradle/mc/$MC.properties"
[ -f "$LINE_FILE" ] || { echo "verify: no such Minecraft line: $LINE_FILE" >&2; exit 2; }
MC_RANGE="$(prop minecraft_version_range "$LINE_FILE")"
[ -n "$MC_RANGE" ] || { echo "verify: $LINE_FILE has no minecraft_version_range" >&2; exit 2; }

JAR="$LOADER/build/libs/alascreen-$LOADER-$MC-$VERSION.jar"

FAIL=0
bad() { echo "FAIL - $1"; FAIL=1; }
ok()  { echo "  ok   $1"; }

if [ ! -f "$JAR" ]; then
    echo "FAIL - the jar is missing: $JAR" >&2
    echo "       what is in $LOADER/build/libs:" >&2
    ls -la "$LOADER/build/libs/" >&2 2>/dev/null || echo "       (no such directory)" >&2
    exit 1
fi

SIZE="$(wc -c < "$JAR" | tr -d ' ')"
if [ "$SIZE" -lt 10000 ]; then
    bad "the jar is $SIZE bytes - that is not a built mod"
else
    ok "$JAR ($((SIZE / 1024)) KiB)"
fi
# The metadata file differs per loader, and checking the RIGHT one is the point:
# a Fabric jar carrying neoforge.mods.toml, or the reverse, means the wrong
# artifact was picked up somewhere - and the file name alone would not show it.
#
# Paths are compared WHOLE, never as substrings: META-INF/mods.toml (Forge) is the
# tail of META-INF/neoforge.mods.toml, and "forge" is inside "neoforge" - a
# substring test would take one loader's jar for the other's (Ala Logger 0.2.0
# shipped a self-test that passed for exactly that reason).
case "$LOADER" in
    fabric)   META_NAME="fabric.mod.json";             WRONG_NAMES="META-INF/neoforge.mods.toml META-INF/mods.toml" ;;
    neoforge) META_NAME="META-INF/neoforge.mods.toml"; WRONG_NAMES="fabric.mod.json META-INF/mods.toml" ;;
    forge)    META_NAME="META-INF/mods.toml";          WRONG_NAMES="fabric.mod.json META-INF/neoforge.mods.toml" ;;
esac

META="$(unzip -p "$JAR" "$META_NAME" 2>/dev/null || true)"
PATHS="$(unzip -Z1 "$JAR" 2>/dev/null | tr -d '\r' || true)"

for WRONG_NAME in $WRONG_NAMES; do
    if printf '%s\n' "$PATHS" | grep -qxF "$WRONG_NAME"; then
        bad "the jar carries $WRONG_NAME - this is not a $LOADER artifact"
    fi
done

if [ -z "$META" ]; then
    bad "$META_NAME is not in the jar"
else
    # The version inside the metadata is what the game and the launchers read.
    # A jar whose file name says one version and whose metadata says another is
    # the kind of thing nobody notices until a bug report quotes the wrong one.
    #
    # One pattern for both formats. JSON writes  "version": "x"  and TOML writes
    # version = "x", so the key may be followed by a closing quote before the
    # separator - which the first version of this pattern missed, reporting a
    # perfectly good Fabric jar as broken.
    if printf '%s' "$META" | grep -qE "version\"?[[:space:]]*[:=][[:space:]]*\"$VERSION\""; then
        ok "$META_NAME carries version $VERSION"
    else
        bad "$META_NAME does not carry version $VERSION"
        printf '%s\n' "$META" | grep -n 'version' | sed 's/^/       /'
    fi

    # Mojibake check. gradle.properties is read as ISO-8859-1, so a non-ASCII
    # character in the description arrives here double-encoded - and the first
    # place it is ever seen is a store page.
    if printf '%s' "$META" | grep -qP '[\xc3][\x80-\xbf][\xc2-\xc3][\x80-\xbf]'; then
        bad "the metadata looks double-encoded - check gradle.properties for non-ASCII"
    else
        ok "the metadata is not double-encoded"
    fi

    # The jar must claim its own Minecraft line and no other. One source builds
    # every line, and the input codes are inlined at compile time, so a jar
    # built for 26.2 but labelled 26.3 would load there and quietly listen to
    # the wrong keys.
    if [ "$LOADER" = "fabric" ]; then
        CLAIM="\"minecraft\": \"~$MC\""
        if printf '%s' "$META" | grep -qF "$CLAIM"; then
            ok "fabric.mod.json requires Minecraft ~$MC"
        else
            bad "fabric.mod.json does not require Minecraft ~$MC"
            printf '%s\n' "$META" | grep -n '"minecraft"' | sed 's/^/       /'
        fi
    else
        # The versionRange that follows modId = "minecraft".
        CLAIM="$(printf '%s\n' "$META" | tr -d '\r' \
            | awk '/modId *= *"minecraft"/ {f=1} f && /versionRange/ {print; exit}' \
            | sed -E 's/.*versionRange *= *"([^"]*)".*/\1/')"
        if [ "$CLAIM" = "$MC_RANGE" ]; then
            ok "$META_NAME requires Minecraft $MC_RANGE"
        else
            bad "$META_NAME requires Minecraft '$CLAIM', expected '$MC_RANGE'"
        fi
    fi

    # Forge only. Two things that build fine and fail only in the game:
    #  - clientSideOnly: without it a dedicated server constructs the mod and
    #    crashes on its key mapping; with it the server skips the jar;
    #  - the mixin config in the manifest: Forge does not read [[mixins]] from
    #    mods.toml, so without MixinConfigs F2 silently stops offering [share];
    #  - pack.mcmeta at the line's pack format: without it Forge shows a warning
    #    screen on every launch (Ala Logger 0.2.0, found in the game).
    if [ "$LOADER" = "forge" ]; then
        if printf '%s\n' "$META" | tr -d '\r' | grep -qE '^[[:space:]]*clientSideOnly[[:space:]]*=[[:space:]]*true[[:space:]]*$'; then
            ok "mods.toml declares clientSideOnly = true"
        else
            bad "mods.toml does not declare clientSideOnly = true - a dedicated server would crash on it"
        fi

        MANIFEST="$(unzip -p "$JAR" META-INF/MANIFEST.MF 2>/dev/null | tr -d '\r' || true)"
        if printf '%s\n' "$MANIFEST" | grep -qxF 'MixinConfigs: alascreen.mixins.json'; then
            ok "the manifest names the mixin config"
        else
            bad "the manifest does not name alascreen.mixins.json in MixinConfigs - the mixin would never apply"
        fi
        if printf '%s\n' "$PATHS" | grep -qxF 'alascreen.mixins.json'; then
            ok "alascreen.mixins.json is in the jar"
        else
            bad "alascreen.mixins.json is missing from the jar"
        fi

        PACK_FORMAT="$(prop forge_pack_format "$LINE_FILE")"
        PACK="$(unzip -p "$JAR" pack.mcmeta 2>/dev/null | tr -d '\r' || true)"
        if [ -n "$PACK_FORMAT" ] \
            && printf '%s' "$PACK" | grep -qE "\"min_format\"[[:space:]]*:[[:space:]]*$PACK_FORMAT([^0-9]|$)" \
            && printf '%s' "$PACK" | grep -qE "\"max_format\"[[:space:]]*:[[:space:]]*$PACK_FORMAT([^0-9]|$)"; then
            ok "pack.mcmeta at pack format $PACK_FORMAT"
        else
            bad "pack.mcmeta is missing or not at the line's pack format '${PACK_FORMAT:-?}' - Forge would warn on every launch"
        fi
    fi
fi

LIST="$(unzip -l "$JAR" 2>/dev/null || true)"

# The icon is what the launcher shows in the mod list. Its absence is invisible
# in testing and obvious to every player.
if printf '%s' "$LIST" | grep -q 'assets/alascreen/icon-512.png'; then
    ok "the icon is in the jar"
else
    bad "the icon is missing from the jar"
fi

for lang in en_us ru_ru uk_ua de_de fr_fr es_es ja_jp zh_cn pt_br pl_pl tr_tr cs_cz th_th ko_kr; do
    if printf '%s' "$LIST" | grep -q "assets/alascreen/lang/$lang.json"; then
        ok "translation $lang"
    else
        bad "translation $lang is missing from the jar"
    fi
done

echo
if [ "$FAIL" -eq 0 ]; then
    echo "The artifact is what it claims to be."
    exit 0
fi

echo "The artifact is not publishable."
exit 1
