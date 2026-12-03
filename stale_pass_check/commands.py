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


def effective_pipefail(segments: List[Tuple[str, List[str]]], redirect_stages: Optional[set] = None) -> bool:
    """Accept only a known final pipefail setting from preceding set commands."""
    redirect_seg_idxs = {s for s, _ in redirect_stages} if redirect_stages else set()
    enabled = False
    for seg_idx, (previous_separator, segment) in enumerate(segments):
        # Only a direct, unconditional and fully understood set invocation
        # proves the parent shell's pipefail state.
        if (segment and segment[0] == 'set' and
                any(arg == 'noexec' or (arg.startswith('-') and not arg.startswith('--') and 'n' in arg[1:])
                    for arg in segment[1:])):
            return False
        has_redirect = seg_idx in redirect_seg_idxs
        if (previous_separator != '&&' and not has_redirect and len(segment) == 3 and
                segment[0] == 'set' and segment[2] == 'pipefail' and
                segment[1] in ('-o', '-eo')):
            enabled = True
        elif segment:
            enabled = False
    return enabled


def is_operator_token(token: str) -> bool:
    return bool(token) and all(c in "();<>|&" for c in token)


PACKAGE_MANAGER_AMBIGUOUS_FLAGS = {
    "--ignore-scripts",
    "--script-shell",
    "--if-present",
    "--dry-run",
    "--no-scripts",
    "--userconfig",
    "--globalconfig",
    "--npmrc",
    "--shell",
    "-h",
    "-?",
    "--help",
    "-v",
    "-V",
    "--version",
    "--versions",
    "--usage",
}
PACKAGE_MANAGER_NARROWING_FLAGS = {
    "-w", "--workspace", "--workspaces", "-ws",
    "--include-workspace-root", "--exclude-workspace",
    "--prefix", "-C", "--cwd", "--dir",
    "--filter", "-F", "--workspace-root", "-r", "--recursive",
    "--scope",
}
PACKAGE_MANAGER_VALUE_FLAGS = {
    "--script-shell", "--userconfig", "--globalconfig", "--npmrc", "--shell",
    "-w", "--workspace", "--prefix", "-C", "--cwd", "--dir",
    "--filter", "-F", "--scope",
}
PACKAGE_MANAGER_AMBIGUOUS_ENV_VARS = {
    "npm_config_ignore_scripts",
    "npm_config_script_shell",
    "npm_config_dry_run",
    "npm_config_if_present",
    "npm_config_userconfig",
    "npm_config_globalconfig",
    "npm_config_shell",
    "npm_config_usage",
}
PACKAGE_MANAGER_NARROWING_ENV_VARS = {
    "npm_config_workspace",
    "npm_config_workspaces",
    "npm_config_include_workspace_root",
    "npm_config_prefix",
}


def is_tracked_env_var(name: str) -> bool:
    """Return True if name is a tracked runner or package-manager environment variable."""
    if name in ("PYTEST_ADDOPTS", "GOFLAGS"):
        return True
    lowered = name.lower()
    return (
        lowered in PACKAGE_MANAGER_AMBIGUOUS_ENV_VARS
        or lowered in PACKAGE_MANAGER_NARROWING_ENV_VARS
    )


def classify_package_manager_flags(program: str, pre_pm_args: List[str], post_pm_args: List[str]) -> Optional[str]:
    """Classify npm/yarn/pnpm execution or workspace-scoping flags before `--`."""
    narrowed = False
    skip_value = False
    for arg in pre_pm_args:
        if skip_value:
            if arg.startswith("-"):
                return "ambiguous"
            skip_value = False
            continue
        flag, sep, _ = arg.partition("=")
        if flag in PACKAGE_MANAGER_NARROWING_FLAGS:
            narrowed = True
            if not sep and flag in PACKAGE_MANAGER_VALUE_FLAGS:
                skip_value = True
            continue
        return "ambiguous"
    skip_value = False
    for arg in post_pm_args:
        if skip_value:
            if arg.startswith("-"):
                return "ambiguous"
            skip_value = False
            continue
        flag, sep, value = arg.partition("=")
        if flag in PACKAGE_MANAGER_AMBIGUOUS_FLAGS:
            if flag in ("--ignore-scripts", "--dry-run", "--if-present") and sep and value.lower() in ("false", "0", "f"):
                continue
            return "ambiguous"
        if flag in PACKAGE_MANAGER_NARROWING_FLAGS:
            narrowed = True
            if not sep and flag in PACKAGE_MANAGER_VALUE_FLAGS:
                skip_value = True
            continue
        if program == "npm" and arg.startswith("-"):
            return "ambiguous"
        if not sep and flag in PACKAGE_MANAGER_VALUE_FLAGS:
            skip_value = True
    return "narrowed" if narrowed else None


def parse_runner(
    segment: List[str],
    raw_segment: Optional[List[str]] = None,
) -> Optional[Tuple[str, List[str], List[str], bool, Optional[str]]]:
    """Identify a recognized test runner and return (runner, args, assignments, package_script, pm_status)."""
    args = segment[:]
    raws = raw_segment[:] if raw_segment is not None else None
    assignments = []  # type: List[str]
    while args and re.match(r"^[A-Za-z_][A-Za-z0-9_]*\+?=", args[0]):
        if raws is not None and not re.match(r"^[A-Za-z_][A-Za-z0-9_]*\+?=", raws[0]):
            break
        assignments.append(args.pop(0))
        if raws is not None:
            raws.pop(0)
    if not args:
        return None
    program = args.pop(0).rsplit("/", 1)[-1]
    package_script = False
    pm_status = None  # type: Optional[str]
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
        pre_pm_args = []  # type: List[str]
        idx = 0
        while idx < len(args) and args[idx].startswith("-"):
            token = args[idx]
            pre_pm_args.append(token)
            idx += 1
            flag, sep, _ = token.partition("=")
            if not sep and flag in PACKAGE_MANAGER_VALUE_FLAGS and idx < len(args):
                pre_pm_args.append(args[idx])
                idx += 1
        rest = args[idx:]
        if rest[:2] == ["run", "test"]:
            rest = rest[2:]
        elif rest[:1] == ["test"]:
            rest = rest[1:]
        else:
            return None
        runner = "jest"
        post_pm_args = []  # type: List[str]
        if rest and rest[0] == "--":
            args = rest[1:]
        else:
            sep_idx = rest.index("--") if "--" in rest else len(rest)
            post_pm_args = rest[:sep_idx]
            args = rest
        pm_status = classify_package_manager_flags(program, pre_pm_args, post_pm_args)
    else:
        return None
    return runner, args, assignments, package_script, pm_status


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


def segment_has_runner(segment: List[str]) -> bool:
    """Return True if a shell segment invokes a recognized test runner."""
    if not segment:
        return False
    trimmed, _, _, _ = strip_shell_leaders(segment)
    if not trimmed:
        return False
    if parse_runner(trimmed) is not None:
        return True
    rest = trimmed[:]
    while rest and re.match(r"^[A-Za-z_][A-Za-z0-9_]*\+?=", rest[0]):
        rest.pop(0)
    unwrapped = strip_builtin_wrappers(rest)
    return bool(unwrapped and parse_runner(unwrapped) is not None)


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
            if segment_has_runner(segment):
                return True
            segment = []
            i += 1
        else:
            segment.append(token)
            i += 1
    return segment_has_runner(segment)


SPECIAL_BUILTINS = {":", ".", "break", "continue", "eval", "exec", "export", "readonly", "return", "set", "shift", "times", "trap", "unset"}
VALID_SET_FLAGS = set("abefhkmnptuvxBCEHPTo")
VALID_SET_O_OPTIONS = {
    "allexport", "braceexpand", "emacs", "errexit", "errtrace", "functrace",
    "hashall", "histexpand", "history", "ignoreeof", "interactive-comments",
    "keyword", "monitor", "noclobber", "noexec", "noglob", "nolog", "notify",
    "nounset", "onecmd", "physical", "pipefail", "posix", "privileged",
    "verbose", "vi", "xtrace",
}
VALID_DECLARE_FLAGS = set("aAfFgIilnprtux")
RESERVED_LEADERS = {"then", "elif", "else", "do", "!"}


def ends_with_redirect_op(parts: List[str], last_non_ws: Optional[int] = None) -> bool:
    """Return True if parts ends with an unquoted shell redirection operator in O(1) time."""
    if last_non_ws is None:
        idx = len(parts) - 1
        while idx >= 0 and parts[idx] in (" ", "\t"):
            idx -= 1
    else:
        idx = last_non_ws
    if idx < 0:
        return False
    tail = "".join(parts[max(0, idx - 2):idx + 1])
    return tail.endswith(("<", ">", ">&", "<&", ">|", "<<-"))


BACKTICK_PLACEHOLDER = "@BT@"


def segment_has_dynamic_runner(segment: List[str]) -> bool:
    """Return True if a backtick placeholder sits in runner or required subcommand position."""
    if not segment:
        return False
    trimmed, _, _, _ = strip_shell_leaders(segment)
    if not trimmed:
        return False
    rest = trimmed[:]
    while rest and re.match(r"^[A-Za-z_][A-Za-z0-9_]*\+?=", rest[0]):
        rest.pop(0)
    if not rest:
        return False
    unwrapped = strip_builtin_wrappers(rest)
    if unwrapped is None:
        return any(BACKTICK_PLACEHOLDER in tok for tok in rest)
    if not unwrapped:
        return False
    head = unwrapped[0]
    if BACKTICK_PLACEHOLDER in head:
        return True
    program = head.rsplit("/", 1)[-1]
    args = unwrapped[1:]
    if program == "go":
        return bool(args and BACKTICK_PLACEHOLDER in args[0])
    if program == "npx":
        return bool(args and BACKTICK_PLACEHOLDER in args[0])
    if program in ("npm", "yarn", "pnpm"):
        idx = 0
        while idx < len(args) and args[idx].startswith("-"):
            token = args[idx]
            if BACKTICK_PLACEHOLDER in token:
                return True
            idx += 1
            flag, sep, _ = token.partition("=")
            if not sep and flag in PACKAGE_MANAGER_VALUE_FLAGS and idx < len(args):
                idx += 1
        if idx >= len(args):
            return False
        if BACKTICK_PLACEHOLDER in args[idx]:
            return True
        return args[idx] == "run" and idx + 1 < len(args) and BACKTICK_PLACEHOLDER in args[idx + 1]
    if re.fullmatch(r"python(3(\.[0-9]+)?)?", program):
        idx = 0
        while idx < len(args) and args[idx] in ("-B", "-u", "-O", "-E", "-s", "-S", "-I", "-b"):
            idx += 1
        if idx >= len(args):
            return False
        if BACKTICK_PLACEHOLDER in args[idx]:
            return True
        return args[idx] == "-m" and idx + 1 < len(args) and BACKTICK_PLACEHOLDER in args[idx + 1]
    return False


def has_dynamic_runner_tokens(tokens: List[str]) -> bool:
    """Return True if any shell segment places a backtick placeholder in runner/subcommand position."""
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
            if segment_has_dynamic_runner(segment):
                return True
            segment = []
            i += 1
        else:
            segment.append(token)
            i += 1
    return segment_has_dynamic_runner(segment)


def extract_backtick_parts(command: str) -> Tuple[str, str, List[str]]:
    """Strip unquoted/double-quoted backtick substitutions; return (compact, spaced, bodies)."""
    compact, spaced, _, bodies = _extract_backtick_variants(command)
    return compact, spaced, bodies


def _extract_backtick_variants(command: str) -> Tuple[str, str, str, List[str]]:
    """Strip backtick substitutions; return (compact, spaced, marked, bodies)."""
    compact = []  # type: List[str]
    spaced = []  # type: List[str]
    marked = []  # type: List[str]
    bodies = []  # type: List[str]
    last_non_ws = -1
    i = 0
    n = len(command)
    quote = ""
    while i < n:
        ch = command[i]
        if quote == "'":
            if ch == "'":
                quote = ""
            compact.append(ch)
            if ch not in (" ", "\t"):
                last_non_ws = len(compact) - 1
            spaced.append(ch)
            marked.append(ch)
            i += 1
        elif ch == "\\" and i + 1 < n:
            nxt = command[i + 1]
            compact.append(ch)
            last_non_ws = len(compact) - 1
            compact.append(nxt)
            if nxt not in (" ", "\t"):
                last_non_ws = len(compact) - 1
            spaced.append(ch)
            spaced.append(nxt)
            marked.append(ch)
            marked.append(nxt)
            i += 2
        elif not quote and ch in ("'", '"'):
            quote = ch
            compact.append(ch)
            last_non_ws = len(compact) - 1
            spaced.append(ch)
            marked.append(ch)
            i += 1
        elif quote == '"' and ch == '"':
            quote = ""
            compact.append(ch)
            last_non_ws = len(compact) - 1
            spaced.append(ch)
            marked.append(ch)
            i += 1
        elif ch == "`":
            in_dquote = quote == '"'
            escapable = ("\\", "$", "`", '"') if in_dquote else ("\\", "$", "`")
            buf = []  # type: List[str]
            i += 1
            while i < n:
                inner = command[i]
                if inner == "`":
                    i += 1
                    break
                if inner == "\\" and i + 1 < n and command[i + 1] in escapable:
                    buf.append(command[i + 1])
                    i += 2
                    continue
                buf.append(inner)
                i += 1
            bodies.append("".join(buf))
            if not in_dquote and ends_with_redirect_op(compact, last_non_ws):
                compact.append("_")
                last_non_ws = len(compact) - 1
                spaced.append("_")
                marked.append("_")
            else:
                # compact preserves fused/quoted tokens like "`echo -n`"pytest and py`true`test
                spaced.append(" ")
                marked.append(BACKTICK_PLACEHOLDER)
        else:
            compact.append(ch)
            if ch not in (" ", "\t"):
                last_non_ws = len(compact) - 1
            spaced.append(ch)
            marked.append(ch)
            i += 1
    return "".join(compact), "".join(spaced), "".join(marked), bodies


def has_backtick_runner(command: str, tokens: List[str], depth: int = 4) -> bool:
    """Return True if a command with backticks invokes a recognized test runner."""
    if depth <= 0:
        return True
    if has_recognized_runner(tokens) or has_unquoted_brace_expansion_with_runner(command, tokens):
        return True
    compact, spaced, marked, bodies = _extract_backtick_variants(command)
    if bodies:
        for variant in (compact, spaced):
            try:
                stripped_lexer = shlex.shlex(variant, posix=True, punctuation_chars=True)
                stripped_lexer.whitespace_split = True
                stripped_tokens = list(stripped_lexer)
            except ValueError:
                return True
            if has_recognized_runner(stripped_tokens) or has_unquoted_brace_expansion_with_runner(variant, stripped_tokens):
                return True
        try:
            marked_lexer = shlex.shlex(marked, posix=True, punctuation_chars=True)
            marked_lexer.whitespace_split = True
            marked_tokens = list(marked_lexer)
        except ValueError:
            return True
        if has_recognized_runner(marked_tokens) or has_dynamic_runner_tokens(marked_tokens):
            return True
    for body in bodies:
        try:
            sub_lexer = shlex.shlex(body, posix=True, punctuation_chars=True)
            sub_lexer.whitespace_split = True
            sub_tokens = list(sub_lexer)
        except ValueError:
            return True
        if "`" in body:
            if has_backtick_runner(body, sub_tokens, depth - 1):
                return True
        elif has_recognized_runner(sub_tokens) or has_unquoted_brace_expansion_with_runner(body, sub_tokens):
            return True
    return False


def strip_shell_leaders(args: List[str]) -> Tuple[List[str], bool, bool, List[str]]:
    """Strip leading compound/reserved words; return (remaining, saw_compound, saw_function, loop_vars)."""
    out = args[:]
    saw_compound = False
    saw_function = False
    loop_vars = []  # type: List[str]
    while out:
        word = out[0]
        if word in ("for", "select"):
            saw_compound = True
            out.pop(0)
            if out and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", out[0]):
                loop_vars.append(out.pop(0))
            if out and out[0] == "do":
                continue
            out = []
            break
        if word in ("if", "while", "until", "case", "{", "fi", "done", "esac", "}"):
            saw_compound = True
            out.pop(0)
        elif word in RESERVED_LEADERS:
            saw_compound = True
            out.pop(0)
        elif word == "function":
            saw_compound = True
            saw_function = True
            out.pop(0)
            if out:
                out.pop(0)
        elif word == "time":
            saw_compound = True
            out.pop(0)
            while out and out[0] == "-p":
                out.pop(0)
            if out and out[0] == "--":
                out.pop(0)
        else:
            break
    return out, saw_compound, saw_function, loop_vars


def strip_builtin_wrappers(args: List[str]) -> Optional[List[str]]:
    """Strip leading builtin/command wrappers; return None if query-only or invalid flags."""
    out = args[:]
    while out:
        if out[0] == "builtin":
            out.pop(0)
            if out and out[0] == "--":
                out.pop(0)
            elif out and out[0].startswith("-"):
                return None
        elif out[0] == "command":
            out.pop(0)
            while out and out[0].startswith("-") and len(out[0]) > 1 and out[0] != "--":
                flag = out.pop(0)
                if any(ch not in ("p", "v", "V") for ch in flag[1:]):
                    return None
                if "v" in flag[1:] or "V" in flag[1:]:
                    return None
            if out and out[0] == "--":
                out.pop(0)
            elif out and out[0] == "-":
                return None
        else:
            break
    return out


def parse_var_spec(spec: str) -> Optional[Tuple[str, Optional[str], bool]]:
    """Parse NAME, NAME=VAL, or NAME+=VAL into (name, value_or_None, is_append)."""
    match = re.match(r"^([A-Za-z_][A-Za-z0-9_]*)(\+?=)(.*)$", spec)
    if match:
        return match.group(1), match.group(3), match.group(2) == "+="
    if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", spec):
        return spec, None, False
    return None


BRACE_INT_SEQ_RE = re.compile(r"^([+-]?[0-9]+)\.\.([+-]?[0-9]+)(?:\.\.([+-]?[0-9]+))?$")
BRACE_CHAR_SEQ_RE = re.compile(r"^([A-Za-z])\.\.([A-Za-z])(?:\.\.([+-]?[0-9]+))?$")
BRACE_EXPAND_WORD_CAP = 64
BRACE_EXPAND_TOTAL_CAP = 256


def split_raw_shell_words(command: str) -> List[str]:
    """Split command into raw shell words/operators while preserving quotes and escapes."""
    words = []  # type: List[str]
    n = len(command)
    i = 0
    while i < n:
        ch = command[i]
        if ch in (" ", "\t"):
            i += 1
            continue
        if ch in "();<>|&":
            start = i
            while i < n and command[i] in "();<>|&":
                i += 1
            words.append(command[start:i])
            continue
        start = i
        quote = ""
        while i < n:
            c = command[i]
            if quote == "'":
                if c == "'":
                    quote = ""
                i += 1
            elif c == "\\" and i + 1 < n:
                i += 2
            elif quote == '"':
                if c == '"':
                    quote = ""
                i += 1
            elif c in ("'", '"'):
                quote = c
                i += 1
            elif c in (" ", "\t") or c in "();<>|&":
                break
            else:
                i += 1
        words.append(command[start:i])
    return words


INT64_MIN = -(1 << 63)
INT64_MAX = (1 << 63) - 1
BRACE_MAX_PAD_WIDTH = 64


def parse_int64_token(raw: str) -> Optional[int]:
    """Parse a signed base-10 integer within bash's 64-bit range without huge int conversion."""
    neg = raw.startswith("-")
    digits = raw[1:] if raw[0] in "+-" else raw
    nz = digits.lstrip("0") or "0"
    if len(nz) > 19:
        return None
    val = -int(nz) if neg else int(nz)
    if val < INT64_MIN or val > INT64_MAX:
        return None
    return val


def parse_brace_sequence(inner: str, cap: int) -> Tuple[Optional[List[str]], bool]:
    """Expand a bash {start..end[..incr]} sequence if valid; return (items_or_None, cap_exceeded)."""
    m = BRACE_INT_SEQ_RE.fullmatch(inner)
    if m:
        s_raw, e_raw, inc_raw = m.group(1), m.group(2), m.group(3)
        s_val = parse_int64_token(s_raw)
        e_val = parse_int64_token(e_raw)
        if s_val is None or e_val is None:
            return None, False
        if inc_raw is not None:
            inc_val = parse_int64_token(inc_raw)
            if inc_val is None:
                return None, False
            step = abs(inc_val)
        else:
            step = 1
        if step == 0:
            step = 1
        count = (abs(e_val - s_val) // step) + 1
        if count > cap:
            return None, True
        s_digits = s_raw.lstrip("+-")
        e_digits = e_raw.lstrip("+-")
        pad = 0
        if (len(s_digits) > 1 and s_digits[0] == "0") or (len(e_digits) > 1 and e_digits[0] == "0"):
            pad = max(len(s_raw), len(e_raw))
            if pad > BRACE_MAX_PAD_WIDTH:
                return None, True
        delta = step if s_val <= e_val else -step
        items = []  # type: List[str]
        cur = s_val
        for _ in range(count):
            if pad:
                if cur < 0:
                    items.append("-" + str(-cur).zfill(max(0, pad - 1)))
                else:
                    items.append(str(cur).zfill(pad))
            else:
                items.append(str(cur))
            cur += delta
        return items, False
    m = BRACE_CHAR_SEQ_RE.fullmatch(inner)
    if m:
        c1, c2, inc_raw = ord(m.group(1)), ord(m.group(2)), m.group(3)
        if inc_raw is not None:
            inc_val = parse_int64_token(inc_raw)
            if inc_val is None:
                return None, False
            step = abs(inc_val)
        else:
            step = 1
        if step == 0:
            step = 1
        count = (abs(c2 - c1) // step) + 1
        if count > cap:
            return None, True
        delta = step if c1 <= c2 else -step
        return [chr(c1 + idx * delta) for idx in range(count)], False
    return None, False


def find_outermost_brace_expansion(word: str, cap: int = BRACE_EXPAND_WORD_CAP) -> Tuple[Optional[Tuple[int, int, List[str]]], bool]:
    """Find the leftmost outermost valid bash brace expansion in a raw word in O(N)."""
    n = len(word)
    stack = []  # type: List[List]
    valid = []  # type: List[Tuple[int, int, Optional[List[int]], Optional[List[str]]]]
    cap_exceeded = False
    i = 0
    quote = ""
    while i < n:
        ch = word[i]
        if quote == "'":
            if ch == "'":
                quote = ""
            i += 1
        elif ch == "\\" and i + 1 < n:
            i += 2
        elif quote == '"':
            if ch == '"':
                quote = ""
            i += 1
        elif ch in ("'", '"'):
            quote = ch
            i += 1
        elif ch == "{":
            stack.append([i, [], False])
            i += 1
        elif ch == "," and stack:
            stack[-1][1].append(i)
            i += 1
        elif ch == "}" and stack:
            start, commas, has_nested = stack.pop()
            if stack:
                stack[-1][2] = True
            if commas:
                valid.append((start, i, commas, None))
            elif not has_nested:
                seq_items, exceeded = parse_brace_sequence(word[start + 1:i], cap)
                if exceeded:
                    cap_exceeded = True
                    valid.append((start, i, None, []))
                elif seq_items is not None:
                    valid.append((start, i, None, seq_items))
            i += 1
        else:
            i += 1
    if not valid:
        return None, False
    # Pick the valid expansion with the smallest start index (leftmost outermost).
    start, end, commas, seq_items = min(valid, key=lambda item: item[0])
    if commas is not None:
        parts = []  # type: List[str]
        prev = start + 1
        for pos in commas:
            parts.append(word[prev:pos])
            prev = pos + 1
        parts.append(word[prev:end])
        if len(parts) > cap:
            return (start, end, parts[:cap]), True
        return (start, end, parts), False
    if cap_exceeded and seq_items == []:
        return (start, end, []), True
    return (start, end, seq_items or []), False


def expand_raw_word_braces(word: str, cap: int = BRACE_EXPAND_WORD_CAP) -> Tuple[List[str], bool, bool]:
    """Expand bash brace expressions left-to-right (DFS) in one raw word; return (expanded, had_expansion, cap_exceeded)."""
    first, exceeded = find_outermost_brace_expansion(word, cap)
    if first is None:
        return [word], False, False
    if exceeded and not first[2]:
        return [], True, True
    pending = [word]
    done = []  # type: List[str]
    cap_hit = exceeded
    steps = 0
    work = 0
    max_steps = cap * 4
    max_work = max(65536, len(word) * 4)
    while pending:
        steps += 1
        cur = pending.pop()
        work += len(cur)
        if steps > max_steps or work > max_work:
            return done, True, True
        found, sub_exceeded = find_outermost_brace_expansion(cur, cap)
        if sub_exceeded:
            cap_hit = True
        if found is None:
            done.append(cur)
            if len(done) >= cap:
                if pending:
                    cap_hit = True
                return done, True, cap_hit
            continue
        start, end, parts = found
        if not parts:
            return done, True, True
        prefix = cur[:start]
        suffix = cur[end + 1:]
        remaining = cap - len(done)
        if len(parts) > remaining:
            cap_hit = True
            parts = parts[:remaining]
        for part in reversed(parts):
            pending.append(prefix + part + suffix)
        if len(pending) > cap * 2:
            cap_hit = True
            pending = pending[-cap * 2:]
    return done, True, cap_hit


def unquote_raw_word(raw: str) -> Optional[List[str]]:
    """Unquote one raw shell word with shlex; return None on syntax error."""
    try:
        lexer = shlex.shlex(raw, posix=True, punctuation_chars=True)
        lexer.whitespace_split = True
        return list(lexer)
    except ValueError:
        return None


def segment_prefix_can_accept_runner_word(prefix_tokens: List[str]) -> bool:
    """Return True if the next word after prefix_tokens could start or complete a recognized runner."""
    for idx in range(len(prefix_tokens) - 1, -1, -1):
        if prefix_tokens[idx] in ("for", "select"):
            if "do" not in prefix_tokens[idx + 1:]:
                return False
            break
    trimmed, _, _, _ = strip_shell_leaders(prefix_tokens)
    rest = trimmed[:]
    while rest and re.match(r"^[A-Za-z_][A-Za-z0-9_]*\+?=", rest[0]):
        rest.pop(0)
    unwrapped = strip_builtin_wrappers(rest)
    if unwrapped is None:
        return False
    if not unwrapped:
        return True
    prog = unwrapped[0].rsplit("/", 1)[-1]
    tail = unwrapped[1:]
    if prog in ("go", "npx"):
        return len(tail) == 0
    if prog in ("npm", "yarn", "pnpm"):
        return len(tail) == 0 or tail == ["run"]
    if re.fullmatch(r"python(3(\.[0-9]+)?)?", prog):
        while tail and tail[0] in ("-B", "-u", "-O", "-E", "-s", "-S", "-I", "-b"):
            tail = tail[1:]
        return len(tail) == 0 or tail == ["-m"]
    return False


def has_unquoted_brace_expansion_with_runner(command: str, tokens: List[str]) -> bool:
    """Return True if unquoted bash brace expansion is present in a command involving a runner."""
    raw_words = split_raw_shell_words(command)
    expanded_ops = []  # type: List[str]
    any_brace = False
    for raw in raw_words:
        if is_operator_token(raw):
            expanded_ops.extend(split_operator_token(raw))
        else:
            if not any_brace and find_outermost_brace_expansion(raw)[0] is not None:
                any_brace = True
            expanded_ops.append(raw)
    if not any_brace:
        return False
    if has_recognized_runner(tokens):
        return True
    # Split into shell segments while skipping redirection targets, matching has_recognized_runner.
    raw_segments = []  # type: List[List[str]]
    current_seg = []  # type: List[str]
    i = 0
    while i < len(expanded_ops):
        raw = expanded_ops[i]
        if is_operator_token(raw):
            if raw in REDIRECT_OPERATORS:
                if current_seg and current_seg[-1].isdigit():
                    current_seg.pop()
                if (raw == "<<" and i + 2 < len(expanded_ops) and expanded_ops[i + 1] == "-"
                        and not is_operator_token(expanded_ops[i + 2])):
                    i += 3
                    continue
                if i + 1 < len(expanded_ops) and not is_operator_token(expanded_ops[i + 1]):
                    i += 2
                    continue
                i += 1
                continue
            if current_seg:
                raw_segments.append(current_seg)
                current_seg = []
            i += 1
        else:
            current_seg.append(raw)
            i += 1
    if current_seg:
        raw_segments.append(current_seg)

    for seg in raw_segments:
        seg_tokens = []  # type: List[str]
        seg_cap_hit = False
        for raw in seg:
            words, _, cap_hit = expand_raw_word_braces(raw)
            if cap_hit and segment_prefix_can_accept_runner_word(seg_tokens):
                seg_cap_hit = True
            for w in words:
                if len(seg_tokens) >= BRACE_EXPAND_TOTAL_CAP:
                    if segment_prefix_can_accept_runner_word(seg_tokens):
                        seg_cap_hit = True
                    break
                unq = unquote_raw_word(w)
                if unq is None:
                    return True
                seg_tokens.extend(unq)
            if segment_has_runner(seg_tokens):
                return True
        if seg_cap_hit:
            return True
    return False


def is_cond_start(stage_tokens: List[str]) -> bool:
    """Return True if a [[ keyword at this point starts a bash conditional command."""
    trimmed, _, _, _ = strip_shell_leaders(stage_tokens)
    return not trimmed


def inspect_preceding_state(
    segments: List[Tuple[str, List[str]]],
    redirect_stages: Optional[set] = None,
    raw_segments: Optional[List[List[str]]] = None,
) -> Tuple[bool, dict, dict, set]:
    """Inspect preceding ;/&& segments for noexec, unsafe dynamic builtins, and exported runner env vars."""
    force_ambiguous = False
    allexport = False
    saw_compound = False
    value_state = {}  # type: dict
    exported = {}  # type: dict
    exported_nonempty = {}  # type: dict
    readonly_vars = set()  # type: set

    for seg_idx, (sep, segment) in enumerate(segments):
        if not segment:
            continue
        raw_segment = raw_segments[seg_idx] if raw_segments is not None else None
        stages = [[]]  # type: List[List[str]]
        raw_stages = [[]] if raw_segment is not None else None  # type: Optional[List[List[str]]]
        in_cond = False
        for tok_idx, token in enumerate(segment):
            raw_tok = raw_segment[tok_idx] if raw_segment is not None else token
            if in_cond:
                stages[-1].append(token)
                if raw_stages is not None:
                    raw_stages[-1].append(raw_tok)
                if raw_tok == "]]":
                    in_cond = False
            elif token == "|":
                stages.append([])
                if raw_stages is not None:
                    raw_stages.append([])
            else:
                if raw_tok == "[[" and is_cond_start(stages[-1]):
                    in_cond = True
                stages[-1].append(token)
                if raw_stages is not None:
                    raw_stages[-1].append(raw_tok)
        for stage_idx, stage in enumerate(stages):
            if not stage:
                continue
            args, stage_compound, stage_function, loop_vars = strip_shell_leaders(stage)
            raw_stage = raw_stages[stage_idx] if raw_stages is not None else None
            raw_args = raw_stage[len(stage) - len(args):] if raw_stage is not None else None
            if stage_compound:
                saw_compound = True
            if stage_function:
                force_ambiguous = True
            for name in loop_vars:
                if is_tracked_env_var(name):
                    value_state[name] = "nonempty"
                    if allexport or exported.get(name, False):
                        exported[name] = True
                        exported_nonempty[name] = True
            stage_has_redirect = bool(redirect_stages and (seg_idx, stage_idx) in redirect_stages)
            unconditional = sep == ";" and len(stages) == 1 and not saw_compound and not stage_has_redirect
            if not args:
                continue
            assignments = []  # type: List[Tuple[str, str, bool]]
            saw_array_assign = False
            while args:
                if re.match(r"^[A-Za-z_][A-Za-z0-9_]*\[.*\]\+?=", args[0]):
                    saw_array_assign = True
                    break
                if raw_args is not None and not re.match(r"^[A-Za-z_][A-Za-z0-9_]*\+?=", raw_args[0]):
                    break
                parsed_assign = parse_var_spec(args[0])
                if parsed_assign is None or parsed_assign[1] is None:
                    break
                assignments.append((parsed_assign[0], parsed_assign[1], parsed_assign[2]))
                args.pop(0)
                if raw_args is not None:
                    raw_args.pop(0)
            if saw_array_assign:
                force_ambiguous = True
                continue
            if not args:
                for name, value, is_append in assignments:
                    if not is_tracked_env_var(name):
                        continue
                    if value != "":
                        value_state[name] = "nonempty"
                        if allexport:
                            exported[name] = True
                        if exported.get(name, False):
                            exported_nonempty[name] = True
                    elif not is_append and unconditional and name not in readonly_vars:
                        value_state[name] = "empty"
                        if allexport:
                            exported[name] = True
                        exported_nonempty[name] = False
                continue
            if assignments:
                unconditional = False
            unwrapped = strip_builtin_wrappers(args)
            if not unwrapped:
                continue
            cmd = unwrapped[0]
            cmd_args = unwrapped[1:]
            if cmd in SPECIAL_BUILTINS or cmd in ("declare", "typeset"):
                for name, value, _ in assignments:
                    if is_tracked_env_var(name) and value != "":
                        value_state[name] = "nonempty"
                        if allexport or exported.get(name, False):
                            exported[name] = True
                            exported_nonempty[name] = True
            if cmd in ("eval", "enable", "alias", "let", "trap", "exit", "exec", "hash", "return", "logout", "coproc", "source", "."):
                force_ambiguous = True
                continue
            if cmd == "set":
                k = 0
                set_has_invalid_flag = False
                new_allexport = allexport
                saw_enable_allexport = False
                while k < len(cmd_args):
                    arg = cmd_args[k]
                    if arg in ("--", "-"):
                        break
                    if arg == "+":
                        k += 1
                        continue
                    if (arg.startswith("-") or arg.startswith("+")) and len(arg) > 1:
                        enabling = arg.startswith("-")
                        flags = arg[1:]
                        if any(ch not in VALID_SET_FLAGS for ch in flags):
                            set_has_invalid_flag = True
                        next_k = k + 1
                        for ch in flags:
                            if enabling:
                                if ch in ("n", "k", "t"):
                                    force_ambiguous = True
                                elif ch == "a":
                                    new_allexport = True
                                    saw_enable_allexport = True
                                elif ch == "o":
                                    if next_k < len(cmd_args) and not cmd_args[next_k].startswith(("-", "+")):
                                        opt = cmd_args[next_k]
                                        next_k += 1
                                        if opt not in VALID_SET_O_OPTIONS:
                                            set_has_invalid_flag = True
                                        if opt in ("noexec", "posix", "keyword", "onecmd"):
                                            force_ambiguous = True
                                        elif opt == "allexport":
                                            new_allexport = True
                                            saw_enable_allexport = True
                            else:
                                if ch == "a":
                                    new_allexport = False
                                elif ch == "o":
                                    if next_k < len(cmd_args) and not cmd_args[next_k].startswith(("-", "+")):
                                        opt = cmd_args[next_k]
                                        next_k += 1
                                        if opt not in VALID_SET_O_OPTIONS:
                                            set_has_invalid_flag = True
                                        if opt == "allexport":
                                            new_allexport = False
                        k = next_k
                    else:
                        break
                if new_allexport or (saw_enable_allexport and set_has_invalid_flag):
                    allexport = True
                elif not new_allexport and unconditional and not set_has_invalid_flag:
                    allexport = False
            elif cmd == "shopt":
                opt_o = False
                opt_s = False
                opt_u = False
                shopt_has_invalid_flag = False
                k = 0
                while k < len(cmd_args):
                    arg = cmd_args[k]
                    if arg == "--":
                        k += 1
                        break
                    if arg.startswith("-") and len(arg) > 1:
                        for ch in arg[1:]:
                            if ch == "o":
                                opt_o = True
                            elif ch == "s":
                                opt_s = True
                            elif ch == "u":
                                opt_u = True
                            elif ch not in ("p", "q"):
                                shopt_has_invalid_flag = True
                        k += 1
                    else:
                        break
                names = cmd_args[k:]
                if opt_s and not opt_u and not opt_o and any(opt in names for opt in ("expand_aliases", "extdebug")):
                    force_ambiguous = True
                elif opt_o and opt_s and not opt_u:
                    if any(opt in names for opt in ("noexec", "posix", "keyword", "onecmd")):
                        force_ambiguous = True
                    if "allexport" in names:
                        allexport = True
                elif (opt_o and opt_u and not opt_s and unconditional
                      and not shopt_has_invalid_flag and all(n in VALID_SET_O_OPTIONS for n in names)):
                    if "allexport" in names:
                        allexport = False
            elif cmd == "export":
                unexport = False
                ignore_cmd = False
                export_has_invalid_flag = False
                k = 0
                while k < len(cmd_args):
                    arg = cmd_args[k]
                    if arg == "--":
                        k += 1
                        break
                    if arg.startswith("-") and len(arg) > 1:
                        for ch in arg[1:]:
                            if ch == "f":
                                ignore_cmd = True
                            elif ch == "n":
                                unexport = True
                            elif ch != "p":
                                export_has_invalid_flag = True
                        k += 1
                    else:
                        break
                if not ignore_cmd:
                    for spec in cmd_args[k:]:
                        parsed_spec = parse_var_spec(spec)
                        if parsed_spec is None:
                            continue
                        name, value, is_append = parsed_spec
                        if not is_tracked_env_var(name):
                            continue
                        if value is not None:
                            if value != "":
                                value_state[name] = "nonempty"
                            elif not is_append and unconditional and not export_has_invalid_flag and name not in readonly_vars:
                                value_state[name] = "empty"
                        if unexport:
                            if unconditional and not export_has_invalid_flag and name not in readonly_vars:
                                exported[name] = False
                                exported_nonempty[name] = False
                        else:
                            exported[name] = True
                            if value_state.get(name, "unknown") != "empty":
                                exported_nonempty[name] = True
                            elif unconditional and not export_has_invalid_flag and name not in readonly_vars:
                                exported_nonempty[name] = False
            elif cmd in ("declare", "typeset"):
                add_export = False
                remove_export = False
                is_nameref = False
                is_integer = False
                is_readonly = False
                ignore_cmd = False
                declare_has_invalid_flag = False
                k = 0
                while k < len(cmd_args):
                    arg = cmd_args[k]
                    if arg == "--":
                        k += 1
                        break
                    if (arg.startswith("-") or arg.startswith("+")) and len(arg) > 1:
                        enabling = arg.startswith("-")
                        for ch in arg[1:]:
                            if ch not in VALID_DECLARE_FLAGS:
                                declare_has_invalid_flag = True
                            if enabling:
                                if ch in ("f", "F", "p"):
                                    ignore_cmd = True
                                elif ch == "x":
                                    add_export = True
                                elif ch == "n":
                                    is_nameref = True
                                elif ch == "i":
                                    is_integer = True
                                elif ch == "r":
                                    is_readonly = True
                            else:
                                if ch == "p":
                                    ignore_cmd = True
                                elif ch == "x":
                                    remove_export = True
                        k += 1
                    else:
                        break
                if (is_nameref or is_integer) and not ignore_cmd:
                    force_ambiguous = True
                    continue
                if not ignore_cmd:
                    for spec in cmd_args[k:]:
                        if re.match(r"^[A-Za-z_][A-Za-z0-9_]*\[", spec):
                            force_ambiguous = True
                            break
                        parsed_spec = parse_var_spec(spec)
                        if parsed_spec is None:
                            continue
                        name, value, is_append = parsed_spec
                        if not is_tracked_env_var(name):
                            continue
                        if value is not None:
                            if value != "":
                                value_state[name] = "nonempty"
                            elif not is_append and unconditional and not declare_has_invalid_flag and name not in readonly_vars:
                                value_state[name] = "empty"
                        if is_readonly:
                            readonly_vars.add(name)
                        if remove_export and not add_export and not (value is not None and allexport):
                            if unconditional and not declare_has_invalid_flag and name not in readonly_vars:
                                exported[name] = False
                                exported_nonempty[name] = False
                        elif add_export or (allexport and value is not None) or exported.get(name, False):
                            exported[name] = True
                            if value_state.get(name, "unknown") != "empty":
                                exported_nonempty[name] = True
                            elif unconditional and not declare_has_invalid_flag and name not in readonly_vars:
                                exported_nonempty[name] = False
            elif cmd == "readonly":
                ignore_cmd = False
                k = 0
                while k < len(cmd_args):
                    arg = cmd_args[k]
                    if arg == "--":
                        k += 1
                        break
                    if arg.startswith("-") and len(arg) > 1:
                        if "f" in arg[1:]:
                            ignore_cmd = True
                        k += 1
                    else:
                        break
                if not ignore_cmd:
                    for spec in cmd_args[k:]:
                        parsed_spec = parse_var_spec(spec)
                        if parsed_spec is None:
                            continue
                        name, value, _ = parsed_spec
                        if is_tracked_env_var(name):
                            readonly_vars.add(name)
                            if value is not None and value != "":
                                value_state[name] = "nonempty"
                                if allexport or exported.get(name, False):
                                    exported[name] = True
                                    exported_nonempty[name] = True
            elif cmd == "printf":
                k = 0
                target_vars = []  # type: List[str]
                while k < len(cmd_args):
                    arg = cmd_args[k]
                    if arg == "--":
                        break
                    if arg == "-v" and k + 1 < len(cmd_args):
                        target_vars.append(cmd_args[k + 1])
                        k += 2
                    elif arg.startswith("-v") and len(arg) > 2:
                        target_vars.append(arg[2:])
                        k += 1
                    else:
                        break
                for target_var in target_vars:
                    if "[" in target_var:
                        force_ambiguous = True
                    elif is_tracked_env_var(target_var):
                        value_state[target_var] = "nonempty"
                        if allexport or exported.get(target_var, False):
                            exported[target_var] = True
                            exported_nonempty[target_var] = True
            elif cmd == "getopts":
                k = 0
                if cmd_args and cmd_args[0] == "--":
                    k = 1
                if k + 1 < len(cmd_args):
                    raw_name = cmd_args[k + 1]
                    if "[" in raw_name:
                        force_ambiguous = True
                    elif is_tracked_env_var(raw_name):
                        value_state[raw_name] = "nonempty"
                        if allexport or exported.get(raw_name, False):
                            exported[raw_name] = True
                            exported_nonempty[raw_name] = True
            elif cmd in ("read", "mapfile", "readarray"):
                in_opts = True
                for arg in cmd_args:
                    if in_opts:
                        if arg == "--":
                            in_opts = False
                            continue
                        if (cmd in ("mapfile", "readarray") and arg.startswith("-")
                                and not arg.startswith("--") and "C" in arg[1:]):
                            force_ambiguous = True
                            break
                    candidate = arg
                    if cmd == "read" and arg.startswith("-") and not arg.startswith("--") and "a" in arg[1:]:
                        candidate = arg[arg.index("a", 1) + 1:]
                    if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*\[.*\]", candidate):
                        force_ambiguous = True
                        break
                    if is_tracked_env_var(candidate):
                        value_state[candidate] = "nonempty"
                        if allexport or exported.get(candidate, False):
                            exported[candidate] = True
                            exported_nonempty[candidate] = True
            elif cmd in ("test", "[", "[["):
                if cmd == "[[" and any(arg in ("-eq", "-ne", "-lt", "-le", "-gt", "-ge") for arg in cmd_args):
                    force_ambiguous = True
                    continue
                for idx, arg in enumerate(cmd_args):
                    if arg == "-v" and idx + 1 < len(cmd_args) and "[" in cmd_args[idx + 1]:
                        force_ambiguous = True
                        break
            elif cmd == "wait":
                k = 0
                target_vars = []  # type: List[str]
                while k < len(cmd_args):
                    arg = cmd_args[k]
                    if arg == "--":
                        break
                    if arg.startswith("-") and len(arg) > 1:
                        if "p" in arg[1:]:
                            p_idx = arg.index("p", 1)
                            tail = arg[p_idx + 1:]
                            if tail:
                                target_vars.append(tail)
                                k += 1
                            elif k + 1 < len(cmd_args):
                                target_vars.append(cmd_args[k + 1])
                                k += 2
                            else:
                                k += 1
                        else:
                            k += 1
                    else:
                        break
                for target_var in target_vars:
                    if "[" in target_var:
                        force_ambiguous = True
                    elif is_tracked_env_var(target_var):
                        value_state[target_var] = "nonempty"
                        if allexport or exported.get(target_var, False):
                            exported[target_var] = True
                            exported_nonempty[target_var] = True
            elif cmd == "unset":
                unset_only_v = True
                k = 0
                while k < len(cmd_args):
                    arg = cmd_args[k]
                    if arg == "--":
                        k += 1
                        break
                    if arg.startswith("-") and len(arg) > 1:
                        if any(ch != "v" for ch in arg[1:]):
                            unset_only_v = False
                        k += 1
                    else:
                        break
                for name in cmd_args[k:]:
                    if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*\[.*\]", name):
                        force_ambiguous = True
                        break
                if unset_only_v and unconditional:
                    for name in cmd_args[k:]:
                        if is_tracked_env_var(name) and name not in readonly_vars:
                            value_state[name] = "empty"
                            exported[name] = False
                            exported_nonempty[name] = False
    return force_ambiguous, exported_nonempty, value_state, readonly_vars


def effective_env_nonempty(
    assignments: List[str],
    exported_nonempty: dict,
    value_state: dict,
    readonly_vars: set,
    name: str,
) -> bool:
    """Return True if runner env var is non-empty via inline assignment or prior export."""
    env_nonempty = bool(exported_nonempty.get(name, False))
    var_nonempty = bool(env_nonempty or value_state.get(name, "unknown") != "empty")
    for item in assignments:
        parsed_assign = parse_var_spec(item)
        if parsed_assign is None or parsed_assign[1] is None:
            continue
        raw_name, value, is_append = parsed_assign
        if raw_name != name:
            continue
        if name in readonly_vars:
            return True
        if is_append:
            if value != "" or var_nonempty:
                var_nonempty = True
                env_nonempty = True
        else:
            var_nonempty = value != ""
            env_nonempty = value != ""
    return env_nonempty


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
        if "`" in command and has_backtick_runner(command, []):
            return "ambiguous"
        return None
    if any("`" in token or "$(" in token for token in tokens):
        return "ambiguous" if has_backtick_runner(command, tokens) else None
    if has_unquoted_brace_expansion_with_runner(command, tokens):
        return "ambiguous"
    for token in tokens:
        if is_operator_token(token) and token not in OPERATORS:
            return "ambiguous" if has_recognized_runner(tokens) else None
    raw_tokens = split_raw_shell_words(command)
    if len(raw_tokens) != len(tokens):
        return "ambiguous" if has_recognized_runner(tokens) else None
    preceding_segments = []  # type: List[Tuple[str, List[str]]]
    preceding_raw_segments = []  # type: List[List[str]]
    prev_sep = ";"
    current_seg = []  # type: List[str]
    current_raw_seg = []  # type: List[str]
    current_stage = []  # type: List[str]
    redirect_stages = set()  # type: set
    in_cond = False
    seg_idx = 0
    stage_idx = 0
    i = 0
    while i < len(tokens):
        token = tokens[i]
        raw = raw_tokens[i]
        if in_cond:
            current_seg.append(token)
            current_raw_seg.append(raw)
            current_stage.append(token)
            if raw == "]]":
                in_cond = False
            i += 1
            continue
        if token in REDIRECTS:
            if i + 1 == len(tokens) or tokens[i + 1] in OPERATORS:
                return None
            if current_stage and current_stage[-1].isdigit():
                # shlex loses whether the number was adjacent to the redirect.
                # Only accept the common unambiguous stderr duplication form.
                if not (current_stage[-1] == "2" and token == ">&" and
                        command.count(">&") == 1 and re.search(r"(?<!\S)2>&", command)):
                    return "ambiguous"
                current_stage.pop()
                current_seg.pop()
                current_raw_seg.pop()
            redirect_stages.add((seg_idx, stage_idx))
            i += 2
        elif token in (";", "&&"):
            preceding_segments.append((prev_sep, current_seg))
            preceding_raw_segments.append(current_raw_seg)
            prev_sep = token
            current_seg = []
            current_raw_seg = []
            current_stage = []
            seg_idx += 1
            stage_idx = 0
            i += 1
        elif token == "|":
            current_seg.append(token)
            current_raw_seg.append(raw)
            current_stage = []
            stage_idx += 1
            i += 1
        else:
            if raw == "[[" and is_cond_start(current_stage):
                in_cond = True
            current_seg.append(token)
            current_raw_seg.append(raw)
            current_stage.append(token)
            i += 1
    last = current_seg
    last_raw = current_raw_seg
    if not last:
        return None
    stages = [[]]  # type: List[List[str]]
    raw_stages = [[]]  # type: List[List[str]]
    for token, raw in zip(last, last_raw):
        if token == "|":
            stages.append([])
            raw_stages.append([])
        else:
            stages[-1].append(token)
            raw_stages[-1].append(raw)
    if any(not stage for stage in stages):
        return None
    parsed = parse_runner(stages[0], raw_stages[0])
    if parsed is None:
        return None
    force_ambiguous, exported_nonempty, value_state, readonly_vars = inspect_preceding_state(
        preceding_segments, redirect_stages, preceding_raw_segments,
    )
    if force_ambiguous:
        return "ambiguous"
    runner, args, assignments, package_script, pm_status = parsed
    if package_script:
        pm_env_names = set(exported_nonempty) | set(value_state) | set(readonly_vars)
        for item in assignments:
            parsed_assign = parse_var_spec(item)
            if parsed_assign is not None and parsed_assign[1] is not None:
                pm_env_names.add(parsed_assign[0])
        if any(
            name.lower() in PACKAGE_MANAGER_AMBIGUOUS_ENV_VARS
            and effective_env_nonempty(assignments, exported_nonempty, value_state, readonly_vars, name)
            for name in pm_env_names
        ):
            return "ambiguous"
        if pm_status is None and any(
            name.lower() in PACKAGE_MANAGER_NARROWING_ENV_VARS
            and effective_env_nonempty(assignments, exported_nonempty, value_state, readonly_vars, name)
            for name in pm_env_names
        ):
            pm_status = "narrowed"
    if pm_status == "ambiguous":
        return "ambiguous"
    if runner == "go" and effective_env_nonempty(assignments, exported_nonempty, value_state, readonly_vars, "GOFLAGS"):
        return "narrowed"
    if runner == "pytest" and effective_env_nonempty(assignments, exported_nonempty, value_state, readonly_vars, "PYTEST_ADDOPTS"):
        return "ambiguous"
    if is_informational(runner, args):
        return "ambiguous" if package_script or len(stages) > 1 else "informational"
    if pm_status == "narrowed" or is_narrowed(runner, args):
        return "narrowed"
    if len(stages) > 1 and not effective_pipefail(preceding_segments, redirect_stages):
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
            if flag in ("--watch", "--watchAll", "--watch-all", "--passWithNoTests", "--pass-with-no-tests"):
                if "=" not in arg or arg.split("=", 1)[1].lower() != "false":
                    return True
                continue
            if flag in JEST_NARROWING_FLAGS or jest_short_filter(flag) or positional:
                return True
    return bool((runner == "pytest" and skip_pytest_value) or (runner == "jest" and skip_jest_value)
                or (runner == "go" and (skip_go_value or not go_recursive)))
