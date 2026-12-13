#!/usr/bin/env python3
"""env-check: does .env.example still match what the code reads?

Scans the source for environment variables the code reads, compares them with
the ones documented in .env.example, and reports both directions: what the
code needs and nobody wrote down, and what is documented and nothing reads.
Read-only, standard library only.

    python3 env_check.py                # the repo you are standing in
    python3 env_check.py path/to/repo
    python3 env_check.py --env-file .env.sample --ignore CI,GITHUB_ACTIONS --json

Exit codes: 0 the two lists agree, 1 they do not, 2 no env file or a bad path.
"""

import json
import os
import re
import sys

MATCH, DRIFT, ERROR = 0, 1, 2

ENV_FILE_NAMES = (".env.example", ".env.sample", ".env.template", ".env.dist", "env.example")

SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", ".tox", ".mypy_cache",
             ".pytest_cache", "dist", "build", "vendor", ".next", "target", ".idea", ".vscode"}

SKIP_SUFFIXES = (".pyc", ".png", ".jpg", ".jpeg", ".gif", ".svg", ".ico", ".pdf", ".zip",
                 ".gz", ".whl", ".so", ".dylib", ".dll", ".woff", ".woff2", ".ttf", ".lock")

NAME = r"[A-Za-z_][A-Za-z0-9_]*"

# One entry per ecosystem: (file suffixes, patterns that capture a literal name).
READERS = {
    "python": ((".py",), [
        re.compile(r"os\.environ(?:\.get)?\s*[\[(]\s*[\"'](" + NAME + r")[\"']"),
        re.compile(r"os\.getenv\s*\(\s*[\"'](" + NAME + r")[\"']"),
        re.compile(r"os\.environ\.setdefault\s*\(\s*[\"'](" + NAME + r")[\"']"),
    ]),
    "javascript": ((".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs"), [
        re.compile(r"process\.env\.(" + NAME + r")\b"),
        re.compile(r"process\.env\[\s*[\"'](" + NAME + r")[\"']\s*\]"),
    ]),
    "go": ((".go",), [
        re.compile(r"os\.Getenv\s*\(\s*\"(" + NAME + r")\""),
    ]),
    "ruby": ((".rb",), [
        re.compile(r"ENV(?:\.fetch)?\s*[\[(]\s*[\"'](" + NAME + r")[\"']"),
    ]),
    "java": ((".java", ".kt"), [
        re.compile(r"System\.getenv\s*\(\s*\"(" + NAME + r")\""),
    ]),
}

# A read whose name is not a literal cannot be checked, and saying so is better
# than silently leaving it out of the "missing" list.
DYNAMIC = {
    ".py": re.compile(r"os\.environ\s*\[\s*[A-Za-z_]|os\.getenv\s*\(\s*[A-Za-z_]"),
    ".js": re.compile(r"process\.env\s*\[\s*[A-Za-z_]"),
    ".ts": re.compile(r"process\.env\s*\[\s*[A-Za-z_]"),
}

SUFFIX_TO_LANGUAGE = {}
for language, (suffixes, _) in READERS.items():
    for suffix in suffixes:
        SUFFIX_TO_LANGUAGE[suffix] = language


class EnvProblem(Exception):
    """The folder, or the env file, could not be read."""


def read_env_file(path):
    """Return the variable names declared in an env file, in file order."""
    names = []
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            for raw in handle:
                line = raw.strip()
                if not line or line.startswith("#"):
                    continue
                if line.startswith("export "):
                    line = line[len("export "):].strip()
                if "=" not in line:
                    continue
                name = line.split("=", 1)[0].strip()
                if re.fullmatch(NAME, name) and name not in names:
                    names.append(name)
    except FileNotFoundError:
        raise EnvProblem("%s: no such file" % path)
    except OSError as err:
        raise EnvProblem("%s: %s" % (path, err))
    return names


def find_env_file(root):
    for name in ENV_FILE_NAMES:
        candidate = os.path.join(root, name)
        if os.path.isfile(candidate):
            return candidate
    return None


def source_files(root):
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        for name in sorted(filenames):
            if name.lower().endswith(SKIP_SUFFIXES):
                continue
            yield os.path.join(dirpath, name)


def scan(root, env_path, ignore=()):
    declared = read_env_file(env_path)
    used = {}          # name -> ["path:line", ...]
    dynamic = []       # "path:line"
    scanned = 0

    for path in source_files(root):
        suffix = os.path.splitext(path)[1]
        language = SUFFIX_TO_LANGUAGE.get(suffix)
        if language is None:
            continue
        try:
            with open(path, encoding="utf-8", errors="replace") as handle:
                lines = handle.readlines()
        except OSError:
            continue
        scanned += 1
        relative = os.path.relpath(path, root)
        for number, line in enumerate(lines, 1):
            for pattern in READERS[language][1]:
                for name in pattern.findall(line):
                    used.setdefault(name, []).append("%s:%d" % (relative, number))
            marker = DYNAMIC.get(suffix)
            if marker and marker.search(line):
                dynamic.append("%s:%d" % (relative, number))

    ignored = set(ignore)
    declared_set = set(declared)
    missing = sorted(name for name in used if name not in declared_set and name not in ignored)
    unused = [name for name in declared if name not in used and name not in ignored]

    def sites(name):
        places = used[name]
        shown = places[:3]
        if len(places) > len(shown):
            shown.append("and %d more" % (len(places) - len(shown)))
        return shown

    result = {
        "repo": root,
        "env_file": os.path.relpath(env_path, root),
        "declared": len(declared),
        "files_scanned": scanned,
        "missing": [{"name": name, "sites": sites(name)} for name in missing],
        "unused": unused,
        "dynamic": dynamic,
        "counts": {"missing": len(missing), "unused": len(unused), "dynamic": len(dynamic)},
    }
    return result


def render(result):
    out = ["env-check: %s" % result["repo"],
           "  %s declares %d variable%s; %d source file%s read the environment"
           % (result["env_file"], result["declared"],
              "" if result["declared"] == 1 else "s",
              result["files_scanned"], "" if result["files_scanned"] == 1 else "s")]

    if result["missing"]:
        out.append("")
        out.append("Read by the code, missing from %s: %d"
                   % (result["env_file"], len(result["missing"])))
        for row in result["missing"]:
            out.append("  %-28s %s" % (row["name"], ", ".join(row["sites"])))
    if result["unused"]:
        out.append("")
        out.append("In %s, read by nothing: %d" % (result["env_file"], len(result["unused"])))
        for name in result["unused"]:
            out.append("  %s" % name)
    if result["dynamic"]:
        out.append("")
        out.append("Read with a computed name, so not checked: %d" % len(result["dynamic"]))
        for place in result["dynamic"][:10]:
            out.append("  %s" % place)
        if len(result["dynamic"]) > 10:
            out.append("  ... and %d more" % (len(result["dynamic"]) - 10))

    if not (result["missing"] or result["unused"]):
        out.append("")
        out.append("They agree: everything the code reads is documented, and nothing documented")
        out.append("is unread.")
    return "\n".join(out)


def main(argv):
    path, env_path, as_json, ignore = None, None, False, []
    args = argv[1:]
    i = 0
    while i < len(args):
        arg = args[i]
        if arg == "--json":
            as_json = True
            i += 1
        elif arg in ("-h", "--help"):
            print(__doc__.strip())
            return MATCH
        elif arg in ("--env-file", "--ignore") and i + 1 < len(args):
            if arg == "--env-file":
                env_path = args[i + 1]
            else:
                ignore.extend(name.strip() for name in args[i + 1].split(",") if name.strip())
            i += 2
        elif arg.startswith("-"):
            print("unknown option: %s" % arg, file=sys.stderr)
            return ERROR
        else:
            path = arg
            i += 1

    root = os.path.abspath(path or ".")
    if not os.path.isdir(root):
        print("env-check: %s is not a folder" % root, file=sys.stderr)
        return ERROR

    if env_path is None:
        found = find_env_file(root)
        if found is None:
            print("env-check: no %s in %s" % (" or ".join(ENV_FILE_NAMES[:4]), root),
                  file=sys.stderr)
            print("  Write one down (or pass --env-file) before asking whether it matches.",
                  file=sys.stderr)
            return ERROR
        env_path = found
    elif not os.path.isabs(env_path):
        env_path = os.path.join(root, env_path)

    try:
        result = scan(root, env_path, ignore)
    except EnvProblem as err:
        print("env-check: %s" % err, file=sys.stderr)
        return ERROR

    if as_json:
        print(json.dumps(result, indent=2))
    else:
        print(render(result))
    return DRIFT if (result["missing"] or result["unused"]) else MATCH


if __name__ == "__main__":
    sys.exit(main(sys.argv))
