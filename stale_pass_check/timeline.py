"""Read and validate JSON Lines events."""
import json
from typing import Any, Dict, List, Tuple


class TimelineError(ValueError):
    pass


def reject_constant(value: str) -> None:
    raise ValueError("invalid constant")


def object_pairs(pairs: List[Tuple[str, Any]]) -> Dict[str, Any]:
    result = {}  # type: Dict[str, Any]
    for key, value in pairs:
        if key in result:
            raise TimelineError("duplicate key")
        result[key] = value
    return result


def parse(data: bytes) -> List[Tuple[int, Dict[str, Any]]]:
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise TimelineError("input is not valid UTF-8")
    if text.startswith("\ufeff"):
        raise TimelineError("input is not valid UTF-8")
    events = []  # type: List[Tuple[int, Dict[str, Any]]]
    for line_number, line in enumerate(text.split("\n"), 1):
        if line.endswith("\r"):
            line = line[:-1]
        if not line.strip(" \t"):
            continue
        try:
            event = json.loads(line, parse_constant=reject_constant, object_pairs_hook=object_pairs)
        except TimelineError:
            raise TimelineError("line %d: duplicate key" % line_number)
        except (ValueError, RecursionError):
            raise TimelineError("line %d: invalid JSON" % line_number)
        reason = None  # type: Any
        if not isinstance(event, dict):
            reason = "not an object"
        elif event.get("type") not in ("edit", "run", "claim"):
            reason = "unknown or missing type"
        else:
            fields = {"edit": ("path",), "run": ("command", "exit_code"), "claim": ("text",)}[event["type"]]
            for field in fields:
                value = event.get(field)
                if field == "exit_code":
                    valid = type(value) is int
                else:
                    valid = isinstance(value, str) and (field == "text" or bool(value))
                if not valid:
                    reason = "missing or invalid field " + field
                    break
        if reason:
            raise TimelineError("line %d: %s" % (line_number, reason))
        events.append((line_number, event))
    return events
