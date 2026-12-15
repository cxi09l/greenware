"""The owner's examples command. Only the read-only discover route is offered to MCP."""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from greenware.errors import GreenwareError
from greenware.examples import copy as copy_workshop, search


class ExampleResult(BaseModel):
    entries: list[dict[str, Any]] = Field(default_factory=list)
    program: str | None = None
    filtered: bool = Field(default=False, exclude=True)

    def text(self) -> str:
        if self.program is not None:
            return f'Copied {self.program}\nReview the sources, then build with greenware build --program "{self.program}"'
        if not self.entries:
            return "No matching examples. Run greenware examples to list the library."
        lines = []
        full = {row["purpose"] for row in self.entries} == {"showcase", "technique", "component"}
        omitted = 0
        for row in self.entries:
            if full and row["purpose"] == "component" and not self.filtered:
                omitted += 1
                continue
            needs = f" (needs {', '.join(row['requires'])})" if row["requires"] else ""
            title = row["purpose"].capitalize()
            lines.append(f"{title:<10} {row['id']:<32} {row['title']}{needs}")
            lines.append(f"  {row['description']}")
        if omitted:
            lines.append(f"Find {omitted} reusable parts with greenware examples --tag component")
        lines.append(f"Copy a workshop with greenware examples --copy {self.entries[0]['id']} --out programs")
        return "\n".join(lines)


def examples(*, query: str | None = None, tag: str | None = None,
             copy: str | None = None, out: str | None = None) -> ExampleResult:
    """List editable examples or copy a workshop with its local Python helpers.

    Try greenware examples --query lion or greenware examples --copy example:gallery/lion --out programs.

    Args:
        query: words to match in titles, paths, tags, descriptions and edits.
        tag: an exact classification such as showcase, technique, component, animation or starter.
        copy: the exact example ID to copy. This requires --out.
        out: parent for the new workshop. Existing workshops are left untouched.
    """
    if copy is not None:
        if not out or query is not None or tag is not None:
            raise GreenwareError("BAD_ARGUMENT", "Copying needs --copy and --out together, without search filters.",
                                  "Try greenware examples --copy example:trailstop/bench --out programs.")
        return ExampleResult(program=copy_workshop(copy, out=out).as_posix())
    if out is not None:
        raise GreenwareError("BAD_ARGUMENT", "--out needs --copy.",
                              "Use greenware examples to find an example ID.")
    return ExampleResult(entries=search(query or "", tag=tag), filtered=bool(query or tag))
