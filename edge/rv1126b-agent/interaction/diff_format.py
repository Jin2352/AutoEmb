from __future__ import annotations

import difflib
from pathlib import Path

from interaction.events import DiffPayload


def unified_diff_for_file(path: Path, old_content: str, new_content: str, summary: str) -> DiffPayload:
    diff = "".join(
        difflib.unified_diff(
            old_content.splitlines(keepends=True),
            new_content.splitlines(keepends=True),
            fromfile=f"a/{path.as_posix()}",
            tofile=f"b/{path.as_posix()}",
        )
    )
    return DiffPayload(
        file=path.as_posix(),
        diff=diff,
        summary=summary,
        old_content=old_content,
        new_content=new_content,
    )


