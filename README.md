# env-check

![tests](https://github.com/coldstartkits/env-check/actions/workflows/tests.yml/badge.svg)

The app will not start for the new person because the variable it needs was never written down. Or `.env.example` lists twelve variables and three of them have not been read since 2023.

For anyone onboarding onto a codebase, or handing one to an agent, who needs to know which environment variables actually exist. The code is the truth; `.env.example` is what everyone reads, and the two drift apart in both directions.

```
python3 env_check.py
```

```
env-check: /home/you/project
  .env.example declares 3 variables; 4 source files read the environment

Read by the code, missing from .env.example: 3
  CACHE_TTL_SECONDS            src/cache.py:5
  REDIS_URL                    src/cache.py:4
  SENTRY_DSN                   web/app.js:1

In .env.example, read by nothing: 1
  STRIPE_WEBHOOK_SECRET
```

Exit codes: `0` the two lists agree, `1` they do not, `2` no env file was found or the folder could not be read. `--env-file .env.sample` to point at a different file, `--ignore CI,GITHUB_ACTIONS` for names your platform supplies, `--json` for machines.

Run `./demo.sh` for the project above, built in a temp directory.

Two limits, on the first screen: it reads code patterns, not language semantics, so a variable whose name is computed at runtime is flagged as unchecked rather than compared; and it does not know what your platform injects, which is why `--ignore` exists.

## What it reads

- **Python**: `os.environ["X"]`, `os.environ.get("X")`, `os.getenv("X")`, `os.environ.setdefault("X", ...)`
- **JavaScript and TypeScript**: `process.env.X`, `process.env["X"]`
- **Go**: `os.Getenv("X")`
- **Ruby**: `ENV["X"]`, `ENV.fetch("X")`
- **Java and Kotlin**: `System.getenv("X")`

Declared variables come from `.env.example`, `.env.sample`, `.env.template`, `.env.dist` or `env.example`, whichever is found first. Comments, blank lines, `export ` and quoted values are handled; only the names are compared.

## What it does not do

- **It does not run anything or load your environment.** It compares two lists: names the source mentions, names the env file declares.
- **A computed name cannot be checked.** `os.environ[os.environ["KEY_NAME"]]` is reported under "read with a computed name" instead of being guessed at.
- **It does not know what your platform provides.** `CI`, `PORT` on some hosts, `GITHUB_ACTIONS` and friends are real variables that belong in no env file. They will show up as missing until you `--ignore` them, which is the honest default: this tool cannot tell your infrastructure from a bug.
- **Values, defaults and required-ness are out of scope.** It never looks at what a variable is set to, so it cannot tell you which are secrets or which have no default.
- **Shell scripts, YAML, Dockerfiles and templates are not read.** `$VAR` in a shell script is a different pattern with too many false positives, so those files are skipped rather than half-covered.
- **One env file at a time.** If you keep a `.env.example` per service, run it per service.

## Free, and no product behind it

This is the whole tool, not a sample of one. There is nothing to buy, no account and no email. It is the check we run before handing a repository to someone else, published under the MIT licence because a stale env example is a small thing that costs everyone an afternoon.

## Tests

```
python3 -m unittest discover -s tests
```

25 tests. They build small projects in a temp directory and cover each language pattern, the env file parsing (comments, blanks, `export`, quoted values, `ENV.fetch` with a default), a computed name being flagged rather than guessed, `--ignore` removing a name from both lists, `node_modules` and `.git` being skipped, and every exit code.

Requires Python 3.8 or newer. No dependencies, no build step.

## Licence

MIT, see `LICENSE`.
