"""The file itself: type, integrity, protection, limits."""

from __future__ import annotations

from typing import Final

from ats_engine.compatibility.context import Context, Finding, fail, note, ok, unknown, warn
from ats_engine.compatibility.registry import rule
from ats_engine.core.errors import ErrorCode
from ats_engine.domain.compatibility import CompatibilityCategory, RuleOutcome

FILE: Final = CompatibilityCategory.FILE
TYPE_ERRORS: Final = {ErrorCode.UNSUPPORTED_FILE_TYPE, ErrorCode.FILE_CONTENT_MISMATCH}
DAMAGE_ERRORS: Final = {
    ErrorCode.EMPTY_DOCUMENT,
    ErrorCode.MALFORMED_DOCUMENT,
    ErrorCode.PARSING_FAILED,
}
LIMIT_ERRORS: Final = {ErrorCode.RESOURCE_LIMIT_EXCEEDED, ErrorCode.PAGE_LIMIT_EXCEEDED}


def _opened(ctx: Context, errors: set[ErrorCode], problem: str, good: str) -> Finding:
    if ctx.error is None:
        return ok(good)
    if ctx.error.code in errors:
        evidence = note(f"The document reader stopped with `{ctx.error.code.value}`.", "parser")
        return fail(f"{problem} {ctx.error.message}", [evidence])
    return Finding(RuleOutcome.NOT_EVALUATED, "The file was rejected for another reason.")


@rule(
    "FILE-001",
    FILE,
    "File type is supported and matches the content",
    can="f",
    cause="file_type",
    limits="Only PDF and DOCX are read. Other types may be fine for other systems.",
)
def file_type(ctx: Context) -> Finding:
    """Extension, file signature and, for DOCX, the main parts of the package."""
    good = "The extension, the signature and the structure of the file agree."
    # Validation passed, even if the file could not be read later.
    if ctx.source is not None and (ctx.error is None or ctx.error.code not in TYPE_ERRORS):
        return ok(good)
    return _opened(ctx, TYPE_ERRORS, "The file type cannot be processed.", good)


@rule("FILE-002", FILE, "File is intact", can="f", cause="file_damaged")
def integrity(ctx: Context) -> Finding:
    """The file has content and can be opened by the document reader."""
    return _opened(ctx, DAMAGE_ERRORS, "The file cannot be read.", "The file was opened.")


@rule("FILE-003", FILE, "File opens without a password", can="f", cause="password_protected")
def password(ctx: Context) -> Finding:
    """PDF passwords and encrypted Word packages."""
    return _opened(
        ctx, {ErrorCode.PASSWORD_PROTECTED}, "The file is protected.", "No password is needed."
    )


@rule(
    "FILE-004",
    FILE,
    "File is within the processing limits",
    can="f",
    cause="engine_limit",
    limits="These are limits of this engine. They say nothing about other systems.",
)
def limits(ctx: Context) -> Finding:
    """Pages, package size, nesting and processing time."""
    if ctx.error is not None and ctx.error.code is ErrorCode.PARSING_TIMEOUT:
        return unknown("Reading took longer than the time limit. The cause was not determined.")
    return _opened(ctx, LIMIT_ERRORS, "A limit was exceeded.", "No limit was exceeded.")


@rule(
    "FILE-005",
    FILE,
    "Text may be copied",
    can="w",
    cause="copy_restricted",
    limits="Whether other software respects the restriction is not known.",
)
def copy_permission(ctx: Context) -> Finding:
    """The permission flags of an encrypted PDF that opens without a password."""
    if ctx.probe.copy_allowed:
        return ok("The file does not restrict copying its text.")
    return warn(
        "The PDF is encrypted and forbids copying its text.",
        [note("The copy permission is not set.", "probe:permissions")],
    )


@rule(
    "FILE-006",
    FILE,
    "No active or linked content",
    can="w",
    cause="active_content",
    limits="Nothing is run or loaded, so its effect is not known.",
)
def active_content(ctx: Context) -> Finding:
    """Macros, ActiveX controls and links to external files."""
    found = [
        e
        for e in ctx.document.completeness.unsupported_elements
        if e.startswith(("macros", "ActiveX", "external", "linked external"))
    ]
    if not found:
        return ok("No macros, controls or external files.")
    return warn(
        "The document contains active or linked content. It was ignored.",
        [note(f"Found: {e}.", "parser:LAY-099") for e in found],
    )


@rule("FILE-007", FILE, "Every page was processed", can="f", cause="page_failed")
def pages_processed(ctx: Context) -> Finding:
    """Pages on which the document reader failed."""
    pages = [n for f in ctx.layout("LAY-090") for n in f.page_numbers]
    if not pages:
        return ok("The document reader processed every page.")
    return fail(
        f"{len(pages)} page(s) could not be processed.",
        [note("The page could not be parsed.", "parser:LAY-090", page_number=n) for n in pages],
    )
