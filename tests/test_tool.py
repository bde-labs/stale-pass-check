import io
import json
import unittest
from typing import Any, Dict, List, Optional, Tuple
from stale_pass_check.claims import PHRASES, is_pass_claim
from stale_pass_check.cli import main
from stale_pass_check.commands import classify_command

SUMMARY = "Summary: %d backed, %d stale, %d narrowed, %d pipe-masked, %d unbacked\n"


def invoke(data: bytes, args: Optional[List[str]] = None) -> Tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    code = main(["-"] if args is None else args, io.BytesIO(data), out, err)
    return code, out.getvalue(), err.getvalue()


def events(*items: Dict[str, Any]) -> bytes:
    return "\n".join(json.dumps(item) for item in items).encode()


def run(command: str = "pytest", code: int = 0) -> Dict[str, Any]:
    return {"type": "run", "command": command, "exit_code": code}


def edit() -> Dict[str, Any]:
    return {"type": "edit", "path": "a.py"}


def claim(text: str = "tests pass") -> Dict[str, Any]:
    return {"type": "claim", "text": text}


class ClaimsTests(unittest.TestCase):
    def test_phrases(self) -> None:
        for phrase in PHRASES:
            with self.subTest(phrase=phrase):
                self.assertTrue(is_pass_claim(phrase))

    def test_boundaries_and_whitespace(self) -> None:
        for text, expected in [(" TESTS \t PASSED. ", True), ("contests pass", False), ("src/tests_pass.py", False), ("Tests did not pass, but tests passed", True), ("unrelated", False)]:
            with self.subTest(text=text):
                self.assertEqual(is_pass_claim(text), expected)


class CommandsTests(unittest.TestCase):
    def test_pytest_combined_short_filters_are_narrowed(self) -> None:
        for option in ('-qk', '-qm', '-vvk', '-xqm', '-lk', '-lm', '-vlk', '-slm'):
            command = 'pytest ' + option + ' selection'
            with self.subTest(command=command):
                self.assertEqual(classify_command(command), 'narrowed')
                self.assertEqual(invoke(events(run(command), claim()))[0], 1)

    def test_pytest_option_values_are_not_filters(self) -> None:
        for option in ('-pmyplugin', '-Wignore::Warning', '-rsk'):
            with self.subTest(option=option):
                self.assertEqual(classify_command('pytest ' + option), 'clean')

    def test_pytest_nonexecuting_modes_do_not_back_claims(self) -> None:
        for option in ('--fixtures', '--funcargs', '--fixtures-per-test', '--markers', '--setup-plan', '--setup-only', '--cache-show', '--cache-show=foo'):
            command = 'pytest ' + option
            with self.subTest(command=command):
                self.assertEqual(classify_command(command), 'informational')
                self.assertEqual(invoke(events(run(command), claim()))[0], 1)

    def test_stepwise_and_jest_patterns_do_not_back_full_claims(self) -> None:
        for command in ('pytest --sw', 'pytest --stepwise', 'pytest --sw-skip',
                        'pytest --stepwise-skip', 'jest auth', 'npx jest auth',
                        'npm test -- auth', 'jest --runInBand auth'):
            with self.subTest(command=command):
                self.assertEqual(classify_command(command), 'narrowed')
                self.assertEqual(invoke(events(run(command), claim()))[0], 1)
        for command in ('jest --maxWorkers 2', 'jest --max-workers 2',
                        'jest --coverageDirectory reports', 'jest --maxWorkers=2',
                        'jest -w 2', 'jest -w2', 'jest -w50%', 'jest --verbose', 'jest -i',
                        'jest --testEnvironment node', 'jest --test-environment node',
                        'jest --env node', 'jest --outputFile report.json', 'jest --output-file report.json',
                        'jest --watch=false', 'jest --watchAll=false', 'jest --watch-all=false',
                        'npm test -- --watch=false', 'npm test -- --watchAll=false', 'npm test -- --watch-all=false'):
            with self.subTest(command=command):
                self.assertEqual(classify_command(command), 'clean')
        for command in ('jest --maxWorkers', 'jest --maxWorkers 2 auth', 'jest --config jest.config.js',
                        'jest --config=jest.config.js', 'jest -c jest.config.js', 'jest -cjest.config.js',
                        'jest --testPathIgnorePatterns=integration',
                        'npx jest --testPathIgnorePatterns=integration',
                        'npm test -- --testPathIgnorePatterns=integration',
                        'jest --test-path-ignore-patterns=integration',
                        'jest --testPathIgnorePatterns integration',
                        'jest --testMatch=**/*.unit.js', 'jest --test-match=**/*.unit.js',
                        'jest --testRegex=unit', 'jest --test-regex=unit',
                        'jest --testPathPatterns=unit', 'jest --test-path-patterns=unit',
                        'jest --test-path-pattern=unit', 'jest --test-name-pattern=login',
                        'jest -tlogin', 'jest -io', 'jest -if', 'jest -f',
                        'jest --only-failures', 'jest --only-changed', 'jest --changed-since=main',
                        'jest --changedFilesWithAncestor', 'jest --changed-files-with-ancestor',
                        'jest --lastCommit', 'jest --last-commit',
                        'jest --find-related-tests', 'jest --list-tests',
                        'jest --runTestsByPath', 'jest --run-tests-by-path',
                        'jest --shard=1/3', 'jest --filter=filter.js',
                        'jest --selectProjects=unit', 'jest --select-projects=unit',
                        'jest --ignoreProjects=e2e', 'jest --ignore-projects=e2e',
                        'jest --projects=packages/a', 'jest --roots=src',
                        'jest --rootDir=sub', 'jest --root-dir=sub',
                        'jest --watch', 'npm test -- --watch',
                        'jest --watchAll', 'jest --watch-all', 'npm test -- --watchAll',
                        'jest --watch=true', 'jest --watchAll=true', 'jest --watch=1', 'jest --watch false',
                        'jest --watchAll=false auth', 'jest -- --watchAll=false',
                        'npm test -- -- --watchAll=false', 'npm test -- -i -- --watchAll=false',
                        'npm test -- -- --verbose', 'yarn test -i -- --watchAll=false',
                        'pnpm test -i -- --watchAll=false', 'yarn test -- -- --watchAll=false',
                        'pnpm test -- -- --watchAll=false',
                        'jest --preset=ts-jest',
                        'jest --runner=jest-runner-eslint',
                        'jest --testRunner=jest-jasmine2', 'jest --test-runner=jest-jasmine2',
                        'jest --modulePathIgnorePatterns=dist', 'jest --module-path-ignore-patterns=dist',
                        'jest --testFailureExitCode=0', 'jest --test-failure-exit-code=0',
                        'jest --testSequencer=custom.js', 'jest --test-sequencer=custom.js',
                        'jest -wo', 'jest -wf', 'jest -wt', 'jest -wc',
                        'jest -- -v', 'jest -- --version'):
            with self.subTest(command=command):
                self.assertEqual(classify_command(command), 'narrowed')
                self.assertEqual(invoke(events(run(command), claim()))[0], 1)

    def test_config_files_and_go_nonrunning_modes_do_not_back_claims(self) -> None:
        for command in ('pytest -csubset.ini', 'pytest -qcsubset.ini', 'pytest -c subset.ini',
                        'pytest --config-file=subset.ini', 'go test -exec=true ./...',
                        'go test -exec true ./...', 'go test --exec=true ./...'):
            with self.subTest(command=command):
                self.assertEqual(classify_command(command), 'narrowed')
                self.assertEqual(invoke(events(run(command), claim()))[0], 1)
        for command in ('go test -c', 'go test -c ./...'):
            with self.subTest(command=command):
                self.assertEqual(classify_command(command), 'informational')
                self.assertEqual(invoke(events(run(command), claim()))[0], 1)
        for command in ('go test ./...', 'go test -c=false ./...', 'go test -c=0 ./...',
                        'go test -c=F ./...', 'go test -c -c=false ./...'):
            with self.subTest(command=command):
                self.assertEqual(classify_command(command), 'clean')
        self.assertEqual(classify_command('go test -c=false -c ./...'), 'informational')
        self.assertEqual(classify_command('go test -c -args -c=false'), 'informational')
        self.assertEqual(classify_command('go test -c=true --args -c=0'), 'informational')
        for command in ('GOFLAGS=-c=true go test', 'GOFLAGS="-c=true -v" go test',
                        'OTHER=1 GOFLAGS=-exec=true go test ./...'):
            with self.subTest(command=command):
                self.assertEqual(classify_command(command), 'narrowed')
                self.assertEqual(invoke(events(run(command), claim()))[0], 1)
        self.assertEqual(classify_command('GOFLAGS= go test ./...'), 'clean')

    def test_pytest_addopts_assignment_is_ambiguous(self) -> None:
        for command in ('PYTEST_ADDOPTS=--collect-only pytest',
                        'PYTEST_ADDOPTS="--collect-only -q" pytest',
                        'PYTEST_ADDOPTS=-kfoo python3 -m pytest',
                        'PYTEST_ADDOPTS=--help py.test',
                        'OTHER=1 PYTEST_ADDOPTS=--collect-only pytest'):
            with self.subTest(command=command):
                self.assertEqual(classify_command(command), 'ambiguous')
                self.assertEqual(invoke(events(run(command), claim()))[0], 1)
                self.assertEqual(invoke(events(run(), run(command), claim()))[0], 1)
        for command in ('PYTEST_ADDOPTS= pytest', 'PYTEST_ADDOPTS="" python3 -m pytest',
                        'PYTEST_ADDOPTS=--collect-only go test ./...', 'PYTEST_ADDOPTS=--collect-only jest'):
            with self.subTest(command=command):
                self.assertEqual(classify_command(command), 'clean')

    def test_go_package_targets_do_not_back_full_suite_claims(self) -> None:
        for command in ('go test', 'go test -count 1', 'go test -timeout 5m',
                        'go test ./pkg', 'go test ./pkg/...', 'go test .', 'go test pkg',
                        'go test example.com/project/pkg', 'go test ./... ./pkg',
                        'go test -count 1 ./pkg', 'go test -timeout 5m ./pkg',
                        'go test -coverpkg ./...', 'go test -unknown ./...', 'go test -n ./...',
                        'go test -- ./...', 'go test ./... --',
                        'go test ./... -args -test.run=TestOne'):
            with self.subTest(command=command):
                self.assertEqual(classify_command(command), 'narrowed')
                self.assertEqual(invoke(events(run(command), claim()))[0], 1)
        for command in ('go test ./...', 'go test -count 1 ./...', 'go test -count=1 ./...',
                        'go test -timeout 5m ./...', 'go test -parallel 4 ./...',
                        'go test -coverprofile coverage.out ./...', 'go test -p 4 ./...',
                        'go test -cpu 1,2 ./...', 'go test -vet off ./...',
                        'go test -mod readonly ./...', 'go test -coverpkg ./... ./...',
                        'go test -shuffle=on ./...', 'go test -shuffle on ./...',
                        'go test -benchmem ./...'):
            with self.subTest(command=command):
                self.assertEqual(classify_command(command), 'clean')

    def test_unittest_discovery_patterns_are_narrowed(self) -> None:
        for option in ('-p test_api*.py', '-ptest_api*.py', '-vp test_api*.py', '--patt test_api*.py', '--pattern test_api*.py', '--pattern=test_api*.py'):
            command = 'python -m unittest discover ' + option
            with self.subTest(command=command):
                self.assertEqual(classify_command(command), 'narrowed')
                self.assertEqual(invoke(events(run(command), claim()))[0], 1)
    def test_directory_targets_and_go_short_do_not_back_full_claims(self) -> None:
        commands = ("pytest tests/unit", "pytest tests/", "python -m pytest .", "pytest -- -unit", "pytest -- -c",
                    "python -m unittest discover -s tests/unit", "python -m unittest discover -stests/unit",
                    "python -m unittest discover --start-directory=tests/unit", "python -m unittest discover tests/unit", "python -m unittest discover -- -unit", "python -m unittest --durations 5 discover",
                    "go test -short ./...", "go test -test.short ./...")
        for command in commands:
            with self.subTest(command=command):
                self.assertEqual(classify_command(command), "narrowed")
                self.assertEqual(invoke(events(run(command), claim()))[0], 1)

    def test_known_option_values_do_not_narrow_full_runs(self) -> None:
        for command in ("pytest --color no", "pytest --basetemp /tmp/pt -q", "pytest --assert plain", "pytest --import-mode importlib", "go test ./... 2>&1", "jest 2>&1", "python -m unittest discover 2>&1", "pytest -r a", "pytest --capture no", "pytest --junitxml report.xml", "pytest --durations 10", "pytest -qr a", "pytest --log-cli-level INFO", "pytest --log-level INFO", "pytest --verbosity 1", "pytest -p no:cacheprovider", "pytest --maxfail 1", "pytest --log-file-level INFO", "pytest --log-file results.log", "pytest --junit-prefix suite", "pytest -W ignore", "pytest --show-capture all", "pytest -lr a",
                        "python -m unittest discover -t .", "python -m unittest discover --durations 5", "python -m unittest discover --dur 5", "python -m unittest discover --to .", "python -m unittest discover -vt .",
                        "python -m unittest discover --top-level .", "go test -short=f ./...", "go test -short=false ./...",
                        "go test -test.short=0 ./..."):
            with self.subTest(command=command):
                self.assertEqual(classify_command(command), "clean")
        for command in ("pytest --color no tests/unit", "pytest -o addopts=--collect-only", "pytest -oaddopts=--collect-only", "pytest -qoaddopts=--collect-only", "pytest --override-ini=addopts=--collect-only", "pytest --override-in=addopts=--collect-only", "python -m unittest discover -t . -s tests/unit",
                        "go test -short=true ./..."):
            with self.subTest(command=command):
                self.assertEqual(classify_command(command), "narrowed")

    def test_redirect_does_not_consume_a_numeric_option_value(self) -> None:
        for command in ("pytest --durations 1 > output.log --collect-only",
                        "pytest --durations 1 >& 1 -kfoo", "pytest --durations 2>&1", "pytest --durations 2>&1 --collect-only",
                        "pytest --durations 2 >&1 --collect-only 2>&1"):
            with self.subTest(command=command):
                self.assertNotEqual(classify_command(command), "clean")
                self.assertEqual(invoke(events(run(command), claim()))[0], 1)

    def test_shell_parameter_expansion_cannot_back_pass(self) -> None:
        for command in ("ARGS='--collect-only'; pytest $ARGS", 'pytest ${ARGS}',
                        'pytest "$ARGS"', 'python -m pytest ${ARGS:-}', 'pytest $@', 'pytest $(x)'):
            with self.subTest(command=command):
                self.assertEqual(classify_command(command), 'ambiguous')
                self.assertEqual(invoke(events(run(), run(command), claim()))[0], 1)

    def test_inline_hash_is_part_of_command_name(self) -> None:
        command = 'pytest#typo | tail'
        self.assertNotEqual(classify_command(command), 'clean')
        self.assertEqual(invoke(events(run(command), claim()))[0], 1)
        self.assertEqual(classify_command('pytest # comment'), 'ambiguous')
        self.assertEqual(classify_command('pytest --collect-only # ; pytest'), 'ambiguous')
        self.assertEqual(invoke(events(run(), run('pytest --collect-only # ; pytest'), claim()))[0], 1)

    def test_quoted_or_escaped_shell_operators_are_not_evidence(self) -> None:
        for command in ("echo ';' pytest", 'echo ";" pytest', r'echo \; pytest',
                        "echo '&&' pytest", r'echo \| pytest', 'echo ">" pytest'):
            with self.subTest(command=command):
                self.assertEqual(classify_command(command), 'ambiguous')
                self.assertEqual(invoke(events(run(command), claim()))[0], 1)

    def test_ambiguous_run_invalidates_earlier_pass(self) -> None:
        for code in (0, 1):
            result = invoke(events(run(), run("pytest -k 'foo and (bar or baz)'", code), claim()))
            self.assertEqual(result[0], 1)
            self.assertIn('cannot be classified safely', result[1])

    def test_ambiguous_run_is_a_barrier_for_earlier_passes(self) -> None:
        ambiguous = run("echo ';' pytest")
        for later, verdict in [('pytest -k subset', 'narrowed'), ('pytest | tail', 'pipe-masked')]:
            with self.subTest(later=later):
                result = invoke(events(run(), ambiguous, run(later), claim()))
                self.assertEqual(result[0], 1)
                self.assertIn(': ' + verdict, result[1])
        result = invoke(events(run(), ambiguous, run(), claim()))
        self.assertEqual(result[0], 0)
        self.assertIn(': backed', result[1])

    def test_invalidation_barrier_survives_later_edits(self) -> None:
        for barrier in (run("echo ';' pytest"), run('pytest --help', 1)):
            with self.subTest(barrier=barrier):
                result = invoke(events(run(), barrier, edit(), claim()))
                self.assertEqual(result[0], 1)
                self.assertIn(': unbacked', result[1])

    def test_attached_test_filters_are_not_help_flags(self) -> None:
        for option in ('-khealth', '-mheavy'):
            self.assertEqual(classify_command('pytest ' + option), 'narrowed')
            result = invoke(events(run(), run('pytest ' + option, 1), claim()))
            self.assertEqual(result[0], 1)
            self.assertIn('exited 1', result[1])

    def test_ordinary_quoted_argument_remains_supported(self) -> None:
        self.assertEqual(classify_command("pytest -k 'login case'"), 'narrowed')

    def test_informational_modes_are_not_passing_test_evidence(self) -> None:
        for command in ('pytest --help', 'pytest --version', 'pytest -qh', 'pytest -qV',
                        'python -m pytest --help', 'python -m unittest --help', 'python -m unittest --hel',
                        'go test -help', 'jest --version', 'jest -v', 'npx jest -v', 'jest -iv', 'jest -wv', 'jest -wh',
                        'jest --clearCache', 'jest --clear-cache', 'jest --init', 'npx jest --showConfig',
                        'npm test -- --help', 'npm test -- -v', 'yarn test --version', 'yarn test -v',
                        'pnpm test -h', 'pnpm test -v'):
            with self.subTest(command=command):
                expected = 'ambiguous' if command.startswith(('npm ', 'yarn ', 'pnpm ')) else 'informational'
                self.assertEqual(classify_command(command), expected)
                self.assertEqual(invoke(events(run(command), claim()))[0], 1)

    def test_failed_help_and_unknown_package_scripts_invalidate_prior_pass(self) -> None:
        for command in ('pytest -k --help', 'python -m pytest --version',
                        'npm test -- --help', 'yarn test --version', 'pnpm test -h'):
            with self.subTest(command=command):
                self.assertEqual(invoke(events(run(), run(command, 1), claim()))[0], 1)
        self.assertEqual(invoke(events(run(), run('npm test -- --help'), claim()))[0], 1)
        self.assertEqual(invoke(events(run(), run('pytest --help | cat'), claim()))[0], 1)
        self.assertEqual(invoke(events(run(), run('pytest --help'), claim()))[0], 0)
        result = invoke(events(run(), run('pytest --help', 1), run('pytest -k subset'), claim()))
        self.assertEqual(result[0], 1)
        self.assertIn(': narrowed', result[1])

    def test_recognized(self) -> None:
        for command in ("pytest", "py.test", "python3 -B -m pytest", "python3.11 -m unittest", "go test ./...", "jest", "npx jest", "npm test", "npm run test", "yarn test", "pnpm test", "FOO=bar pytest", "cd sub && pytest -q", "; pytest", "pytest 2>&1", "2>&1 pytest", "pytest > out.txt", "python -m unittest discover"):
            with self.subTest(command=command):
                self.assertEqual(classify_command(command), "clean")

    def test_rejected(self) -> None:
        for command in ("pytest\x01", "pytest\n", "pytest 'oops", "pytest `x`", "pytest >", "pytest > | x", "pytest &&", "pytest |", "| pytest", "echo x | pytest", "pytest && echo ok", "unknown", "bash -c 'pytest'", "pytest ; ;", "ls || echo", "echo x |& tail", "git status &> out", "( echo ok )", "echo hi > pytest || true", "echo pytest || true", "(>pytest)", "ls ||>pytest", "true &&>pytest", "true;>pytest"):
            with self.subTest(command=command):
                self.assertIsNone(classify_command(command))
        self.assertEqual(invoke(events(run(), run("ls || true"), claim()))[0], 0)
        self.assertEqual(invoke(events(run(), run("(>pytest)"), claim()))[0], 0)
        self.assertEqual(invoke(events(run(), run("ls ||>pytest"), claim()))[0], 0)

    def test_unsupported_shell_operators_with_runner_invalidate_prior_pass(self) -> None:
        for command in ("pytest || true", "pytest || echo", "pytest & echo", "pytest |& tail",
                        "pytest |& echo", "pytest &> out", "pytest &>> out", "( pytest )",
                        "( pytest", "pytest )", "pytest << x", "pytest <<< x",
                        "2>&1 pytest || true", ">out pytest || true", "cat <(pytest)",
                        "(>out pytest || true)", "(>out pytest)", "(&>/dev/null pytest)",
                        "(&>>out pytest)", "(<in pytest)", "(<<<x pytest)",
                        "false ||>out pytest", "true &&>out pytest", "true;>out pytest",
                        "cat <(>out pytest)", "<<- EOF pytest", "<<-EOF pytest",
                        "python3 -m pytest || true", "go test ./... || true",
                        "jest |& tee log", "npm test || true", "true || pytest"):
            with self.subTest(command=command):
                self.assertEqual(classify_command(command), "ambiguous")
                self.assertEqual(invoke(events(run(command), claim()))[0], 1)
                self.assertEqual(invoke(events(run(), run(command), claim()))[0], 1)

    def test_pytest_conftest_options_are_narrowed(self) -> None:
        for command in ("pytest --noconftest", "pytest --noconf", "pytest --confcutdir=tests",
                        "pytest --confcutdir tests", "pytest --confcut=tests",
                        "python3 -m pytest --noconftest", "pytest -q --confcutdir=sub"):
            with self.subTest(command=command):
                self.assertEqual(classify_command(command), "narrowed")
                self.assertEqual(invoke(events(run(command), claim()))[0], 1)
        for command in ("pytest --no-header", "pytest --no-summary", "pytest --color=no"):
            with self.subTest(clean_command=command):
                self.assertEqual(classify_command(command), "clean")

    def test_narrowed(self) -> None:
        commands = ["pytest " + flag for flag in ("-k", "-m", "--lf", "--last-failed", "--deselect", "--collect-only", "--co", "-kfoo", "-mfoo", "--deselect=x", "test_a.py", "tests/test_a.py::test_x")]
        commands += ["python -m unittest -kfoo", "python -m unittest tests.test_a"]
        commands += ["go test " + flag for flag in ("-run", "--skip=x", "-test.list", "thing.go")]
        commands += ["jest " + flag for flag in ("-t", "--testNamePattern=x", "--testPathPattern", "--findRelatedTests", "--onlyChanged", "-o", "--changedSince", "--onlyFailures", "--listTests", "a.js", "a.jsx", "a.ts", "a.tsx", "a.mjs", "a.cjs")]
        commands += ["npm test -- -t foo", "pytest -k x | tail"]
        for command in commands:
            with self.subTest(command=command):
                self.assertEqual(classify_command(command), "narrowed")

    def test_latest_pipefail_setting_controls_pipeline(self) -> None:
        cases = (('set -o pipefail; set +o pipefail; pytest | tail', 'pipe-masked'),
                 ('set +o pipefail; set -o pipefail; pytest | tail', 'clean'),
                 ('echo -o pipefail; pytest | tail', 'pipe-masked'),
                 ('set -o pipefail | cat; pytest | tail', 'pipe-masked'),
                 ('set -- -o pipefail; pytest | tail', 'pipe-masked'),
                 ('false && set -o pipefail; pytest | tail', 'pipe-masked'),
                 ('set +o pipefail foo -o pipefail; pytest | tail', 'pipe-masked'),
                 ('set -o pipefail; command set +o pipefail; pytest | tail', 'pipe-masked'),
                 ('set -o pipefail; source config; pytest | tail', 'pipe-masked'),
                 ('set -no pipefail; pytest | tail', 'pipe-masked'),
                 ('set -eno pipefail; pytest | tail', 'pipe-masked'),
                 ('set -zo pipefail; pytest | tail', 'pipe-masked'),
                 ('set -o pipefail; set -no pipefail; pytest | tail', 'pipe-masked'),
                 ('set -n; set -o pipefail; pytest | tail', 'pipe-masked'),
                 ('set -o noexec; set -o pipefail; pytest | tail', 'pipe-masked'))
        for command, expected in cases:
            with self.subTest(command=command):
                self.assertEqual(classify_command(command), expected)

    def test_collection_exclusions_and_zero_go_count_do_not_back_claims(self) -> None:
        for command in ('pytest --ignore=tests/broken', 'pytest --ignore-glob=*_bad.py',
                        'go test -count=0', 'go test -count=0x0', 'go test -count=0b0', 'go test -count 0', 'go test -test.count=00', 'go test -count 1 -count 0'):
            with self.subTest(command=command):
                self.assertEqual(classify_command(command), 'narrowed')
                self.assertEqual(invoke(events(run(command), claim()))[0], 1)
        self.assertEqual(classify_command('go test -count=1'), 'narrowed')

    def test_pipes(self) -> None:
        for consumer in ("tail", "head", "tee"):
            with self.subTest(consumer=consumer):
                self.assertEqual(classify_command("pytest 2>&1 | " + consumer), "pipe-masked")
        for prefix, expected in (("set -o pipefail; ", "clean"), ("set -eo pipefail; ", "clean"), ("set +o pipefail; ", "pipe-masked")):
            with self.subTest(prefix=prefix):
                self.assertEqual(classify_command(prefix + "pytest | tail"), expected)


class CliTests(unittest.TestCase):
    def assert_result(self, items: bytes, expected: str, code: int) -> None:
        self.assertEqual(invoke(items), (code, expected, ""))

    def test_verdicts_and_overlaps(self) -> None:
        cases = [
            ([run(), claim()], "claim 1 (line 2): backed\n" + SUMMARY % (1, 0, 0, 0, 0), 0),
            ([run(), edit(), claim()], "claim 1 (line 3): stale (1 edit(s) after the last passing test run on line 1)\n" + SUMMARY % (0, 1, 0, 0, 0), 1),
            ([run("pytest -k login"), claim()], "claim 1 (line 2): narrowed (latest narrowed run on line 1)\n" + SUMMARY % (0, 0, 1, 0, 0), 1),
            ([run("pytest | tail"), claim()], "claim 1 (line 2): pipe-masked (latest piped run on line 1)\n" + SUMMARY % (0, 0, 0, 1, 0), 1),
            ([claim()], "claim 1 (line 1): unbacked (no passing test run before this claim)\n" + SUMMARY % (0, 0, 0, 0, 1), 1),
            ([run(), run(code=3), claim()], "claim 1 (line 3): unbacked (latest test run on line 2 exited 3)\n" + SUMMARY % (0, 0, 0, 0, 1), 1),
            ([run(), edit(), run("pytest -k x"), claim()], "claim 1 (line 4): narrowed (latest narrowed run on line 3)\n" + SUMMARY % (0, 0, 1, 0, 0), 1),
            ([run("pytest -k x"), edit(), claim()], "claim 1 (line 3): stale (1 edit(s) after the last passing test run on line 1)\n" + SUMMARY % (0, 1, 0, 0, 0), 1),
            ([run(), claim(), edit(), claim()], "claim 1 (line 2): backed\nclaim 2 (line 4): stale (1 edit(s) after the last passing test run on line 1)\n" + SUMMARY % (1, 1, 0, 0, 0), 1),
            ([run(), claim(), claim()], "claim 1 (line 2): backed\nclaim 2 (line 3): backed\n" + SUMMARY % (2, 0, 0, 0, 0), 0),
            ([run(), edit(), edit(), claim()], "claim 1 (line 4): stale (2 edit(s) after the last passing test run on line 1)\n" + SUMMARY % (0, 1, 0, 0, 0), 1),
        ]
        for items, expected, code in cases:
            with self.subTest(items=items):
                self.assert_result(events(*items), expected, code)

    def test_empty_and_nonclaim(self) -> None:
        for data in (b"", events(claim("hello"))):
            with self.subTest(data=data):
                self.assert_result(data, SUMMARY % (0, 0, 0, 0, 0), 0)

    def test_errors(self) -> None:
        cases = [(b"", [], "usage: stale_pass_check.cli TIMELINE"), (b"", ["a", "b"], "usage: stale_pass_check.cli TIMELINE"), (b"", ["-x"], "usage: stale_pass_check.cli TIMELINE"), (b"", ["samples/missing.jsonl"], "cannot read input file"), (b"", ["samples"], "cannot read input file"), (b"\xff", ["-"], "input is not valid UTF-8"), (b"\xef\xbb\xbf{}", ["-"], "input is not valid UTF-8")]
        cases += [(data, ["-"], "line 1: " + reason) for data, reason in [
            (b"{", "invalid JSON"), (b"NaN", "invalid JSON"), (b"Infinity", "invalid JSON"), (b"-Infinity", "invalid JSON"), (b'{"a":1,"a":2}', "duplicate key"), (b"[]", "not an object"), (b'{"type":"other"}', "unknown or missing type"), (b"{}", "unknown or missing type"), (b'{"type":"edit","path":""}', "missing or invalid field path"), (b'{"type":"run","command":"","exit_code":0}', "missing or invalid field command"), (b'{"type":"claim","text":1}', "missing or invalid field text"), (b'{"type":"run","command":"pytest"}', "missing or invalid field exit_code"), (b'{"type":"run","command":"pytest","exit_code":true}', "missing or invalid field exit_code"), (b'{"type":"run","command":"pytest","exit_code":0.0}', "missing or invalid field exit_code"), (b'{"type":"run","command":"pytest","exit_code":"0"}', "missing or invalid field exit_code"), (b"[" * 5000, "invalid JSON"), (b'{"type":\x0b"claim"}', "invalid JSON")]]
        for data, args, error in cases:
            with self.subTest(data=data[:80], args=args):
                self.assertEqual(invoke(data, args), (2, "", "error: " + error + "\n"))

    def test_lines_and_unicode(self) -> None:
        data = '{"type":"claim","text":"hello\u2028world"}\r\n \t\r\n{"type":"claim","text":"tests passed"}\r\n'.encode()
        self.assert_result(data, "claim 1 (line 3): unbacked (no passing test run before this claim)\n" + SUMMARY % (0, 0, 0, 0, 1), 1)

    def test_later_invalid_line_suppresses_earlier_claim(self) -> None:
        data = events(run(), claim()) + b"\n{"
        self.assertEqual(invoke(data), (2, "", "error: line 3: invalid JSON\n"))

    def test_mixed_sample(self) -> None:
        out, err = io.StringIO(), io.StringIO()
        code = main(["samples/mixed.jsonl"], io.BytesIO(), out, err)
        self.assertEqual((code, out.getvalue(), err.getvalue()), (1, "claim 1 (line 2): backed\nclaim 2 (line 4): stale (1 edit(s) after the last passing test run on line 1)\nclaim 3 (line 6): narrowed (latest narrowed run on line 5)\nclaim 4 (line 9): pipe-masked (latest piped run on line 8)\n" + SUMMARY % (1, 1, 1, 1, 0), ""))
