"""Conservatively classify shell command text."""
import re
import shlex
from typing import List, Optional

OPERATORS = {"|", "&&", ";", ">", ">>", "<", ">&"}
REDIRECTS = {">", ">>", "<", ">&"}


def has_ambiguous_operator(command: str) -> bool:
    """Reject operators whose quoting would be lost by shlex."""
    quote = ""
    escaped = False
    for char in command:
        if escaped:
            if char in "();<>|&":
                return True
            escaped = False
        elif char == "\\" and quote != "'":
            escaped = True
        elif quote:
            if char == quote:
                quote = ""
            elif char in "();<>|&":
                return True
        elif char in "'\"":
            quote = char
    return False


def effective_pipefail(tokens: List[str]) -> bool:
    """Accept only a known final pipefail setting from preceding set commands."""
    enabled = False
    previous_separator = ';'
    segment = []  # type: List[str]
    for token in tokens:
        if token not in (';', '&&'):
            segment.append(token)
            continue
        # Only a direct, unconditional and fully understood set invocation
        # proves the parent shell's pipefail state.
        if (previous_separator != '&&' and len(segment) == 3 and
                segment[0] == 'set' and segment[2] == 'pipefail' and
                re.fullmatch(r'[-+][A-Za-z]*o', segment[1])):
            enabled = segment[1].startswith('-')
        elif segment:
            enabled = False
        segment = []
        previous_separator = token
    return enabled


def classify_command(command: str) -> Optional[str]:
    if any((ord(c) < 32 and c != "\t") or ord(c) == 127 for c in command):
        return None
    if has_ambiguous_operator(command):
        return "ambiguous"
    # Expansions and hash comments can hide the command the shell ran.
    # Reject them rather than letting shlex misclassify the evidence.
    if '$' in command or '#' in command:
        return "ambiguous"
    try:
        lexer = shlex.shlex(command, posix=True, punctuation_chars=True)
        lexer.whitespace_split = True
        tokens = list(lexer)
    except ValueError:
        return None
    if any("`" in token or "$(" in token for token in tokens):
        return None
    for token in tokens:
        if token and all(c in "();<>|&" for c in token) and token not in OPERATORS:
            return None
    filtered = []  # type: List[str]
    i = 0
    while i < len(tokens):
        token = tokens[i]
        if token in REDIRECTS:
            if i + 1 == len(tokens) or tokens[i + 1] in OPERATORS:
                return None
            if filtered and filtered[-1].isdigit():
                filtered.pop()
            i += 2
        else:
            filtered.append(token)
            i += 1
    last = []  # type: List[str]
    for token in filtered:
        if token in (";", "&&"):
            last = []
        else:
            last.append(token)
    if not last:
        return None
    stages = [[]]  # type: List[List[str]]
    for token in last:
        if token == "|":
            stages.append([])
        else:
            stages[-1].append(token)
    if any(not stage for stage in stages):
        return None
    args = stages[0][:]
    while args and re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", args[0]):
        args.pop(0)
    if not args:
        return None
    program = args.pop(0).rsplit("/", 1)[-1]
    runner = ""
    package_script = False
    if program in ("pytest", "py.test"):
        runner = "pytest"
    elif re.fullmatch(r"python(3(\.[0-9]+)?)?", program):
        while args and args[0] in ("-B", "-u", "-O", "-E", "-s", "-S", "-I", "-b"):
            args.pop(0)
        if len(args) < 2 or args[0] != "-m" or args[1] not in ("pytest", "unittest"):
            return None
        runner = args[1]
        args = args[2:]
    elif program == "go" and args and args[0] == "test":
        runner = "go"
        args = args[1:]
    elif program == "jest":
        runner = "jest"
    elif program == "npx" and args and args[0] == "jest":
        runner = "jest"
        args = args[1:]
    elif program in ("npm", "yarn", "pnpm"):
        package_script = True
        if args[:2] == ["run", "test"]:
            args = args[2:]
        elif args[:1] == ["test"]:
            args = args[1:]
        else:
            return None
        runner = "jest"
        args = [arg for arg in args if arg != "--"]
    else:
        return None
    if is_informational(runner, args):
        return "ambiguous" if package_script or len(stages) > 1 else "informational"
    if is_narrowed(runner, args):
        return "narrowed"
    if len(stages) > 1 and not effective_pipefail(filtered):
        return "pipe-masked"
    return "clean"


def is_informational(runner: str, args: List[str]) -> bool:
    for arg in args:
        flag = arg.split("=", 1)[0]
        if flag in ("--help", "--version", "-help", "-h", "-V"):
            return True
        if runner == "unittest" and flag.startswith("--") and len(flag) > 2 and "--help".startswith(flag):
            return True
        if runner == "jest" and flag in ("--showConfig", "--show-config"):
            return True
        if runner == "pytest" and flag in ("--fixtures", "--funcargs", "--fixtures-per-test", "--markers", "--setup-plan", "--setup-only"):
            return True
        if runner in ("pytest", "unittest") and re.fullmatch(r"-[qv]*[hV][qv]*", flag):
            return True
    return False


def pytest_short_filter(arg: str) -> bool:
    """Check bundled options until an option consumes the remaining value."""
    if not arg.startswith('-') or arg.startswith('--'):
        return False
    for char in arg[1:]:
        if char in 'km':
            return True
        if char in 'rcWpo' or not char.isalpha():
            return False
    return False


def is_narrowed(runner: str, args: List[str]) -> bool:
    if runner == "unittest":
        positional = [arg for arg in args if not arg.startswith("-")]
        return any(arg.startswith("-k") or re.match(r'^-[vqfcb]*p', arg)
                   or (len(arg.split('=', 1)[0]) >= 3 and '--pattern'.startswith(arg.split('=', 1)[0]))
                   for arg in args) or bool(positional and positional[0] != "discover")
    for index, arg in enumerate(args):
        flag = arg.split("=", 1)[0]
        positional = not arg.startswith("-")
        if runner == "pytest":
            if flag in ("-k", "-m", "--lf", "--last-failed", "--deselect", "--ignore", "--ignore-glob", "--collect-only", "--co") or (len(arg) > 2 and (arg.startswith("-k") or arg.startswith("-m"))) or pytest_short_filter(arg) or (positional and (arg.endswith(".py") or "::" in arg)):
                return True
        elif runner == "go":
            name = flag[2:] if flag.startswith("--") else flag[1:] if flag.startswith("-") else ""
            if name.startswith("test."):
                name = name[5:]
            if name in ("run", "skip", "list") or (positional and arg.endswith(".go")):
                return True
            if name == "count":
                value = arg.split("=", 1)[1] if "=" in arg else args[index + 1] if index + 1 < len(args) else ""
                if not value or re.fullmatch(r"[-+]?0(?:[xXbBoO]_?)?[0_]*", value):
                    return True
        elif runner == "jest":
            if flag in ("-t", "--testNamePattern", "--testPathPattern", "--findRelatedTests", "--onlyChanged", "-o", "--changedSince", "--onlyFailures", "--listTests") or (positional and arg.endswith((".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs"))):
                return True
    return False
