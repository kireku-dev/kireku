"""Where a local file and its Secret Manager version differ, as git prints a merge conflict."""

import difflib

# Unchanged lines kept around each conflict.
CONTEXT = 2


def render_conflict(local: bytes, remote: bytes, label: str) -> str:
    """Only for a person at a terminal: the result shows secret values."""
    local_lines = local.decode(errors="replace").splitlines()
    remote_lines = remote.decode(errors="replace").splitlines()
    matcher = difflib.SequenceMatcher(None, local_lines, remote_lines, autojunk=False)
    opcodes = matcher.get_opcodes()
    output: list[str] = []
    for index, (tag, local_start, local_end, remote_start, remote_end) in enumerate(opcodes):
        if tag == "equal":
            same = local_lines[local_start:local_end]
            head = same[:CONTEXT] if index > 0 else []
            tail = same[-CONTEXT:] if index < len(opcodes) - 1 else []
            hidden = len(same) - len(head) - len(tail)
            middle = (
                [f"  ... {hidden} unchanged lines"]
                if hidden > 0
                else same[len(head) : len(same) - len(tail)]
            )
            output.extend(head + middle + tail)
            continue
        output.append(f"<<<<<<< local {label}")
        output.extend(local_lines[local_start:local_end])
        output.append("=======")
        output.extend(remote_lines[remote_start:remote_end])
        output.append(">>>>>>> Secret Manager")
    return "".join(f"{line}\n" for line in output)
