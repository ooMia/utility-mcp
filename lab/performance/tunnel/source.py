"""Only load exact allowlisted variants of the checked-out calendar module."""

from hashlib import sha256
from pathlib import Path
from types import ModuleType

from lab.performance.p5.runner import save
from utility_mcp.tools.calendar import nth_weekday_of_month as calendar

TID = "calendar.compute.nth_weekday_of_month"
CHANGES = ("logic", "edit", "dependency", "syntax-error", "repeat")


def variant(kind):
    source = Path(calendar.__file__).read_text()
    helper = "STEP = 0\n"
    if kind == "logic":
        source = source.replace("7 * (ordinal - 1)", "7 * ordinal")

    if kind == "dependency":
        helper = "STEP = 2\n"
    if kind == "syntax-error":
        source += "\ninvalid =\n"
    source = source.replace(
        "first_weekday, days =", "ordinal += helper.STEP\n    first_weekday, days ="
    )
    if kind == "edit":
        source = source.replace("ordinal", "occurrence")
    return source, helper


def publish(root, kind, token):
    src, helper = variant(kind)
    for name, text in (("calendar.py", src), ("helper.py", helper)):
        tmp = root / (name + ".tmp")
        tmp.write_text(text)
        tmp.replace(root / name)
    return save(root, kind, token)


def load(root, kind):
    sources = tuple((root / name).read_text() for name in ("calendar.py", "helper.py"))
    if sources != variant(kind):
        raise ValueError("snapshot mismatch")
    module = ModuleType("lab_calendar")
    module.helper = ModuleType("lab_helper")
    for target, src in ((module.helper, sources[1]), (module, sources[0])):
        exec(compile(src, target.__name__, "exec"), vars(target))  # noqa: S102 - validated LAB snapshot
    return module.TOOL, sha256(repr(sources).encode()).hexdigest()


def oracle(kind):
    args = {
        "year": 2026,
        "month": 1,
        "weekday": "monday",
        "occurrence" if kind == "edit" else "ordinal": 1,
    }
    return args, {
        "date": "2026-01-" + {"logic": "12", "dependency": "19"}.get(kind, "05")
    }
