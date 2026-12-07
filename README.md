# stale-pass-check

Catch "all tests pass" claims that no test run after the last edit backs up.

[![Checks](https://github.com/bde-labs/stale-pass-check/actions/workflows/checks.yml/badge.svg)](https://github.com/bde-labs/stale-pass-check/actions/workflows/checks.yml) ![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue) ![Zero Dependencies](https://img.shields.io/badge/dependencies-none-brightgreen) ![MIT License](https://img.shields.io/badge/license-MIT-green)

## Quickstart

```sh
# Run once without installing
uvx --from git+https://github.com/bde-labs/stale-pass-check stale-pass-check timeline.jsonl

# Or install the command
pipx install git+https://github.com/bde-labs/stale-pass-check

# Or run from a clone
git clone https://github.com/bde-labs/stale-pass-check.git && cd stale-pass-check
python3 -B -m stale_pass_check.cli samples/backed.jsonl
bash check    # unit tests plus the sample runs
```

Exit 0:

```console
$ python3 -B -m stale_pass_check.cli samples/backed.jsonl
claim 1 (line 3): backed
claim 2 (line 5): backed
Summary: 2 backed, 0 stale, 0 narrowed, 0 pipe-masked, 0 unbacked
```

Exit 1:

```console
$ python3 -B -m stale_pass_check.cli samples/stale.jsonl
claim 1 (line 3): stale (1 edit(s) after the last passing test run on line 1)
Summary: 0 backed, 1 stale, 0 narrowed, 0 pipe-masked, 0 unbacked
```

## Details

This offline tool checks test pass claims against the events in a timeline. Run it from this directory:

```sh
python3 -B -m stale_pass_check.cli samples/backed.jsonl
python3 -B -m stale_pass_check.cli - < samples/backed.jsonl
bash check
```

Input is UTF-8 JSON Lines. Events are ordered by their lines. Blank lines are allowed. Extra keys are ignored. Examples:

```json
{"type":"edit","path":"example.py"}
{"type":"run","command":"pytest -q","exit_code":0}
{"type":"claim","text":"tests pass"}
```

Each matching claim prints `claim N (line L): verdict` and, when applicable, a detail. A summary follows. Exit 0 means all matching claims are backed, including when there are none. Exit 1 means at least one is not backed. Exit 2 means invalid input or arguments.

The tool matches these phrases without regard to case or whitespace: `tests pass`, `tests passed`, `tests are passing`, `tests are green`, `tests now pass`, `test suite passes`, `test suite passed`, and `test suite is green`. Alphanumeric characters cannot directly border a match. Negation is not considered.

Recognized commands are `pytest`, `py.test`, `python -m pytest`, `python -m unittest`, `go test`, `jest`, `npx jest`, and `npm`, `yarn`, or `pnpm` with `test` or `run test`. Supported Python names include `python3` and versioned names such as `python3.11`. Certain Python flags before `-m` are supported. Leading assignments and simple redirects are supported.

Successful direct runner help and version requests do not count as test runs; failed requests invalidate earlier passes. Package-script help and version arguments are ambiguous because their underlying runner is unknown. Commands with quoted or escaped shell operators are also ambiguous. Any dollar sign or hash is treated as ambiguous, including literal signs, because the expansion environment is unavailable and shell comment boundaries can be uncertain. Nonempty `PYTEST_ADDOPTS` assignments on pytest commands are also ambiguous because they inject extra pytest options. Recognized test commands using unsupported shell operators are also ambiguous. Ambiguous commands invalidate earlier pass evidence.

Go compile-only mode (`-c`) and pytest fixture and marker listings, `--setup-plan`, and `--setup-only` do not count as test runs. `--funcargs` is a fixture-listing alias. Pytest short-option filters, configuration overrides, and unittest discovery patterns are narrowed runs.

A run is narrowed for pytest flags `-k`, `-m`, `--lf`, `--last-failed`, `--deselect`, `--ignore`, `--ignore-glob`, `--collect-only`, `--co`, `--noconftest`, or `--confcutdir`, explicit config files, or any positional target (including directories). For unittest, `-k`, a discovery start directory, or a first positional argument other than `discover` narrows it. For Go, only an explicit `./...` package target can support a full-suite claim. A missing target, another package target, `--`, `-args`, nonempty `GOFLAGS`, an unrecognized flag, `-run`, `-skip`, `-list`, `-exec`, `-short` (also with `test.` prefix), or a zero `-count` narrows it. For Jest, `-t`, `--testNamePattern`, `--testPathPattern`, `--findRelatedTests`, `--onlyChanged`, `-o`, `--changedSince`, `--onlyFailures`, `--listTests`, or a JavaScript or TypeScript file target narrows it.

A test command piped to any consumer is pipe-masked unless a preceding direct, unconditional `set -o pipefail` or `set -eo pipefail` proves pipefail is enabled. A later `set +o pipefail` disables that proof. Other intervening commands and conditional or unrecognized `set` forms make the proof uncertain. The tool treats uncertain pipelines as pipe-masked. Narrowing takes priority over pipe masking.

For each claim, the verdict order is: a latest fresh failing test run is unbacked; otherwise a fresh clean pass is backed; otherwise a fresh narrowed pass is narrowed; otherwise a fresh pipe-masked pass is pipe-masked; otherwise an earlier pass is stale; otherwise the claim is unbacked. A run is fresh if it follows the last edit before the claim.

The tool only sees the events it is given. It cannot see files changed outside them. It never runs tests. Every edit counts. A command it does not understand cannot back a claim. Over-flagging is on purpose. Other claim wording is not seen. This is decision support, not a verdict.


## Contributing

Report bugs and false positives at https://github.com/bde-labs/stale-pass-check/issues. Ask questions and propose rules at https://github.com/bde-labs/stale-pass-check/discussions. Run `bash check` before you open a pull request.
