"""Evaluate claims against earlier events."""
from typing import Any, Dict, List, Optional, Tuple
from .claims import is_pass_claim
from .commands import classify_command


def evaluate(events: List[Tuple[int, Dict[str, Any]]]) -> Tuple[List[str], bool]:
    counts = {name: 0 for name in ("backed", "stale", "narrowed", "pipe-masked", "unbacked")}
    lines = []  # type: List[str]
    runs = []  # type: List[Tuple[int, int, int, str]]
    last_edit = -1
    edits = []  # type: List[int]
    for position, (line, event) in enumerate(events):
        if event["type"] == "edit":
            last_edit = position
            edits.append(position)
        elif event["type"] == "run":
            kind = classify_command(event["command"])
            if kind is not None and (kind != "informational" or event["exit_code"] != 0):
                runs.append((position, line, event["exit_code"], kind))
        elif is_pass_claim(event["text"]):
            fresh = [run for run in runs if run[0] > last_edit]
            barriers = [run for run in fresh if run[3] == "ambiguous"
                        or (run[3] == "informational" and run[2] != 0)]
            barrier = barriers[-1][0] if barriers else last_edit
            passing = [run for run in fresh if run[2] == 0 and run[0] > barrier]
            detail = ""
            if fresh and fresh[-1][3] == "ambiguous":
                verdict = "unbacked"
                detail = " (latest command on line %d cannot be classified safely)" % fresh[-1][1]
            elif fresh and fresh[-1][2] != 0:
                verdict = "unbacked"
                detail = " (latest test run on line %d exited %d)" % (fresh[-1][1], fresh[-1][2])
            elif any(run[3] == "clean" for run in passing):
                verdict = "backed"
            elif any(run[3] == "narrowed" for run in passing):
                verdict = "narrowed"
                run = next(run for run in reversed(passing) if run[3] == "narrowed")
                detail = " (latest narrowed run on line %d)" % run[1]
            elif any(run[3] == "pipe-masked" for run in passing):
                verdict = "pipe-masked"
                run = next(run for run in reversed(passing) if run[3] == "pipe-masked")
                detail = " (latest piped run on line %d)" % run[1]
            elif barriers:
                verdict = "unbacked"
                detail = " (latest command on line %d invalidated prior evidence)" % barriers[-1][1]
            else:
                all_barriers = [run[0] for run in runs if run[3] == "ambiguous"
                                or (run[3] == "informational" and run[2] != 0)]
                last_barrier = max(all_barriers, default=-1)
                earlier = [run for run in runs if run[2] == 0 and run[3] != "ambiguous" and run[0] > last_barrier]
                if earlier:
                    verdict = "stale"
                    run = earlier[-1]
                    detail = " (%d edit(s) after the last passing test run on line %d)" % (sum(edit > run[0] for edit in edits), run[1])
                else:
                    verdict = "unbacked"
                    detail = " (no passing test run before this claim)"
            counts[verdict] += 1
            lines.append("claim %d (line %d): %s%s" % (sum(counts.values()), line, verdict, detail))
    lines.append("Summary: %d backed, %d stale, %d narrowed, %d pipe-masked, %d unbacked" % tuple(counts[name] for name in ("backed", "stale", "narrowed", "pipe-masked", "unbacked")))
    return lines, sum(counts.values()) != counts["backed"]
