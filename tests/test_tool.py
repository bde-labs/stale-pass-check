import io
import json
import unittest
from typing import Any, Dict, List, Optional, Tuple
from stale_pass_check.claims import PHRASES, is_pass_claim
from stale_pass_check.cli import main
from stale_pass_check.commands import classify_command, effective_pipefail, extract_backtick_parts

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
                        'OTHER=1 PYTEST_ADDOPTS=--collect-only pytest',
                        'export PYTEST_ADDOPTS=--collect-only; pytest',
                        'export PYTEST_ADDOPTS="--collect-only -q" && pytest',
                        'export FOO=1 PYTEST_ADDOPTS=-kfoo; python3 -m pytest',
                        'export -- PYTEST_ADDOPTS=--collect-only; pytest',
                        'PYTEST_ADDOPTS=--collect-only; export PYTEST_ADDOPTS; pytest',
                        'export PYTEST_ADDOPTS; PYTEST_ADDOPTS=--collect-only; pytest',
                        'export PYTEST_ADDOPTS; pytest',
                        'export PYTEST_ADDOPTS+=--collect-only; pytest',
                        'declare -x PYTEST_ADDOPTS=--collect-only; pytest',
                        'declare -gx PYTEST_ADDOPTS=--collect-only; pytest',
                        'typeset -x PYTEST_ADDOPTS=--collect-only; pytest',
                        'set -a; PYTEST_ADDOPTS=--collect-only; pytest',
                        'set -o allexport; PYTEST_ADDOPTS=--collect-only; pytest',
                        'shopt -o -s allexport; PYTEST_ADDOPTS=--collect-only; pytest',
                        'export PYTEST_ADDOPTS=--collect-only; false && unset PYTEST_ADDOPTS; pytest',
                        'export PYTEST_ADDOPTS=--collect-only; PYTEST_ADDOPTS= echo ok; pytest',
                        'export PYTEST_ADDOPTS=--collect-only; export PYTEST_ADDOPTS+=; pytest',
                        'builtin export PYTEST_ADDOPTS=--collect-only; pytest',
                        'command export PYTEST_ADDOPTS=--collect-only; pytest',
                        'PYTEST_ADDOPTS+=--collect-only pytest',
                        'export -p PYTEST_ADDOPTS=--collect-only; pytest',
                        'PYTEST_ADDOPTS=--collect-only; export -p PYTEST_ADDOPTS; pytest',
                        'export PYTEST_ADDOPTS=--collect-only; unset -n PYTEST_ADDOPTS; pytest',
                        'export PYTEST_ADDOPTS=--collect-only; unset -z PYTEST_ADDOPTS; pytest',
                        'export PYTEST_ADDOPTS=--collect-only; export -nz PYTEST_ADDOPTS; pytest',
                        'export PYTEST_ADDOPTS=--collect-only; declare +xz PYTEST_ADDOPTS; pytest',
                        'export PYTEST_ADDOPTS=--collect-only; declare +x -p PYTEST_ADDOPTS; pytest',
                        'set -a; set +az; PYTEST_ADDOPTS=--collect-only; pytest',
                        'set -a; set +o bogus +a; PYTEST_ADDOPTS=--collect-only; pytest',
                        'set -a; shopt -ouz allexport; PYTEST_ADDOPTS=--collect-only; pytest',
                        'set -o -a; PYTEST_ADDOPTS=--collect-only; pytest',
                        'set +o -a; PYTEST_ADDOPTS=--collect-only; pytest',
                        'set -oo errexit allexport; PYTEST_ADDOPTS=--collect-only; pytest',
                        'set -a; readonly PYTEST_ADDOPTS=--collect-only; pytest',
                        'export PYTEST_ADDOPTS=; readonly PYTEST_ADDOPTS=--collect-only; pytest',
                        'export PYTEST_ADDOPTS=--collect-only; readonly PYTEST_ADDOPTS; unset PYTEST_ADDOPTS; pytest',
                        'set -a; printf -v PYTEST_ADDOPTS -- --collect-only; pytest',
                        'export PYTEST_ADDOPTS=; printf -v PYTEST_ADDOPTS -- --collect-only; pytest',
                        'export PYTEST_ADDOPTS=; declare -n r=PYTEST_ADDOPTS; r=--collect-only; pytest',
                        '{ export PYTEST_ADDOPTS=--collect-only; }; pytest',
                        'if true; then export PYTEST_ADDOPTS=--collect-only; fi; pytest',
                        'export PYTEST_ADDOPTS=--collect-only; if false; then unset PYTEST_ADDOPTS; fi; pytest',
                        'time export PYTEST_ADDOPTS=--collect-only; pytest',
                        '! export PYTEST_ADDOPTS=--collect-only; pytest',
                        'set -a; set +a -a; PYTEST_ADDOPTS=--collect-only; pytest',
                        'set -o allexport; set +o allexport -o allexport; PYTEST_ADDOPTS=--collect-only; pytest',
                        'set + -a; PYTEST_ADDOPTS=--collect-only; pytest',
                        'PYTEST_ADDOPTS=--collect-only; PYTEST_ADDOPTS+= pytest',
                        'export PYTEST_ADDOPTS=--collect-only; export -n PYTEST_ADDOPTS; PYTEST_ADDOPTS+= pytest',
                        'export PYTEST_ADDOPTS=--collect-only; readonly PYTEST_ADDOPTS; PYTEST_ADDOPTS= pytest',
                        'export PYTEST_ADDOPTS=--collect-only; false && { true; unset PYTEST_ADDOPTS; }; pytest',
                        'export PYTEST_ADDOPTS=--collect-only; if false; then echo fi; unset PYTEST_ADDOPTS; fi; pytest',
                        'export PYTEST_ADDOPTS=--collect-only; function f { unset PYTEST_ADDOPTS; }; pytest',
                        'export PYTEST_ADDOPTS=--collect-only; function f { true; unset PYTEST_ADDOPTS; }; pytest',
                        'export PYTEST_ADDOPTS=--collect-only; declare +x +p PYTEST_ADDOPTS; pytest',
                        'export PYTEST_ADDOPTS=--collect-only; command -z unset PYTEST_ADDOPTS; pytest',
                        'export PYTEST_ADDOPTS=--collect-only; command - unset PYTEST_ADDOPTS; pytest',
                        'export PYTEST_ADDOPTS=--collect-only; builtin -z unset PYTEST_ADDOPTS; pytest',
                        'export PYTEST_ADDOPTS=; declare -n r; r=PYTEST_ADDOPTS; r=--collect-only; pytest',
                        'export PYTEST_ADDOPTS=; r=PYTEST_ADDOPTS; declare -n r; r=--collect-only; pytest',
                        'export PYTEST_ADDOPTS=; declare -n r; declare r=PYTEST_ADDOPTS; r=--collect-only; pytest',
                        'export PYTEST_ADDOPTS=; declare -n r; printf -v r PYTEST_ADDOPTS; r=--collect-only; pytest',
                        'declare -n r=PYTEST_ADDOPTS; r=--collect-only pytest',
                        'export PYTEST_ADDOPTS=--collect-only; declare -n r=PYTEST_ADDOPTS; unset -n r; r=; pytest',
                        'export PYTEST_ADDOPTS=--collect-only; declare -n r=PYTEST_ADDOPTS; declare +n r; r=; pytest',
                        'export PYTEST_ADDOPTS=; declare +n -x PYTEST_ADDOPTS=--collect-only; pytest',
                        'set -a; declare +x PYTEST_ADDOPTS=--collect-only; pytest',
                        'export PYTEST_ADDOPTS=--collect-only; set -a; declare +x PYTEST_ADDOPTS=--collect-only; pytest',
                        "export PYTEST_ADDOPTS=--collect-only; if false; then 'fi'; unset PYTEST_ADDOPTS; fi; pytest",
                        "export PYTEST_ADDOPTS=--collect-only; function f { true; 'fi'; unset PYTEST_ADDOPTS; }; pytest",
                        "export PYTEST_ADDOPTS=--collect-only; function f { true; '}'; unset PYTEST_ADDOPTS; }; pytest",
                        "export PYTEST_ADDOPTS=--collect-only; for x in; do 'done'; unset PYTEST_ADDOPTS; done; pytest",
                        'export PYTEST_ADDOPTS=; declare -nr r=PYTEST_ADDOPTS; unset -n r; r=--collect-only; pytest',
                        'export PYTEST_ADDOPTS=; declare -nr r=PYTEST_ADDOPTS; declare +n r; r=--collect-only; pytest',
                        'export PYTEST_ADDOPTS=; declare -n r=PYTEST_ADDOPTS; unset -fn r; r=--collect-only; pytest',
                        'export PYTEST_ADDOPTS=; declare -n r=PYTEST_ADDOPTS; unset -n -f r; r=--collect-only; pytest',
                        'export PYTEST_ADDOPTS=; r=PYTEST_; r+=ADDOPTS; declare -n r; r=--collect-only; pytest',
                        'export PYTEST_ADDOPTS=; declare -u r=pytest_addopts; declare -n r; r=--collect-only; pytest',
                        "export PYTEST_ADDOPTS=; printf -v r '%s%s' PYTEST_ ADDOPTS; declare -n r; r=--collect-only; pytest",
                        "export PYTEST_ADDOPTS=; declare -n r; printf -v r '%s%s' PYTEST_ ADDOPTS; r=--collect-only; pytest",
                        'PYTEST_ADDOPTS+= pytest',
                        "eval 'export PYTEST_ADDOPTS=--collect-only'; pytest",
                        'export PYTEST_ADDOPTS=; read PYTEST_ADDOPTS < /etc/hostname; pytest',
                        'export PYTEST_ADDOPTS=--collect-only; function unset { :; }; unset PYTEST_ADDOPTS; pytest',
                        'export PYTEST_ADDOPTS=--collect-only; enable -n unset; unset PYTEST_ADDOPTS; pytest',
                        'set -a; function set { :; }; set +a; PYTEST_ADDOPTS=--collect-only; pytest',
                        'export PYTEST_ADDOPTS=--collect-only; declare -i PYTEST_ADDOPTS=; pytest',
                        'export PYTEST_ADDOPTS=--collect-only; unset PYTEST_ADDOPTS < /nonexistent; pytest',
                        'export PYTEST_ADDOPTS=--collect-only; export -n PYTEST_ADDOPTS < /nonexistent; pytest',
                        'export PYTEST_ADDOPTS=--collect-only; declare +x PYTEST_ADDOPTS < /nonexistent; pytest',
                        'export PYTEST_ADDOPTS=--collect-only; PYTEST_ADDOPTS= < /nonexistent; pytest',
                        'set -a; set +a < /nonexistent; PYTEST_ADDOPTS=--collect-only; pytest',
                        'set -a; shopt -ou allexport < /nonexistent; PYTEST_ADDOPTS=--collect-only; pytest',
                        'set -a; for PYTEST_ADDOPTS in --collect-only; do :; done; pytest',
                        'export PYTEST_ADDOPTS=; for PYTEST_ADDOPTS in --collect-only; do :; done; pytest',
                        'for PYTEST_ADDOPTS in --collect-only; do :; done; export PYTEST_ADDOPTS; pytest',
                        'for PYTEST_ADDOPTS in --collect-only; do :; done; PYTEST_ADDOPTS+= pytest',
                        'set -a; for PYTEST_ADDOPTS; do :; done; pytest',
                        'set -a; select PYTEST_ADDOPTS in --collect-only; do break; done; pytest',
                        'export PYTEST_ADDOPTS=; let PYTEST_ADDOPTS=1; pytest',
                        'export PYTEST_ADDOPTS=; x=PYTEST_ADDOPTS=1; let x; pytest',
                        'export PYTEST_ADDOPTS=; x=PYTEST_ADDOPTS=1; declare -i y=x; pytest',
                        'export PYTEST_ADDOPTS=; x=PYTEST_ADDOPTS=1; a[x]=0; pytest',
                        'export PYTEST_ADDOPTS=; getopts a PYTEST_ADDOPTS -a; pytest',
                        'export PYTEST_ADDOPTS=; getopts -- a PYTEST_ADDOPTS -a; pytest',
                        'set -a; getopts a PYTEST_ADDOPTS -a; pytest',
                        'export PYTEST_ADDOPTS=; read -aPYTEST_ADDOPTS; pytest',
                        "export PYTEST_ADDOPTS=; printf -v 'PYTEST_ADDOPTS[0]' -- --collect-only; pytest",
                        "trap 'export PYTEST_ADDOPTS=--collect-only' DEBUG; pytest",
                        'exit 0; pytest',
                        'exec true; pytest',
                        'hash -p /bin/true pytest; pytest',
                        'return 0; pytest',
                        'builtin hash -p /bin/true pytest; pytest',
                        'command exec true; pytest',
                        'set -- a; for x do set -n; done; pytest',
                        'set -- a; for x do export PYTEST_ADDOPTS=--collect-only; done; pytest',
                        'set -- a; for x do exit 0; done; pytest',
                        'set -- a; select x do set -n; break; done; pytest',
                        'set -o posix; PYTEST_ADDOPTS=--collect-only :; pytest',
                        'shopt -os posix; PYTEST_ADDOPTS=--collect-only :; pytest',
                        'set -o posix; set -k; : PYTEST_ADDOPTS=--collect-only; pytest',
                        'set -k; pytest',
                        'shopt -os keyword; pytest',
                        'PYTEST_ADDOPTS=; PYTEST_ADDOPTS=--collect-only declare -x PYTEST_ADDOPTS; pytest',
                        'PYTEST_ADDOPTS=; PYTEST_ADDOPTS=--collect-only typeset -x PYTEST_ADDOPTS; pytest',
                        "mapfile -c 1 -C 'set -n --' x < /etc/hostname; pytest",
                        "readarray -c 1 -C 'set -n --' x < /etc/hostname; pytest",
                        "mapfile -c 1 -C 'export PYTEST_ADDOPTS=--collect-only' x < /etc/hostname; pytest",
                        'export PYTEST_ADDOPTS=; [[ PYTEST_ADDOPTS=1 -eq 1 ]]; pytest',
                        'export PYTEST_ADDOPTS=; x=PYTEST_ADDOPTS=1; [[ x -eq 1 ]]; pytest',
                        "export PYTEST_ADDOPTS=; test -v 'a[PYTEST_ADDOPTS=1]'; pytest",
                        "export PYTEST_ADDOPTS=; [ -v 'a[PYTEST_ADDOPTS=1]' ]; pytest",
                        "export PYTEST_ADDOPTS=; x=PYTEST_ADDOPTS=1; test -v 'a[x]'; pytest",
                        "export PYTEST_ADDOPTS=; [[ -v 'a[PYTEST_ADDOPTS=1]' ]]; pytest",
                        'export PYTEST_ADDOPTS=; [[ 1 && PYTEST_ADDOPTS=1 -eq 1 ]]; pytest',
                        'export PYTEST_ADDOPTS=; [[ -f a && PYTEST_ADDOPTS=1 -ne 0 ]]; pytest',
                        'export PYTEST_ADDOPTS=; [[ 1 && -v a[PYTEST_ADDOPTS=1] ]]; pytest',
                        "export PYTEST_ADDOPTS=; [[ 1 && -v 'a[PYTEST_ADDOPTS=1]' ]]; pytest",
                        'export PYTEST_ADDOPTS=; [[ "]]" && PYTEST_ADDOPTS=1 -eq 1 ]]; pytest',
                        "export PYTEST_ADDOPTS=; [[ ']]' && PYTEST_ADDOPTS=1 -eq 1 ]]; pytest",
                        r'export PYTEST_ADDOPTS=; [[ \]] && PYTEST_ADDOPTS=1 -eq 1 ]]; pytest',
                        'export PYTEST_ADDOPTS=; if [[ 1 && PYTEST_ADDOPTS=1 -eq 1 ]]; then :; fi; pytest',
                        'export PYTEST_ADDOPTS=--collect-only; [[ 1 && 2 ]]; unset PYTEST_ADDOPTS < /nonexistent; pytest',
                        'export {FOO,PYTEST_ADDOPTS}=--collect-only; pytest',
                        'declare -{x,r} PYTEST_ADDOPTS=--collect-only; pytest',
                        'pytest --{collect-only,quiet}',
                        'pytest -{j..l}foo',
                        'py{test,thon}',
                        '{py{test,x},--collect-only}',
                        '{{py,x}test,echo}',
                        '{je{st,x},--listTests}',
                        'go {test,vet} ./...',
                        'python3 -m {pytest,unittest}',
                        'py{a..z}{a..z}',
                        'echo {1..64} {1..64} {1..64} {1..61}; go {test,vet} ./...',
                        'echo {1..64} {1..64} {1..64} {1..60}; python3 -m {pytest,unittest}',
                        'echo {1..64} {1..64} {1..64} {1..61}; npx {jest,eslint}',
                        'echo {1..64} {1..64} {1..64} {1..60}; npm run {test,build}',
                        'command -p {pytest,a}{1..70}',
                        'command -- {pytest,a}{1..70}',
                        'time -p {pytest,a}{1..70}',
                        'builtin -- {pytest,a}{1..70}',
                        "'go' {test,a}{1..70}",
                        'py' + '{a..a}' * 400,
                        'logout; pytest',
                        'logout 0; pytest',
                        'builtin logout; pytest',
                        'command logout; pytest',
                        'coproc true; pytest',
                        'export PYTEST_ADDOPTS=; wait -p PYTEST_ADDOPTS; pytest',
                        "export PYTEST_ADDOPTS=; wait -p 'a[PYTEST_ADDOPTS=1]'; pytest",
                        "export PYTEST_ADDOPTS=--collect-only; 'PYTEST_ADDOPTS='; pytest",
                        'export PYTEST_ADDOPTS=--collect-only; "PYTEST_ADDOPTS"=; pytest',
                        r'export PYTEST_ADDOPTS=--collect-only; PYTEST_ADDOPTS\=; pytest',
                        "export PYTEST_ADDOPTS=--collect-only; PYTEST_ADDOPTS= 'FOO=1'; pytest",
                        "export PYTEST_ADDOPTS=--collect-only; 'time' unset PYTEST_ADDOPTS; pytest",
                        'export PYTEST_ADDOPTS=--collect-only; time -p -p unset PYTEST_ADDOPTS; pytest',
                        'export PYTEST_ADDOPTS=--collect-only; time -- unset PYTEST_ADDOPTS; pytest',
                        'export PYTEST_ADDOPTS=--collect-only; time unset PYTEST_ADDOPTS; pytest',
                        "set -a; 'time' set +a; PYTEST_ADDOPTS=--collect-only; pytest",
                        'export PYTEST_ADDOPTS=--collect-only; PYTEST_ADDOPTS= unset PYTEST_ADDOPTS; pytest',
                        'export PYTEST_ADDOPTS=--collect-only; PYTEST_ADDOPTS= export -n PYTEST_ADDOPTS; pytest',
                        'export PYTEST_ADDOPTS=--collect-only; PYTEST_ADDOPTS= declare +x PYTEST_ADDOPTS; pytest',
                        'export PYTEST_ADDOPTS=--collect-only; PYTEST_ADDOPTS= declare PYTEST_ADDOPTS=; pytest',
                        'export PYTEST_ADDOPTS=--collect-only; PYTEST_ADDOPTS= command unset PYTEST_ADDOPTS; pytest',
                        'export PYTEST_ADDOPTS=--collect-only; PYTEST_ADDOPTS= builtin export -n PYTEST_ADDOPTS; pytest',
                        'export PYTEST_ADDOPTS=; [[ a =~ a|b && PYTEST_ADDOPTS=1 -eq 1 ]]; pytest',
                        'export PYTEST_ADDOPTS=; [[ a =~ a|b && -v a[PYTEST_ADDOPTS=1] ]]; pytest',
                        'export GOFLAGS=; [[ a =~ a|b && GOFLAGS=1 -eq 1 ]]; go test ./...',
                        'export GOFLAGS=; [[ a =~ a|b && -v a[GOFLAGS=1] ]]; go test ./...'):
            with self.subTest(command=command):
                self.assertEqual(classify_command(command), 'ambiguous')
                self.assertEqual(invoke(events(run(command), claim()))[0], 1)
                self.assertEqual(invoke(events(run(), run(command), claim()))[0], 1)
        for command in ('PYTEST_ADDOPTS= pytest', 'PYTEST_ADDOPTS="" python3 -m pytest',
                        'PYTEST_ADDOPTS=--collect-only go test ./...', 'PYTEST_ADDOPTS=--collect-only jest',
                        'export PYTEST_ADDOPTS=; pytest',
                        'export PYTEST_ADDOPTS=--collect-only; PYTEST_ADDOPTS= pytest',
                        'export PYTEST_ADDOPTS=--collect-only; unset PYTEST_ADDOPTS; pytest',
                        'export PYTEST_ADDOPTS=--collect-only; export -n PYTEST_ADDOPTS; pytest',
                        'export PYTEST_ADDOPTS=--collect-only; declare +x PYTEST_ADDOPTS; pytest',
                        'export PYTEST_ADDOPTS=--collect-only; PYTEST_ADDOPTS=; pytest',
                        'export PYTEST_ADDOPTS=--collect-only; PYTEST_ADDOPTS=""; pytest',
                        "export PYTEST_ADDOPTS=--collect-only; PYTEST_ADDOPTS='' pytest",
                        'export PYTEST_ADDOPTS=--collect-only; go test ./...',
                        'PYTEST_ADDOPTS=; export PYTEST_ADDOPTS; pytest',
                        'set -a; set +a; PYTEST_ADDOPTS=--collect-only; pytest',
                        '[[ -n a && -n b ]] && pytest',
                        '[[ a < b ]] && pytest',
                        "pytest --color '{no,yes}'",
                        'pytest --color "{no,yes}"',
                        r'pytest --color \{no,yes\}',
                        'pytest --log-format {message}'):
            with self.subTest(command=command):
                self.assertEqual(classify_command(command), 'clean')
        for command in ('export GOFLAGS=-exec=true; go test ./...',
                        'GOFLAGS=-c=true; export GOFLAGS; go test ./...',
                        'declare -x GOFLAGS=-short; go test ./...',
                        'GOFLAGS=-short; GOFLAGS+= go test ./...',
                        'GOFLAGS+= go test ./...',
                        'for GOFLAGS in -short; do :; done; export GOFLAGS; go test ./...',
                        'set -- a; for x do export GOFLAGS=-short; done; go test ./...',
                        'GOFLAGS=; GOFLAGS=-short declare -x GOFLAGS; go test ./...',
                        "export GOFLAGS=-short; 'GOFLAGS='; go test ./...",
                        r'export GOFLAGS=-short; GOFLAGS\=; go test ./...',
                        "export GOFLAGS=-short; 'time' unset GOFLAGS; go test ./...",
                        'export GOFLAGS=-short; GOFLAGS= unset GOFLAGS; go test ./...',
                        'export GOFLAGS=-short; GOFLAGS= export -n GOFLAGS; go test ./...',
                        'export GOFLAGS=-short; GOFLAGS= declare +x GOFLAGS; go test ./...'):
            with self.subTest(go_export=command):
                self.assertEqual(classify_command(command), 'narrowed')
                self.assertEqual(invoke(events(run(command), claim()))[0], 1)
        self.assertEqual(classify_command('export GOFLAGS=-short; GOFLAGS= go test ./...'), 'clean')

    def test_noexec_before_runner_is_ambiguous(self) -> None:
        for command in ('set -n; pytest', 'set -o noexec; pytest', 'set -en; pytest',
                        'set -o errexit -o noexec; pytest', 'set -o pipefail -n; pytest',
                        'set -n; set +n; pytest', 'set -o noexec; set +o noexec; pytest',
                        'true && set -n; pytest', 'builtin set -n; pytest',
                        'command set -n; pytest', 'command -- set -o noexec; pytest',
                        'shopt -o -s noexec; pytest', 'shopt -os noexec; pytest',
                        'set -o -n; pytest', 'set +o -n; pytest',
                        'set -oo pipefail noexec; pytest',
                        '{ set -n; }; pytest', 'if true; then set -n; fi; pytest',
                        'time set -n; pytest', 'time -p set -n; pytest',
                        'set + -n; pytest', 'set + -o noexec; pytest',
                        'set -o + -n; pytest', "eval 'set -n'; pytest",
                        'set -o {noexec,errexit}; pytest',
                        'set -{m..o}; pytest',
                        'set -o {pipefail,{noexec,errexit}}; pytest',
                        'set -n; go test ./...', 'set -n; jest', 'set -n; python3 -m unittest'):
            with self.subTest(command=command):
                self.assertEqual(classify_command(command), 'ambiguous')
                self.assertEqual(invoke(events(run(command), claim()))[0], 1)
                self.assertEqual(invoke(events(run(), run(command), claim()))[0], 1)
        for command in ('set +n; pytest', 'set +o noexec; pytest', 'set -- -n; pytest',
                        'set - -n; pytest', 'set -o nounset; pytest', 'echo -n; pytest',
                        'command -v set -n; pytest', 'set -e; pytest'):
            with self.subTest(clean_command=command):
                self.assertEqual(classify_command(command), 'clean')
        self.assertIsNone(classify_command('set -n; ls'))

    def test_backtick_expanded_runners_are_ambiguous_barriers(self) -> None:
        for command in ("pytest `x`", "pytest `printf -- '-k broken'`",
                        "python3 -m pytest `echo -k foo`", "go test `echo ./...`",
                        "jest `echo auth`", "npm test `echo -- auth`",
                        "echo `pytest`", "`pytest`", 'echo "`pytest -k foo`"',
                        "`true` pytest", "cd sub && pytest `echo -q`",
                        "`true a b` pytest", "`echo -n ''` pytest", "`echo -n`pytest",
                        '"`echo -n`"pytest', 'py`true`test', '>`echo /dev/null` pytest',
                        '>`echo /dev/null` `true` pytest', '2>&`echo 1` pytest',
                        '{ pytest `echo -q`; }', 'if true; then pytest `echo -q`; fi',
                        'time pytest `echo -q`',
                        r"pytest `echo \\'`", r'pytest `echo \\"`',
                        r"pytest `printf -- '-k broken %s' \\'`",
                        ">/dev/null `true` pytest", r"echo `echo \`pytest\``",
                        "py{test,foo} `echo -q`",
                        "echo `py{test,foo}`",
                        "`py{test,foo}`",
                        "echo `go {test,vet} ./...`",
                        r"echo `echo \`py{test,foo}\``",
                        "py{test,foo} '`'",
                        r"py{test,foo} \`",
                        r'py{test,foo} "\`"',
                        "echo '`' && py{test,foo}",
                        "set -- a; for x do pytest `echo -k broken`; done"):
            with self.subTest(command=command):
                self.assertEqual(classify_command(command), 'ambiguous')
                self.assertEqual(invoke(events(run(command), claim()))[0], 1)
                self.assertEqual(invoke(events(run(), run(command, 1), claim()))[0], 1)
                self.assertEqual(invoke(events(run(), run(command, 0), claim()))[0], 1)
        for command in ('ls `date`', 'echo `uname`', 'git commit -m `date`', 'echo `date` pytest',
                        'echo "`echo -n`"pytest', 'echo py`true`test', 'echo >`echo /dev/null` pytest',
                        '>`echo /dev/null`pytest', "echo {a,b} '`'", "echo {1..1000} '`'"):
            with self.subTest(non_runner=command):
                self.assertIsNone(classify_command(command))
                self.assertEqual(invoke(events(run(), run(command), claim()))[0], 0)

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
        for command in ("pytest", "py.test", "python3 -B -m pytest", "python3.11 -m unittest", "go test ./...", "jest", "jest --passWithNoTests=false", "jest --pass-with-no-tests=false", "npx jest", "npm test", "npm run test", "yarn test", "pnpm test", "FOO=bar pytest", "cd sub && pytest -q", "; pytest", "pytest 2>&1", "2>&1 pytest", "pytest > out.txt", "python -m unittest discover"):
            with self.subTest(command=command):
                self.assertEqual(classify_command(command), "clean")

    def test_rejected(self) -> None:
        for command in ("pytest\x01", "pytest\n", "pytest 'oops", "pytest >", "pytest > | x", "pytest &&", "pytest |", "| pytest", "echo x | pytest", "pytest && echo ok", "unknown", "bash -c 'pytest'", "pytest ; ;", "ls || echo", "echo x |& tail", "git status &> out", "( echo ok )", "echo hi > pytest || true", "echo pytest || true", "(>pytest)", "ls ||>pytest", "true &&>pytest", "true;>pytest", "mkdir -p src/{a,b}", "mkdir -p src/{1..1000}", "echo {1..5}", "for x in {1..100}; do echo hi; done", "echo {1.." + "9" * 5000 + "}", "echo {" + "0" * 5000 + "1..2}", "echo " + "{a..a}" * 500, "'FOO=1' pytest", "export PYTEST_ADDOPTS=--collect-only; 'PYTEST_ADDOPTS=' pytest"):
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
                        "jest |& tee log", "npm test || true", "true || pytest",
                        "set -- a; for x do pytest || true; done"):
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
        commands += ["jest " + flag for flag in ("-t", "--testNamePattern=x", "--testPathPattern", "--findRelatedTests", "--onlyChanged", "-o", "--changedSince", "--onlyFailures", "--listTests", "--passWithNoTests", "--passWithNoTests=true", "--pass-with-no-tests", "--pass-with-no-tests=true", "a.js", "a.jsx", "a.ts", "a.tsx", "a.mjs", "a.cjs")]
        commands += ["npm test -- -t foo", "npm test -- --passWithNoTests", "yarn test --pass-with-no-tests", "pnpm test --passWithNoTests", "pytest -k x | tail"]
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
                 ('set -o pipefail; source config; pytest | tail', 'ambiguous'),
                 ('set -no pipefail; pytest | tail', 'ambiguous'),
                 ('set -eno pipefail; pytest | tail', 'ambiguous'),
                 ('set -zo pipefail; pytest | tail', 'pipe-masked'),
                 ('set -o pipefail; set -no pipefail; pytest | tail', 'ambiguous'),
                 ('set -n; set -o pipefail; pytest | tail', 'ambiguous'),
                 ('set -o noexec; set -o pipefail; pytest | tail', 'ambiguous'),
                 ('set -o pipefail < /nonexistent; pytest | tail', 'pipe-masked'),
                 ('< /nonexistent set -o pipefail; pytest | tail', 'pipe-masked'),
                 ('set -o pipefail; pytest 2>&1 | tail', 'clean'))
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

    def test_linear_backtick_and_pipefail_scans(self) -> None:
        compact, spaced, bodies = extract_backtick_parts("a" + " " * 4000 + "``" * 4000)
        self.assertEqual(compact, "a" + " " * 4000)
        self.assertEqual(len(bodies), 4000)
        self.assertEqual(spaced.count(" "), 8000)
        compact_redir, _, _ = extract_backtick_parts(">   `echo f`")
        self.assertEqual(compact_redir, ">   _")
        segments = [(";", [">a"]) for _ in range(4000)]
        redirect_stages = {(idx, 0) for idx in range(4000)}
        self.assertFalse(effective_pipefail(segments, redirect_stages))
        self.assertEqual(classify_command(">a; " * 500 + "pytest | tail"), "pipe-masked")

    def test_source_and_dynamic_backtick_runner_barriers(self) -> None:
        for command in (
            "source opts.sh; pytest",
            ". opts.sh && pytest",
            "builtin source opts.sh; go test",
            "builtin . opts.sh; pytest",
            "`printf pytest`",
            '"`printf pytest`"',
            "go `printf test` ./...",
            "python3 -m `printf pytest`",
            "python3 `printf -- -m` pytest",
            "npm `printf test`",
            "npm run `printf test`",
            "npx `printf jest`",
            "cd sub && `printf pytest`",
        ):
            with self.subTest(command=command):
                self.assertEqual(classify_command(command), "ambiguous")
        for command in ("go build `date`", "npm run build `date`", "FOO=`date` ls"):
            with self.subTest(command=command):
                self.assertIsNone(classify_command(command))

    def test_package_manager_execution_and_scoping_flags(self) -> None:
        for command in (
            "npm test --script-shell=/bin/true",
            "npm test --script-shell /bin/true",
            "npm --script-shell=/bin/true test",
            "npm test --ignore-scripts",
            "npm --ignore-scripts run test",
            "npm test --if-present",
            "npm test --dry-run",
            "npm test --ignore-scripts -- --watch=false",
            "npm_config_ignore_scripts=true npm test",
            "npm_config_script_shell=/bin/true npm test",
            "NPM_CONFIG_script_shell=/bin/true npm test",
            "Npm_Config_Ignore_Scripts=true npm test",
            "npm_config_userconfig=review.npmrc npm test",
            "NPM_CONFIG_USERCONFIG=review.npmrc npm test",
            "npm_config_globalconfig=review.npmrc npm test",
            "NPM_CONFIG_GLOBALCONFIG=review.npmrc npm test",
            "export npm_config_userconfig=review.npmrc; npm test",
            "export NPM_CONFIG_globalconfig=review.npmrc; npm test",
            "export NPM_CONFIG_script_shell=/bin/true; unset npm_config_script_shell; npm test",
            "export NPM_CONFIG_script_shell=/bin/true; npm_config_script_shell= npm test",
            "npm_config_workspace=a npm_config_userconfig=review.npmrc npm test",
            "yarn test --dry-run",
            "pnpm test --if-present",
            "npm --version test",
            "npm -v test",
            "npm --help test",
            "npm -h run test",
            "npm --unknown-flag test",
            "yarn --version test",
            "pnpm --help test",
            "npm -w packages/a --version test",
            "npm test --usage",
            "npm test --versions",
            "npm run test --usage",
            "npm run test --versions",
            "npm test --help",
            "npm test --version",
            "npm test -?",
            "npm test --unknown-flag",
            "npm test -w packages/a --usage",
            "yarn test --usage",
            "pnpm test --versions",
            "export npm_config_script_shell=/bin/true; npm test",
            "export npm_config_ignore_scripts=true; npm test",
            "export NPM_CONFIG_DRY_RUN=true; npm test",
            "export npm_config_if_present=true; pnpm test",
            "npm_config_script_shell=/bin/true; export npm_config_script_shell; npm test",
            "npm -w pkg `printf test`",
            "npm -w pkg run `printf test`",
            "npm --workspace=pkg `printf test`",
            "pnpm --filter pkg `printf test`",
            "yarn --cwd sub `printf test`",
            "npm -w `printf pkg` test",
        ):
            with self.subTest(ambiguous=command):
                self.assertEqual(classify_command(command), "ambiguous")
        self.assertEqual(invoke(events(run("npm test --script-shell=/bin/true"), claim()))[0], 1)
        self.assertIsNone(classify_command("npm -w pkg run build `date`"))
        for command in (
            "npm test -w packages/a",
            "npm test --workspace=packages/a",
            "npm -w packages/a test",
            "npm test --prefix sub",
            "npm_config_workspace=a npm test",
            "NPM_CONFIG_WORKSPACE=a npm test",
            "Npm_Config_Workspace=a npm test",
            "export npm_config_workspace=a; npm test",
            "export NPM_CONFIG_WORKSPACE=a; npm_config_workspace= npm test",
            "npm_config_workspaces=true npm test",
            "npm_config_prefix=sub npm test",
            "pnpm --filter pkg test",
            "pnpm test --filter=pkg",
            "yarn --cwd sub test",
        ):
            with self.subTest(narrowed=command):
                self.assertEqual(classify_command(command), "narrowed")
        for command in (
            "npm test",
            "npm run test",
            "npm test -- --watch=false",
            "npm test --ignore-scripts=false",
            "export npm_config_script_shell=/bin/true; unset npm_config_script_shell; npm test",
            "export npm_config_script_shell=/bin/true; npm_config_script_shell= npm test",
            "export npm_config_workspace=a; unset npm_config_workspace; npm test",
            "npm_config_workspace= npm test",
        ):
            with self.subTest(clean=command):
                self.assertEqual(classify_command(command), "clean")
