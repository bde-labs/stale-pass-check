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
    def test_recognized(self) -> None:
        for command in ("pytest", "py.test", "python3 -B -m pytest", "python3.11 -m unittest", "go test ./...", "jest", "npx jest", "npm test", "npm run test", "yarn test", "pnpm test", "FOO=bar pytest", "cd sub && pytest -q", "; pytest", "pytest 2>&1", "pytest > out.txt", "pytest tests/", "python -m unittest discover"):
            with self.subTest(command=command):
                self.assertEqual(classify_command(command), "clean")

    def test_rejected(self) -> None:
        for command in ("pytest\x01", "pytest\n", "pytest 'oops", "pytest `x`", "pytest $(x)", "pytest || echo", "pytest & echo", "pytest |& echo", "pytest &> out", "( pytest", "pytest << x", "pytest >", "pytest > | x", "pytest &&", "pytest |", "| pytest", "echo x | pytest", "pytest && echo ok", "unknown", "bash -c 'pytest'", "pytest )", "pytest <<< x", "pytest ; ;"):
            with self.subTest(command=command):
                self.assertIsNone(classify_command(command))

    def test_narrowed(self) -> None:
        commands = ["pytest " + flag for flag in ("-k", "-m", "--lf", "--last-failed", "--deselect", "--collect-only", "--co", "-kfoo", "-mfoo", "--deselect=x", "test_a.py", "tests/test_a.py::test_x")]
        commands += ["python -m unittest -kfoo", "python -m unittest tests.test_a"]
        commands += ["go test " + flag for flag in ("-run", "--skip=x", "-test.list", "thing.go")]
        commands += ["jest " + flag for flag in ("-t", "--testNamePattern=x", "--testPathPattern", "--findRelatedTests", "--onlyChanged", "-o", "--changedSince", "--onlyFailures", "--listTests", "a.js", "a.jsx", "a.ts", "a.tsx", "a.mjs", "a.cjs")]
        commands += ["npm test -- -t foo", "pytest -k x | tail"]
        for command in commands:
            with self.subTest(command=command):
                self.assertEqual(classify_command(command), "narrowed")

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
