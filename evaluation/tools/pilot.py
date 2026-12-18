"""Step 8.2A: a 30-case matching pilot to test whether reviewers can apply the rubric.

    .\\.venv\\Scripts\\python.exe -m evaluation.tools.pilot prepare
    .\\.venv\\Scripts\\python.exe -m evaluation.tools.pilot import A C:\\returned\\ATS_Matching_Pilot_Reviewer_A.xlsx
    .\\.venv\\Scripts\\python.exe -m evaluation.tools.pilot import B C:\\returned\\ATS_Matching_Pilot_Reviewer_B.xlsx

``prepare`` selects the cases (method: docs/PILOT_PROTOCOL.md), writes one blank Excel workbook
and one ZIP package per reviewer, and checks the packages for anything that gives an answer away.
``import`` turns a returned workbook into the CSV form of ``review_kit``; checks, agreement,
adjudication and the engine comparison are then ``review_kit`` with ``--kit`` set to the pilot.
Nothing is ever filled in, and nothing is overwritten. The workbooks are written and read with
the standard library (openpyxl is not installed).
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
import sys
import zipfile
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape

import yaml
from evaluation.tools import human_review as hr
from evaluation.tools import review_kit as kit

ROOT = hr.ROOT
PILOT = ROOT / "evaluation" / "review_kits" / "pilot_8_2a"
SUBMISSIONS = kit.RESULTS / "pilot_8_2a" / "submissions"
DATASET = ROOT / "evaluation" / "datasets" / "confirmation_challenge_v1"
SEED = "phase8.2a"
CONTEXT = "more_context_needed"
COLUMNS = ["pilot_id", "requirement", "cv_evidence", kit.ID, "reviewer_status", kit.CONF, kit.WHY, CONTEXT]  # fmt: skip
PACKAGE_DOCS = ("docs/PILOT_REVIEWER_GUIDE.md", "docs/HUMAN_ANNOTATION_RUBRIC.md")

# Cases per category of the dataset. The categories are the author's; they are used to spread
# the selection and are never shown to a reviewer.
QUOTA = {
    "clear_positive": 4, "skills_list": 3, "explicit_denial": 4, "indirect_denial": 3,
    "third_party": 3, "learning": 3, "historical": 1, "mixed": 1, "ambiguous": 2,
    "numeric": 3, "optional": 2, "qualification": 1,
}  # fmt: skip
# Taken first, because only a few cases show this.
FORCED = {
    "C017": "a skills-list mention against 'commercial experience'",
    "C020": "proficiency: beginner against advanced",
    "C051": "passive exposure: shared an office with the team",
    "C067": "passive software exposure: tickets arrived through a tool",
    "C070": "experience duration: years asked, no dates given",
    "C078": "a requirement the job says is not needed",
    "C081": "a credential not yet obtained",
}
# Left out: the evidence is worded almost like an example in the rubric that reviewers read.
EXCLUDED = {
    "C023": "'Terraform: never used' is the rubric's 'I have never used Terraform.'",
    "C028": "skills entry plus 'I have never used Docker' is the rubric's contradiction example",
    "C050": "'Received weekly Tableau reports from head office' is a rubric example",
}
STRAIGHTFORWARD = {"clear_positive", "skills_list", "explicit_denial"}
LEAK_WORDS = ("author_label", "accepted:", "clear_positive", "skills_list", "explicit_denial",
              "indirect_denial", "third_party", "cases.yaml", "step42", "predicted", "engine said")  # fmt: skip


def rank(case_id: str, salt: str = "") -> str:
    return hashlib.sha256(f"{SEED}{salt}:{case_id}".encode()).hexdigest()


def select() -> list[dict[str, str]]:
    labels = yaml.safe_load((DATASET / "author_labels.yaml").read_text(encoding="utf-8"))
    chosen: list[dict[str, str]] = []
    for kind, n in QUOTA.items():
        pool = sorted((k for k, v in labels.items() if v["kind"] == kind and k not in EXCLUDED), key=rank)  # fmt: skip
        picks = [k for k in pool if k in FORCED] + [k for k in pool if k not in FORCED]
        chosen += [{"case_id": k, "category": kind, "why": FORCED.get(k, "sha256 order")} for k in picks[:n]]  # fmt: skip
    chosen.sort(key=lambda c: rank(c["case_id"], "-order"))  # mixed order, no grouping by category
    for i, c in enumerate(chosen, 1):
        c["pilot_id"] = f"P{i:02d}"
        c["difficulty"] = "straightforward" if c["category"] in STRAIGHTFORWARD and c["case_id"] not in {"C017", "C020"} else "challenging"  # fmt: skip
    return chosen


# ---------------------------------------------------------------------- xlsx, standard library only
def col(i: int) -> str:
    return chr(65 + i)  # at most 26 columns here


def cell(ref: str, value: str, style: int) -> str:
    return (f'<c r="{ref}" t="inlineStr" s="{style}"><is><t xml:space="preserve">'
            f"{escape(value)}</t></is></c>")  # fmt: skip


def sheet_xml(rows: list[list[str]], widths: list[int], styles: list[int],
              lists: dict[int, tuple[str, ...]] | None = None) -> str:  # fmt: skip
    """Row 1 is a bold header; ``styles`` per column for the other rows (2 = editable)."""
    body = "".join(
        f'<row r="{r}">'
        + "".join(cell(f"{col(c)}{r}", v, 1 if r == 1 else styles[c]) for c, v in enumerate(row))
        + "</row>"
        for r, row in enumerate(rows, 1)
    )
    cols = "".join(f'<col min="{i}" max="{i}" width="{w}" customWidth="1"/>' for i, w in enumerate(widths, 1))  # fmt: skip
    checks = "".join(
        f'<dataValidation type="list" allowBlank="1" showErrorMessage="1" sqref="{col(c)}2:{col(c)}{len(rows)}">'
        f'<formula1>"{",".join(v)}"</formula1></dataValidation>'
        for c, v in (lists or {}).items()
    )  # fmt: skip
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" '
        'activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>'
        f"<cols>{cols}</cols><sheetData>{body}</sheetData>"
        '<sheetProtection sheet="1" formatColumns="0" formatRows="0"/>'
        + (
            f'<dataValidations count="{len(lists or {})}">{checks}</dataValidations>'
            if lists
            else ""
        )
        + "</worksheet>"
    )


STYLES = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
    '<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font>'
    '<font><b/><sz val="11"/><name val="Calibri"/></font></fonts>'
    '<fills count="3"><fill><patternFill patternType="none"/></fill>'
    '<fill><patternFill patternType="gray125"/></fill>'
    '<fill><patternFill patternType="solid"><fgColor rgb="FFFFF2CC"/></patternFill></fill></fills>'
    '<borders count="1"><border/></borders>'
    '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
    '<cellXfs count="3">'
    '<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0" applyAlignment="1">'
    '<alignment vertical="top" wrapText="1"/></xf>'
    '<xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1" applyAlignment="1">'
    '<alignment vertical="top" wrapText="1"/></xf>'
    '<xf numFmtId="0" fontId="0" fillId="2" borderId="0" xfId="0" applyFill="1" '
    'applyAlignment="1" applyProtection="1"><alignment vertical="top" wrapText="1"/>'
    '<protection locked="0"/></xf></cellXfs>'
    '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>'
    "</styleSheet>"
)


def write_xlsx(path: Path, sheets: dict[str, str]) -> None:
    names = list(sheets)
    with zipfile.ZipFile(path, "x", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
            + "".join(f'<Override PartName="/xl/worksheets/sheet{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>' for i in range(1, len(names) + 1))
            + "</Types>")  # fmt: skip
        z.writestr("_rels/.rels",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
            "</Relationships>")  # fmt: skip
        z.writestr("xl/workbook.xml",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>'
            + "".join(f'<sheet name="{n}" sheetId="{i}" r:id="rId{i}"/>' for i, n in enumerate(names, 1))
            + "</sheets></workbook>")  # fmt: skip
        z.writestr("xl/_rels/workbook.xml.rels",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            + "".join(f'<Relationship Id="rId{i}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet{i}.xml"/>' for i in range(1, len(names) + 1))
            + f'<Relationship Id="rId{len(names) + 1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
            "</Relationships>")  # fmt: skip
        z.writestr("xl/styles.xml", STYLES)
        for i, n in enumerate(names, 1):
            z.writestr(f"xl/worksheets/sheet{i}.xml", sheets[n])


NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
      "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships"}  # fmt: skip


def parse(data: bytes) -> ET.Element:
    # A returned workbook is not fully trusted: expat >= 2.6 limits entity expansion, and
    # ElementTree never loads external entities, so the stdlib parser is safe enough here.
    return ET.fromstring(data)  # noqa: S314


def read_xlsx(path: Path, name: str) -> list[list[str]]:
    """The cell text of one sheet, as Excel or LibreOffice saves it (shared or inline strings)."""
    with zipfile.ZipFile(path) as z:
        files = set(z.namelist())
        shared = []
        if "xl/sharedStrings.xml" in files:
            for si in parse(z.read("xl/sharedStrings.xml")).findall("m:si", NS):
                shared.append("".join(t.text or "" for t in si.iter(f"{{{NS['m']}}}t")))
        book = parse(z.read("xl/workbook.xml"))
        rid = next((s.get(f"{{{NS['r']}}}id") for s in book.iter(f"{{{NS['m']}}}sheet") if s.get("name") == name), None)  # fmt: skip
        if rid is None:
            sys.exit(f"{path.name}: no sheet called {name!r}")
        rels = parse(z.read("xl/_rels/workbook.xml.rels"))
        target = next(r.get("Target") for r in rels if r.get("Id") == rid) or ""
        sheet = parse(z.read("xl/" + target.removeprefix("/xl/")))
    rows = []
    for row in sheet.iter(f"{{{NS['m']}}}row"):
        values: dict[int, str] = {}
        for c in row.findall("m:c", NS):
            letters = re.match(r"[A-Z]+", c.get("r", "")).group()  # type: ignore[union-attr]
            index = sum((ord(ch) - 64) * 26**p for p, ch in enumerate(reversed(letters))) - 1
            kind, v = c.get("t"), c.find("m:v", NS)
            if kind == "inlineStr":
                text = "".join(t.text or "" for t in c.iter(f"{{{NS['m']}}}t"))
            elif kind == "s" and v is not None:
                text = shared[int(v.text or 0)]
            else:
                text = v.text or "" if v is not None else ""
            values[index] = text.replace("\r\n", "\n").strip()
        rows.append([values.get(i, "") for i in range(max(values, default=-1) + 1)])
    return rows


# ---------------------------------------------------------------------- prepare
INSTRUCTIONS = [
    ["Step", "What to do"],
    ["1", "Read PILOT_REVIEWER_GUIDE.md first (about 15 minutes). HUMAN_ANNOTATION_RUBRIC.md has the full rules."],
    ["2", "Work alone. Do not discuss cases with anyone until you have handed in. Do not use AI tools."],
    ["3", "On the sheet 'Review', judge each requirement only from the CV evidence in the same row. That text is all the CV says for this case."],
    ["4", "Fill in the yellow cells: reviewer_id (your alias, the same in every row), reviewer_status and reviewer_confidence from the drop-down lists; reviewer_explanation is optional but please write one when unsure; more_context_needed = yes if the shown text was too short to decide."],
    ["5", "Never leave a status empty to mean 'unsure': choose insufficient_information or ambiguous, set confidence to low and explain."],
    ["6", "Optional: write anything unclear in the rubric on the sheet 'Feedback'."],
    ["7", "Save as .xlsx (do not rename the sheets) and send the file back to the coordinator."],
    ["", ""],
    ["Status", "Use it when (from the rubric)"],
    ["confirmed", "The CV shows the candidate meets the requirement as written, including any years or level. A skills-list entry is enough only when just the skill is asked."],
    ["partial", "Part or a weaker form: fewer years, lower level, learning or a course where work experience is asked, a bare listing where experience is asked."],
    ["related", "The candidate's own experience with something similar, not the thing itself."],
    ["contradiction", "The CV both states and denies the same thing."],
    ["not_evidenced", "Not in the CV, or denied (directly or indirectly). It means 'not shown', never 'cannot do it'."],
    ["insufficient_information", "Mentioned, but not as the candidate's own use: the team's, a client's, a colleague's work, or passive contact (meetings, reports received, sitting nearby)."],
    ["ambiguous", "Two readings are about equally likely and lead to different statuses. Name both."],
    ["not_applicable", "The job text says the thing is not needed."],
    ["", ""],
    ["Confidence", "high: another careful reviewer would very likely choose the same; medium: probably; low: could well differ."],
    ["Examples", "See the practice examples in PILOT_REVIEWER_GUIDE.md. They are not among the cases you review."],
]  # fmt: skip


FEEDBACK = [["topic", "what was unclear, or what would help"]] + [["", ""]] * 20


def workbook_rows(chosen: list[dict[str, str]]) -> list[list[str]]:
    source = {r["case_id"]: r for r in hr.read_csv(ROOT / kit.SHEETS["matching"].source)}
    rows = [COLUMNS]
    for c in chosen:
        s = source[c["case_id"]]
        rows.append([c["pilot_id"], s["requirement"], s["cv_evidence"], "", "", "", "", ""])
    return rows


def leaks(package: Path, chosen: list[dict[str, str]]) -> list[str]:
    """Anything in a reviewer package that could give an answer away."""
    allowed = {"ATS_Matching_Pilot_Reviewer_A.xlsx", "ATS_Matching_Pilot_Reviewer_B.xlsx",
               "PILOT_REVIEWER_GUIDE.md", "HUMAN_ANNOTATION_RUBRIC.md", "README.txt"}  # fmt: skip
    problems = []
    with zipfile.ZipFile(package) as z:
        for name in z.namelist():
            if name not in allowed:
                problems.append(f"unexpected file {name}")
            data = z.read(name)
            texts = [data.decode("utf-8", "replace")]
            if name.endswith(".xlsx"):
                with zipfile.ZipFile(io.BytesIO(data)) as inner:
                    texts = [inner.read(n).decode("utf-8", "replace") for n in inner.namelist()]
                    problems += [f"{name}: {n}" for n in inner.namelist() if n.startswith("docProps")]  # fmt: skip
            text = "\n".join(texts).lower()
            problems += [f"{name}: mentions {w!r}" for w in LEAK_WORDS if w in text]
            problems += [f"{name}: names {c['case_id']}" for c in chosen if c["case_id"].lower() in text]  # fmt: skip
            if not name.endswith(".xlsx"):  # a case's evidence quoted in a document
                source = {r["case_id"]: r for r in hr.read_csv(ROOT / kit.SHEETS["matching"].source)}  # fmt: skip
                for c in chosen:
                    for raw in source[c["case_id"]]["cv_evidence"].splitlines():
                        line = raw.strip("• ").strip().lower()
                        if len(line) > 12 and "example ltd" not in line and line in text:
                            problems.append(f"{name}: quotes the evidence of {c['pilot_id']}")
    return problems


def prepare(folder: Path = PILOT) -> dict[str, Any]:
    if folder.exists():
        sys.exit(f"{folder} exists. A review kit is never replaced.")
    kit.originals_blank()
    chosen = select()
    rows = workbook_rows(chosen)
    lists = {4: hr.STATUSES, 5: kit.CONFIDENCE, 7: ("yes", "no")}
    sheets = {
        "Instructions": sheet_xml(INSTRUCTIONS, [24, 120], [0, 0]),
        "Review": sheet_xml(rows, [9, 34, 60, 14, 24, 18, 45, 16], [0, 0, 0, 2, 2, 2, 2, 2], lists),
        "Feedback": sheet_xml(FEEDBACK, [30, 100], [2, 2]),
    }
    (folder / "packages").mkdir(parents=True)
    matching = kit.SHEETS["matching"]
    source = {r["case_id"]: r for r in hr.read_csv(ROOT / matching.source)}
    manifest: dict[str, Any] = {
        "note": "Pilot of the rubric on exposed, synthetic, author-written cases. Not held-out data. "
        "Keep this file away from reviewers: it maps pilot ids to case ids.",
        "seed": SEED, "quota": QUOTA, "forced": FORCED, "excluded": EXCLUDED,
        "selection": chosen,
        "sheets": {"matching": {"source": matching.source,
                                "source_sha256": kit.sha((ROOT / matching.source).read_bytes()),
                                "cases": {c["case_id"]: kit.shown_hash(matching, source[c["case_id"]]) for c in chosen}}},
        "files": {},
    }  # fmt: skip
    readme = ("ATS matching pilot\n\nOpen PILOT_REVIEWER_GUIDE.md first, then the workbook.\n"
              "HUMAN_ANNOTATION_RUBRIC.md has the full rules (its links to other files are not needed).\n"
              "Return only the completed workbook to the coordinator.\n")  # fmt: skip
    for reviewer in kit.REVIEWERS:
        book = folder / f"ATS_Matching_Pilot_Reviewer_{reviewer}.xlsx"
        write_xlsx(book, sheets)
        package = folder / "packages" / f"ATS_Matching_Pilot_Reviewer_{reviewer}.zip"
        with zipfile.ZipFile(package, "x", zipfile.ZIP_DEFLATED) as z:
            z.write(book, book.name)
            for doc in PACKAGE_DOCS:
                z.write(ROOT / doc, Path(doc).name)
            z.writestr("README.txt", readme)
        found = leaks(package, chosen)
        if found:
            sys.exit("Leak check failed:\n" + "\n".join(found))
        for p in (book, package):
            manifest["files"][p.relative_to(folder).as_posix()] = kit.sha(p.read_bytes())
    (folder / "manifest.json").write_text(json.dumps(manifest, indent=1) + "\n", encoding="utf-8")
    return manifest


# ---------------------------------------------------------------------- import
def import_submission(reviewer: str, path: Path, folder: Path = PILOT, out: Path = SUBMISSIONS) -> dict[str, Any]:  # fmt: skip
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    to_case = {c["pilot_id"]: c["case_id"] for c in manifest["selection"]}
    if path.suffix.lower() == ".csv":
        table = hr.read_csv(path)
        rows = [COLUMNS] + [[r.get(c, "") for c in COLUMNS] for r in table]
        feedback: list[list[str]] = []
    else:
        rows = read_xlsx(path, "Review")
        feedback = [r for r in read_xlsx(path, "Feedback")[1:] if any(r)]
    if not rows or rows[0][: len(COLUMNS)] != COLUMNS:
        sys.exit(f"{path.name}: the sheet 'Review' must keep the columns {COLUMNS}")
    converted = []
    for row in rows[1:]:
        if not any(row):
            continue
        values = dict(zip(COLUMNS, (row + [""] * len(COLUMNS))[: len(COLUMNS)], strict=True))
        pid = values.pop("pilot_id")
        # An unknown pilot id stays visible, so that ``check`` reports it.
        converted.append({"case_id": to_case.get(pid, f"unknown:{pid}"), **values})
    out.mkdir(parents=True, exist_ok=True)
    target = out / f"reviewer_{reviewer}.csv"
    kit.write_csv(target, ["case_id", *COLUMNS[1:]], converted)  # "x": a second import is refused
    if feedback:
        kit.write_csv(out / f"feedback_{reviewer}.csv", ["topic", "comment"],
                      [{"topic": f[0], "comment": [*f, ""][1]} for f in feedback])  # fmt: skip
    sub = kit.check("matching", target, folder)
    for key, r in sub.rows.items():
        if r[CONTEXT].lower() not in {"", "yes", "no"}:
            sub.problems.append(f"{key}: {CONTEXT} is {r[CONTEXT]!r}, not yes or no")
            sub.status = "invalid"
    statuses = [r["reviewer_status"] for r in sub.rows.values()]
    return sub.summary() | {
        "saved_as": str(target),
        "ambiguous": statuses.count("ambiguous"),
        "insufficient_information": statuses.count("insufficient_information"),
        "low_confidence": sum(r[kit.CONF] == "low" for r in sub.rows.values()),
        CONTEXT: [k for k, r in sub.rows.items() if r[CONTEXT].lower() == "yes"],
        "feedback_rows": len(feedback),
    }


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)  # fmt: skip
    p.add_argument("action", choices=("prepare", "import"))
    p.add_argument("args", nargs="*")
    a = p.parse_args(argv)
    if a.action == "prepare":
        m = prepare()
        print(json.dumps({"cases": len(m["selection"]), "files": m["files"]}, indent=1))
        return 0
    reviewer, file = a.args
    if reviewer not in kit.REVIEWERS:
        p.error("reviewer is A or B")
    result = import_submission(reviewer, Path(file))
    print(json.dumps(result, indent=1))
    return 0 if result["status"] == "complete" else 1


if __name__ == "__main__":
    raise SystemExit(main())
