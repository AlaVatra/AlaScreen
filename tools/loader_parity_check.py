#!/usr/bin/env python3
"""Check that the Fabric, NeoForge and Forge entrypoints still agree.

    python3 tools/loader_parity_check.py

Every part of this mod a player touches - the command tree, the capture, the
confirmation screen, the translations, the history file - lives in `common` and
`common-mc` and is compiled into every jar from one source. Writing a feature
twice is therefore not possible here.

Forgetting to *call* it on one loader is. An entrypoint missing `warmUp()`
compiles, loads and runs: the mod simply never asks the site for its limits and
starts refusing uploads against stale numbers. The compiler says nothing, the
unit tests say nothing, and the player finds out first.

So this script compares the only files that are written once per loader, and
only for things that can actually diverge. A check that compares a value against
itself is worse than no check - it costs a CI minute and buys the reassurance of
having tested nothing. That is why the shared command tree, the chat components
and the bundled assets are absent from the list below: one copy each, already
verified inside the built jar by verify-artifact.sh.

What is compared:

  0. The entrypoints call the SAME set of methods on shared objects. This is
     the check that catches what nobody thought to list: the hand-written list in
     (1) only covers steps someone remembered, and the first real divergence was
     one nobody had - the NeoForge side never called api.close(), so an upload
     still in flight when the player quit died with the process instead of being
     given the few seconds of grace the Fabric side gives it. The list said
     nothing, because api.close() was not on it.
  1. Every entrypoint performs the same shared steps.
  2. The default key matches. Different defaults per loader is a different mod
     for anyone who installs the other jar.
  3. Each entrypoint passes its OWN loader tag. Equality would be the bug here:
     the tag goes into the User-Agent and the upload metadata, so a copied one
     means the numbers are wrong.
  4. Every loader has a mixin, declared where THAT loader looks for it: Fabric
     in fabric.mod.json, NeoForge in [[mixins]] of neoforge.mods.toml, Forge in
     the MixinConfigs attribute of the jar manifest (Forge does not read
     [[mixins]]). A mixin that is not applied breaks nothing at build time - the
     vanilla F2 message just stops offering [share], the main way into the mod.
  5. Every loader is declared client-side. A mod that claims to be server-side
     ends up in server packs, doing nothing - and on Forge a dedicated server
     would construct it and crash on the key mapping.

A loader is an entry in LOADERS, and every check covers all of them. The
self-test proves the comparisons see a call missing from the THIRD of three
entrypoints: with two, "the other side" was always well defined, and a three-way
comparison that only ever looked at a pair would pass everything else here.

Exit codes: 0 parity holds, 1 the entrypoints diverged, 2 the check could not run.
"""
import os
import re
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

# name, tag (as passed to the API), entrypoint, mixin class, metadata file.
LOADERS = [
    ("Fabric", "fabric",
     "fabric/src/main/java/day/alacraft/alascreen/fabric/AlaScreenFabric.java",
     "fabric/src/main/java/day/alacraft/alascreen/fabric/mixin/ScreenshotMixin.java",
     "fabric/src/main/resources/fabric.mod.json"),
    ("NeoForge", "neoforge",
     "neoforge/src/main/java/day/alacraft/alascreen/neoforge/AlaScreenNeoForge.java",
     "neoforge/src/main/java/day/alacraft/alascreen/neoforge/mixin/ScreenshotMixin.java",
     "neoforge/src/main/resources/META-INF/neoforge.mods.toml"),
    ("Forge", "forge",
     "forge/src/main/java/day/alacraft/alascreen/forge/AlaScreenForge.java",
     "forge/src/main/java/day/alacraft/alascreen/forge/mixin/ScreenshotMixin.java",
     "forge/src/main/resources/META-INF/mods.toml"),
]

# Forge names its mixin config in the jar manifest, written by this build script.
FORGE_BUILD = "forge/build.gradle"

# Steps each entrypoint has to perform. Not one of them is enforced by the
# compiler: dropping any leaves the mod building and apparently working.
REQUIRED_CALLS = [
    ("Config.load(", "the config is never read, so player settings are ignored"),
    ("new UploadHistory(", "no history, so [delete] stops working after a restart"),
    ("new ShareController(", "nothing handles the keypress"),
    ("CommandTree.build(", "the command tree is not registered, so /alascreen does not exist"),
    ("service.warmUp()", "limits are never fetched, so uploads are refused instead of downscaled"),
    ("consumeClick()", "the key is never polled, so pressing it does nothing"),
    ("onShareKey(", "the keypress leads nowhere"),
    ("useShareKey(", "the plaque cannot name the share key, so it tells a bound key it is unbound"),
    ("clientTick(", "the plaque's texture is never released, leaking native memory on every world exit"),
    ("buildApi(", "there is no API client, so there is nowhere to upload"),
]

# Objects whose methods are shared logic, so a call on one of them belongs on
# every side. Instance names and type names both appear because the entrypoints
# use a mix of the two.
#
# This list is kept honest by check_owner_list_current(): a shared type imported
# by an entrypoint but missing here fails the run, so the list cannot quietly
# fall behind the code it is supposed to cover.
SHARED_OWNERS = {
    "service", "api", "controller", "config",
    "AlaScreen", "BuildInfo", "Config", "UploadService",
    "AlaScreenApi", "UploadHistory", "CommandTree", "ShareController",
}

CALL_PATTERN = re.compile(r"(?<![A-Za-z0-9_])([A-Za-z_][A-Za-z0-9_]*)\s*\.\s*([a-zA-Z_][A-Za-z0-9_]*)\s*\(")
IMPORT_PATTERN = re.compile(r"^import\s+day\.alacraft\.alascreen\.(?:[a-z0-9_]+\.)*([A-Z][A-Za-z0-9_]*)\s*;", re.M)

failures = []
notes = []


def reject_text_blocks(source, where):
    """Refuse to scan a file containing a Java text block.

    `strip_comments` reads `\"\"\"` as an empty literal followed by the start of a
    new one, so everything after it is mis-parsed - and the dangerous direction
    is silent: calls swallowed into a phantom literal simply stop being
    compared, and the check reports agreement it never established.

    There are none in this codebase today. Stopping with a clear message is the
    honest response to the day someone adds one; teaching the scanner text
    blocks the day it is actually needed beats carrying untested code for it now.
    """
    if '\"\"\"' in source:
        print("FATAL: %s contains a Java text block, which this scanner cannot parse "
              "correctly. Teach strip_comments about text blocks before relying on "
              "this check again." % where, file=sys.stderr)
        sys.exit(2)


def strip_comments(source):
    """Remove comments from Java source without touching string literals.

    Without this the whole check is defeated by two slashes: a commented-out
    `// service.warmUp();` still CONTAINS the substring being searched for, so a
    plain `in` test happily counts a call that no longer happens. The mutation
    suite caught exactly that on its first run.

    The naive fix breaks the opposite way. `"https://alacraft.day"` is not a
    comment, and eating the rest of that line would delete real code. So literal
    state is tracked properly here, escapes included.
    """
    out = []
    i = 0
    n = len(source)
    while i < n:
        c = source[i]
        nxt = source[i + 1] if i + 1 < n else ""

        if c == '"' or c == "'":
            quote = c
            out.append(c)
            i += 1
            while i < n:
                if source[i] == "\\":          # escape: skip the pair as a unit
                    out.append("  ")
                    i += 2
                    continue
                out.append(source[i])
                if source[i] == quote:
                    i += 1
                    break
                i += 1
            continue

        if c == "/" and nxt == "/":
            while i < n and source[i] != "\n":
                i += 1
            continue

        if c == "/" and nxt == "*":
            i += 2
            while i < n - 1 and not (source[i] == "*" and source[i + 1] == "/"):
                if source[i] == "\n":
                    out.append("\n")
                i += 1
            i += 2
            continue

        out.append(c)
        i += 1
    return "".join(out)


def _selftest():
    """Test the scanner and the comparisons everything else rests on.

    A broken `strip_comments` does not start failing this check - it starts
    passing it. That is why the self-test always runs instead of hiding behind
    a flag.
    """
    cases = [
        ("a(); // b();", "a()", "b()"),
        ("/* c(); */ d();", "d()", "c()"),
        ('String u = "https://x"; // e();', '"https://x"', "e()"),
        # An escaped quote must not close the literal. This case breaks in both
        # directions if it does: everything after would fall into a new literal,
        # so f() would survive (its comment unrecognised) and g() would vanish
        # (swallowed by the literal).
        ('String q = "a\\""; // f();\n g();', "g()", "f()"),
    ]
    for source, must_keep, must_drop in cases:
        cleaned = strip_comments(source)
        if must_keep not in cleaned or must_drop in cleaned:
            print("FATAL: strip_comments is broken on %r -> %r" % (source, cleaned), file=sys.stderr)
            sys.exit(2)

    # The call extractor needs the same treatment, and for the same reason: an
    # extractor that finds nothing reports "identical" and waves every
    # divergence through. It shipped broken once - a mangled escape left a
    # literal backspace in the pattern, so it matched nothing and said the
    # loaders agreed.
    sample = "service.warmUp(); api.close(); other.thing(); config.load();"
    found = shared_calls(sample)
    if not {"service.warmUp", "api.close"} <= found or "other.thing" in found:
        print("FATAL: shared_calls is broken - got %r" % sorted(found), file=sys.stderr)
        sys.exit(2)

    # The comparisons themselves, on three entrypoints where only the THIRD lost
    # a call. A comparison that looked only at the first two would pass these
    # samples - which is exactly the mistake they exist to catch.
    complete = "service.warmUp(); api.close(); x.consumeClick();"
    third = "service.warmUp(); x.consumeClick();"
    divergent = compare_call_sets({"A": complete, "B": complete, "C": third})
    if not any("api.close" in line and line.endswith("not on C") for line in divergent):
        print("FATAL: compare_call_sets misses a call lost by the third loader - got %r" % divergent,
              file=sys.stderr)
        sys.exit(2)
    if compare_call_sets({"A": complete, "B": complete, "C": complete}):
        print("FATAL: compare_call_sets reports a divergence between identical sources", file=sys.stderr)
        sys.exit(2)
    missing = compare_required({"A": complete, "B": complete, "C": "service.warmUp(); api.close();"},
                               [("consumeClick()", "test")])
    if missing != ["C never calls consumeClick() - test"]:
        print("FATAL: compare_required misses a step lost by the third loader - got %r" % missing,
              file=sys.stderr)
        sys.exit(2)


def read(relative):
    path = os.path.join(ROOT, relative)
    if not os.path.exists(path):
        print("FATAL: missing %s - nothing to check" % relative, file=sys.stderr)
        sys.exit(2)
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def compare_required(sources, required):
    """Each step in `required` must be in EVERY source. Returns failure lines."""
    lines = []
    for call, consequence in required:
        for name, source in sources.items():
            if call not in source:
                lines.append("%s never calls %s - %s" % (name, call, consequence))
    return lines


def check_shared_calls(sources):
    failures.extend(compare_required(sources, REQUIRED_CALLS))


def shared_calls(source):
    """Every method called on a shared object, as "owner.method"."""
    return {owner + "." + method
            for owner, method in CALL_PATTERN.findall(source)
            if owner in SHARED_OWNERS}


def compare_call_sets(sources):
    """Every shared call some entrypoint makes and another does not. Returns failure lines."""
    calls = {name: shared_calls(source) for name, source in sources.items()}
    union = set().union(*calls.values())
    lines = []
    for call in sorted(union):
        has = [name for name in sources if call in calls[name]]
        lacks = [name for name in sources if call not in calls[name]]
        if lacks:
            lines.append("%s() happens on %s but not on %s" % (call, ", ".join(has), ", ".join(lacks)))
    return lines


def check_shared_call_sets(sources):
    """The entrypoints must call the same things on the shared objects.

    Unlike REQUIRED_CALLS this needs no foresight: anything one loader does to
    the shared logic and another does not shows up here on its own. That is the
    difference between guarding the steps someone listed and guarding the steps
    that exist.
    """
    lines = compare_call_sets(sources)
    failures.extend(lines)

    if not lines:
        first = next(iter(sources.values()))
        notes.append("shared calls compared: %d, identical on all %d loaders"
                     % (len(shared_calls(first)), len(sources)))


def check_owner_list_current(raw_sources):
    """Keep SHARED_OWNERS from falling behind the code.

    A new shared type used by an entrypoint but absent from the list would be
    excluded from the comparison above - silently, and in the direction that
    makes the check pass. So an import that is not covered fails the run.

    Imports are read from the RAW source: they sit above the class and are not
    affected by comment stripping, and reading them here rather than guessing
    from usage is what makes this exact rather than approximate.
    """
    imported = set()
    for raw in raw_sources.values():
        imported |= set(IMPORT_PATTERN.findall(raw))
    uncovered = imported - SHARED_OWNERS

    for name in sorted(uncovered):
        failures.append(
            "%s is imported from the shared modules but is not in SHARED_OWNERS - "
            "calls on it are not being compared between loaders" % name)


def check_default_key(sources):
    # InputConstants, never GLFW: 26.3 dropped GLFW for SDL3, and the key codes
    # are compile-time constants, so only the named constant stays correct on
    # both Minecraft versions.
    pattern = re.compile(r"\bInputConstants\.KEY_([A-Z0-9_]+)")
    keys = {name: set(pattern.findall(source)) for name, source in sources.items()}

    if not all(keys.values()):
        failures.append("could not find a default key on %s"
                        % ", ".join(name for name, found in keys.items() if not found))
        return

    if len({frozenset(found) for found in keys.values()}) > 1:
        failures.append("default key diverged: %s"
                        % ", ".join("%s %s" % (name, sorted(found)) for name, found in keys.items()))
    else:
        notes.append("default key: %s" % sorted(next(iter(keys.values())))[0])


def check_loader_tags(sources):
    # Equality would be a defect here, not parity. Quoted, so the match is exact:
    # "forge" is a substring of neoforge, but '"forge"' is not one of '"neoforge"'.
    for name, tag, _, _, _ in LOADERS:
        source = sources[name]
        if '"%s"' % tag not in source:
            failures.append('%s does not pass the "%s" tag - upload stats would lie' % (name, tag))
        for _, other, _, _, _ in LOADERS:
            if other != tag and '"%s"' % other in source:
                failures.append('the "%s" tag was copied into the %s entrypoint' % (other, name))


def toml_lines(text):
    """The lines of a TOML file that are not comments: a commented-out key is not set."""
    return "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))


def check_mixins():
    for name, tag, _, mixin, _ in LOADERS:
        config = "%s/src/main/resources/alascreen.mixins.json" % tag
        if not os.path.exists(os.path.join(ROOT, mixin)):
            failures.append("missing %s mixin class %s - F2 would stop offering [share]" % (name, mixin))
        if not os.path.exists(os.path.join(ROOT, config)):
            failures.append("missing %s mixin config %s - the mixin would not apply, silently" % (name, config))

    # Each loader looks for the config in its own place; one that is not
    # declared there simply never applies.
    #
    # The match has to run to the closing quote: a substring test would also
    # accept "alascreen.mixins.json.disabled", a file the loader cannot find.
    declared = re.compile(r'"alascreen\.mixins\.json"')
    metas = {name: read(meta) for name, _, _, _, meta in LOADERS}

    if not declared.search(toml_lines(metas["NeoForge"])):
        failures.append("mixin not declared in neoforge.mods.toml - it would never apply, without an error")
    if not declared.search(metas["Fabric"]):
        failures.append("mixin not declared in fabric.mod.json")

    # Forge: the MixinConfigs manifest attribute, named in forge/build.gradle.
    # Comments are stripped first (Groovy shares Java's comment syntax), and the
    # config name must again be exact to its closing quote.
    forge_build = strip_comments(read(FORGE_BUILD))
    named = re.search(r'def\s+mixinConfig\s*=\s*"\$\{mod_id\}\.mixins\.json"', forge_build)
    attribute = re.search(r"attributes\(\s*'MixinConfigs'\s*:\s*mixinConfig\s*\)", forge_build)
    if not named or not attribute:
        failures.append("Forge mixin config is not named in the jar manifest (MixinConfigs in forge/build.gradle)"
                        " - Forge ignores [[mixins]], so the mixin would never apply")


def check_client_only():
    metas = {name: read(meta) for name, _, _, _, meta in LOADERS}
    if '"environment": "client"' not in metas["Fabric"]:
        failures.append("fabric.mod.json does not declare environment=client")
    if 'side = "CLIENT"' not in toml_lines(metas["NeoForge"]):
        failures.append("neoforge.mods.toml does not declare side=CLIENT")
    if not re.search(r"^\s*clientSideOnly\s*=\s*true\s*$", toml_lines(metas["Forge"]), re.M):
        failures.append("Forge mods.toml does not declare clientSideOnly = true"
                        " - a dedicated server would construct the mod and crash on its key mapping")


def main():
    _selftest()

    # Comments are dropped first: commented-out code does not run, and counting
    # it as a call would be guarding nothing.
    raw_sources = {}
    sources = {}
    for name, _, entry, _, _ in LOADERS:
        raw_sources[name] = read(entry)
        reject_text_blocks(raw_sources[name], entry)
        sources[name] = strip_comments(raw_sources[name])

    check_shared_calls(sources)
    check_shared_call_sets(sources)
    check_owner_list_current(raw_sources)
    check_default_key(sources)
    check_loader_tags(sources)
    check_mixins()
    check_client_only()

    for note in notes:
        print("  %s" % note)

    if failures:
        print()
        print("The entrypoints have diverged:")
        for failure in failures:
            print("  FAIL  %s" % failure)
        print()
        print("A mod whose loaders disagree is several mods sharing a name.")
        sys.exit(1)

    print("  shared steps checked: %d on %d loaders" % (len(REQUIRED_CALLS), len(LOADERS)))
    print()
    print("Loaders agree.")


if __name__ == "__main__":
    main()
