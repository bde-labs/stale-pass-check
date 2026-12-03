"""Conservatively classify shell command text."""
import re
import shlex
from typing import List, Optional, Tuple

OPERATORS = {"|", "&&", ";", ">", ">>", "<", ">&"}
REDIRECTS = {">", ">>", "<", ">&"}
REDIRECT_OPERATORS = {"<", ">", ">>", "<>", ">|", ">&", "<&", "&>", "&>>", "<<", "<<<"}
SHELL_OPERATOR_PARTS = (
    "<<<", "&>>", ";;&", "<<", ">>", "<>", ">|", ">&", "<&", "&>",
    "||", "&&", "|&", "<(", ">(", ";;", ";&", "<", ">", "|", "&", ";", "(", ")",
)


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
        if (segment and segment[0] == 'set' and
                any(arg == 'noexec' or (arg.startswith('-') and not arg.startswith('--') and 'n' in arg[1:])
                    for arg in segment[1:])):
            return False
        if (previous_separator != '&&' and len(segment) == 3 and
                segment[0] == 'set' and segment[2] == 'pipefail' and
                segment[1] in ('-o', '-eo')):
            enabled = True
        elif segment:
            enabled = False
        segment = []
        previous_separator = token
    return enabled


def is_operator_token(token: str) -> bool:
    return bool(token) and all(c in "();<>|&" for c in token)


def parse_runner(segment: List[str]) -> Optional[Tuple[str, List[str], List[str], bool]]:
    """Identify a recognized test runner and return (runner, args, assignments, package_script)."""
    args = segment[:]
    assignments = []  # type: List[str]
    while args and re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", args[0]):
        assignments.append(args.pop(0))
    if not args:
        return None
    program = args.pop(0).rsplit("/", 1)[-1]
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
        if args and args[0] == "--":
            args = args[1:]
    else:
        return None
    return runner, args, assignments, package_script


def split_operator_token(token: str) -> List[str]:
    """Split fused shlex punctuation tokens into individual shell operators."""
    parts = []  # type: List[str]
    pos = 0
    while pos < len(token):
        for op in SHELL_OPERATOR_PARTS:
            if token.startswith(op, pos):
                parts.append(op)
                pos += len(op)
                break
        else:
            parts.append(token[pos])
            pos += 1
    return parts


def has_recognized_runner(tokens: List[str]) -> bool:
    """Return True if any shell segment invokes a recognized test runner."""
    expanded = []  # type: List[str]
    for token in tokens:
        if is_operator_token(token):
            expanded.extend(split_operator_token(token))
        else:
            expanded.append(token)
    segment = []  # type: List[str]
    i = 0
    while i < len(expanded):
        token = expanded[i]
        if is_operator_token(token):
            if token in REDIRECT_OPERATORS:
                if segment and segment[-1].isdigit():
                    segment.pop()
                if (token == "<<" and i + 2 < len(expanded) and expanded[i + 1] == "-"
                        and not is_operator_token(expanded[i + 2])):
                    i += 3
                    continue
                if i + 1 < len(expanded) and not is_operator_token(expanded[i + 1]):
                    i += 2
                    continue
                i += 1
                continue
            if segment and parse_runner(segment) is not None:
                return True
            segment = []
            i += 1
        else:
            segment.append(token)
            i += 1
    return bool(segment and parse_runner(segment) is not None)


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
        if is_operator_token(token) and token not in OPERATORS:
            return "ambiguous" if has_recognized_runner(tokens) else None
    filtered = []  # type: List[str]
    i = 0
    while i < len(tokens):
        token = tokens[i]
        if token in REDIRECTS:
            if i + 1 == len(tokens) or tokens[i + 1] in OPERATORS:
                return None
            if filtered and filtered[-1].isdigit():
                # shlex loses whether the number was adjacent to the redirect.
                # Only accept the common unambiguous stderr duplication form.
                if not (filtered[-1] == "2" and token == ">&" and
                        command.count(">&") == 1 and re.search(r"(?<!\S)2>&", command)):
                    return "ambiguous"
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
    parsed = parse_runner(stages[0])
    if parsed is None:
        return None
    runner, args, assignments, package_script = parsed
    if runner == "go" and any(item.startswith("GOFLAGS=") and item != "GOFLAGS=" for item in assignments):
        return "narrowed"
    if runner == "pytest" and any(item.startswith("PYTEST_ADDOPTS=") and item != "PYTEST_ADDOPTS=" for item in assignments):
        return "ambiguous"
    if is_informational(runner, args):
        return "ambiguous" if package_script or len(stages) > 1 else "informational"
    if is_narrowed(runner, args):
        return "narrowed"
    if len(stages) > 1 and not effective_pipefail(filtered):
        return "pipe-masked"
    return "clean"


JEST_NARROWING_FLAGS = {
    "-c", "--config",
    "-t", "--testNamePattern", "--test-name-pattern",
    "--testPathPattern", "--test-path-pattern",
    "--testPathPatterns", "--test-path-patterns",
    "--testPathIgnorePatterns", "--test-path-ignore-patterns",
    "--testMatch", "--test-match",
    "--testRegex", "--test-regex",
    "--findRelatedTests", "--find-related-tests",
    "-o", "--onlyChanged", "--only-changed",
    "--changedSince", "--changed-since",
    "--changedFilesWithAncestor", "--changed-files-with-ancestor",
    "--lastCommit", "--last-commit",
    "-f", "--onlyFailures", "--only-failures",
    "--listTests", "--list-tests",
    "--runTestsByPath", "--run-tests-by-path",
    "--shard",
    "--filter",
    "--selectProjects", "--select-projects",
    "--ignoreProjects", "--ignore-projects",
    "--projects",
    "--roots",
    "--rootDir", "--root-dir",
    "--preset",
    "--runner",
    "--testRunner", "--test-runner",
    "--modulePathIgnorePatterns", "--module-path-ignore-patterns",
    "--testFailureExitCode", "--test-failure-exit-code",
    "--testSequencer", "--test-sequencer",
}


def jest_short_informational(arg: str) -> bool:
    """Check bundled Jest short options for -h/-v before a value-taking short option."""
    if not arg.startswith("-") or arg.startswith("--") or len(arg) < 2:
        return False
    for char in arg[1:]:
        if char in "hv":
            return True
        if char in "ct" or not char.isalpha():
            return False
    return False


def jest_short_filter(arg: str) -> bool:
    """Check bundled Jest short options for narrowing flags."""
    if not arg.startswith("-") or arg.startswith("--") or len(arg) < 2:
        return False
    for char in arg[1:]:
        if char in "ctof":
            return True
        if not char.isalpha():
            return False
    return False


def is_informational(runner: str, args: List[str]) -> bool:
    if runner == "go":
        compile_only = False
        for arg in args:
            # Everything after -args belongs to the test binary, not go test.
            if arg in ("-args", "--args"):
                break
            flag, separator, value = arg.partition("=")
            if flag in ("-c", "--c"):
                compile_only = not (separator and value.lower() in ("false", "f", "0"))
        if compile_only:
            return True
    for arg in args:
        if runner == "jest" and arg == "--":
            break
        flag = arg.split("=", 1)[0]
        if flag in ("--help", "--version", "-help", "-h", "-V"):
            return True
        if runner == "unittest" and flag.startswith("--") and len(flag) > 2 and "--help".startswith(flag):
            return True
        if runner == "jest" and (flag in ("-v", "--showConfig", "--show-config", "--init", "--clearCache", "--clear-cache")
                                 or jest_short_informational(flag)):
            return True
        if runner == "pytest" and flag in ("--fixtures", "--funcargs", "--fixtures-per-test", "--markers", "--setup-plan", "--setup-only", "--cache-show"):
            return True
        if runner in ("pytest", "unittest") and re.fullmatch(r"-[qv]*[hV][qv]*", flag):
            return True
    return False


def pytest_short_filter(arg: str) -> bool:
    """Check bundled options until an option consumes the remaining value."""
    if not arg.startswith('-') or arg.startswith('--'):
        return False
    for char in arg[1:]:
        if char in 'kmc':
            return True
        if char in 'rWpo' or not char.isalpha():
            return False
    return False


def is_narrowed(runner: str, args: List[str]) -> bool:
    if runner == "unittest":
        if "--" in args and args.index("--") < len(args) - 1:
            return True
        positional = []
        skip_value = False
        for arg in args:
            if skip_value:
                skip_value = False
            elif ((arg.startswith("--") and len(arg) >= 3 and "--durations".startswith(arg)) or re.fullmatch(r"-[vqfcb]*t", arg) or
                  (arg.startswith("--") and len(arg) >= 3 and "--top-level-directory".startswith(arg))):
                skip_value = True
            elif not arg.startswith("-"):
                positional.append(arg)
        return any(arg.startswith("-k") or re.match(r'^-[vqfcb]*p', arg)
                   or re.match(r'^-[vqfcb]*s', arg)
                   or (len(arg.split('=', 1)[0]) >= 3 and any(option.startswith(arg.split('=', 1)[0]) for option in ('--pattern', '--start-directory')))
                   for arg in args) or bool(positional and (positional[0] != "discover" or args[0] != "discover" or len(positional) > 1))
    skip_pytest_value = False
    skip_jest_value = False
    skip_go_value = False
    go_recursive = False
    for index, arg in enumerate(args):
        if runner == "go" and skip_go_value:
            skip_go_value = False
            continue
        if runner == "jest" and skip_jest_value:
            if arg.startswith("-"):
                return True
            skip_jest_value = False
            continue
        if runner == "pytest" and skip_pytest_value:
            if arg.startswith("-"):
                return True
            skip_pytest_value = False
            continue
        flag = arg.split("=", 1)[0]
        positional = not arg.startswith("-")
        if runner == "pytest":
            if "--" in args[:index]:
                return True
            if re.match(r"^-[qvxsl]*o", arg) or (flag.startswith("--") and len(flag) >= 3 and "--override-ini".startswith(flag)):
                return True
            if flag.startswith("--") and len(flag) >= 5 and any(option.startswith(flag) for option in ("--noconftest", "--confcutdir")):
                return True
            if arg in ("--color", "--tb", "--capture", "--junitxml", "--junit-xml", "--durations", "--durations-min", "--log-cli-level", "--log-level", "--log-file-level", "--log-file", "--junit-prefix", "--code-highlight", "--log-format", "--log-date-format", "--log-cli-format", "--log-cli-date-format", "--log-file-format", "--log-file-date-format", "--log-file-mode", "--verbosity", "--show-capture", "--maxfail", "--basetemp", "--assert", "--import-mode", "-p", "-W", "-r") or re.fullmatch(r"-[qvxsl]*r", arg):
                skip_pytest_value = True
                continue
            if flag in ("-k", "-m", "--lf", "--last-failed", "--deselect", "--ignore", "--ignore-glob", "--collect-only", "--co", "--config-file", "--sw", "--stepwise", "--sw-skip", "--stepwise-skip", "--noconftest", "--confcutdir") or (len(arg) > 2 and (arg.startswith("-k") or arg.startswith("-m"))) or pytest_short_filter(arg) or positional:
                return True
        elif runner == "go":
            if arg == "--":
                return True
            if positional and arg == "./...":
                go_recursive = True
            name = flag[2:] if flag.startswith("--") else flag[1:] if flag.startswith("-") else ""
            if name.startswith("test."):
                name = name[5:]
            if (name == "short" and ("=" not in arg or arg.split("=", 1)[1].lower() not in ("false", "0", "f"))) or name in ("run", "skip", "list", "exec", "args", "n") or (positional and arg != "./..."):
                return True
            if name == "count":
                value = arg.split("=", 1)[1] if "=" in arg else args[index + 1] if index + 1 < len(args) else ""
                if not value or value.startswith("-") or re.fullmatch(r"[+]?0(?:[xXbBoO]_?)?[0_]*", value):
                    return True
                if "=" not in arg:
                    skip_go_value = True
            elif name in ("timeout", "parallel", "coverprofile", "coverpkg", "p", "cpu", "vet", "mod", "shuffle"):
                if "=" not in arg:
                    value = args[index + 1] if index + 1 < len(args) else ""
                    if not value or value.startswith("-"):
                        return True
                    skip_go_value = True
            elif name and name not in ("v", "race", "cover", "failfast", "fullpath", "json", "x", "work", "short", "c", "benchmem"):
                # Unknown flags may consume the next token, including ./....
                return True
        elif runner == "jest":
            if "--" in args[:index]:
                return True
            if arg in ("--maxWorkers", "--max-workers", "-w", "--coverageDirectory", "--coverage-directory",
                       "--testEnvironment", "--test-environment", "--env", "--outputFile", "--output-file"):
                skip_jest_value = True
                continue
            if flag in ("--watch", "--watchAll", "--watch-all"):
                if "=" not in arg or arg.split("=", 1)[1].lower() != "false":
                    return True
                continue
            if flag in JEST_NARROWING_FLAGS or jest_short_filter(flag) or positional:
                return True
    return bool((runner == "pytest" and skip_pytest_value) or (runner == "jest" and skip_jest_value)
                or (runner == "go" and (skip_go_value or not go_recursive)))
