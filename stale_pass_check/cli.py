"""Command-line entry point."""
import sys
from typing import BinaryIO, List, TextIO
from .evaluate import evaluate
from .timeline import TimelineError, parse


def main(argv: List[str], stdin: BinaryIO, stdout: TextIO, stderr: TextIO) -> int:
    if len(argv) != 1 or (argv[0].startswith("-") and argv[0] != "-"):
        stderr.write("error: usage: stale_pass_check.cli TIMELINE\n")
        return 2
    try:
        if argv[0] == "-":
            data = stdin.read()
        else:
            with open(argv[0], "rb") as source:
                data = source.read()
    except OSError:
        stderr.write("error: cannot read input file\n")
        return 2
    try:
        events = parse(data)
    except TimelineError as error:
        stderr.write("error: %s\n" % error)
        return 2
    lines, failed = evaluate(events)
    stdout.write("\n".join(lines) + "\n")
    return 1 if failed else 0


def main_cli() -> int:
    """Console-script entry point."""
    return main(sys.argv[1:], sys.stdin.buffer, sys.stdout, sys.stderr)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:], sys.stdin.buffer, sys.stdout, sys.stderr))
