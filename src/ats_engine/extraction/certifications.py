"""Certification, licence and training extraction.

Each non-detail line in a certifications, licences or training section is one item.
Status is set from explicit wording only. A training course is never reported as a
certification, and nothing is verified externally (``verified`` is always False).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from typing import Final

from ats_engine.domain.cv import CertificationRecord, CertificationStatus, CVSection, CVSectionType
from ats_engine.domain.extraction import DateRange, ExtractionStatus
from ats_engine.extraction.cv_corrections import (
    PROSE_CERT_RE,
    certificate_name,
    certificate_state,
)
from ats_engine.extraction.dates import find_dates
from ats_engine.extraction.segments import split_fields
from ats_engine.extraction.text import Deadline, ExtractionText, Line

COMPONENT: Final = "certification_extractor"
VERSION: Final = "1.2.0"

ISSUERS: Final = (
    "Amazon Web Services", "AWS", "Microsoft", "Google Cloud", "Google", "Cisco", "CompTIA",
    "Project Management Institute", "PMI", "AXELOS", "PeopleCert", "Scrum Alliance", "Scrum.org",
    "(ISC)²", "ISC2", "ISACA", "Oracle", "Salesforce", "HubSpot Academy", "HubSpot", "Coursera",
    "Udemy", "edX", "LinkedIn Learning", "CIMA", "ACCA", "CFA Institute", "CIPD", "SHRM",
    "Red Cross", "American Heart Association", "British Council", "Meta", "IBM", "Tableau",
    "Databricks", "Snowflake", "Linux Foundation", "CNCF", "HashiCorp", "Red Hat",
    "Chartered Institute of Marketing", "CA Sri Lanka", "ICASL", "SLIM", "NAITA", "IELTS",
    "Institute of Chartered Accountants of Sri Lanka", "Nursing Council", "Sri Lanka Medical Council",
    "City & Guilds", "Pearson", "ASQ", "IIBA", "APICS", "CILT", "Chartered Institute of Procurement & Supply",
    "CIPS", "SLASSCOM", "Institute of Bankers of Sri Lanka", "IBSL", "Pearson Edexcel",
)  # fmt: skip
_ISSUER_SET: Final = {i.casefold(): i for i in ISSUERS}
_ORG_RE: Final = re.compile(
    r"^[A-Z][\w&. -]{2,60}\b(?:Foundation|Institute|Academy|Association|Society|Council)\s*$"
)
_BY_RE: Final = re.compile(
    r"\b(?:issued by|awarded by|by|from|via)\s+(?P<i>[A-Z][\w&.()² -]{1,60}?)(?=\s*(?:$|[|,(–—;]|\s-\s|\d))"
)
_CRED_RE: Final = re.compile(
    r"\b(?:credential(?: id)?|certificate (?:no|number)|licen[cs]e (?:no|number)|id)\s*[.:#]?\s*(?P<c>[A-Z0-9][A-Z0-9\-]{3,40})\b",
    re.I,
)
_EXPIRY_RE: Final = re.compile(
    r"\b(?:expires?|expiry|expiration|valid (?:until|till|through)|exp\.?)\s*:?\s*$", re.I
)
_ISSUED_RE: Final = re.compile(
    r"\b(?:issued|obtained|earned|awarded|certified)\s*(?:on|in)?\s*:?\s*$", re.I
)
_CERT_SEPARATORS: Final = re.compile(r"\s*\|\s*|\s+[•·]\s+|\s*;\s*|\t+")
_STATUS_PAREN_RE: Final = re.compile(
    r"\s*\((?:expired|in progress|ongoing|expected|pursuing|online course|course|training|workshop|webinar|"
    r"e-learning|self-paced)[^)]*\)?\s*$",
    re.I,
)
_DETAIL_RE: Final = re.compile(
    r"^(?:credential|issued|expires?|expiry|valid|licen[cs]e (?:no|number)|id\b)", re.I
)

_STATUS_RULES: Final[tuple[tuple[re.Pattern[str], CertificationStatus], ...]] = (
    (re.compile(r"\bexpired\b", re.I), CertificationStatus.EXPIRED),
    (re.compile(r"\b(?:in progress|pursuing|candidate|expected|studying for|preparing for|ongoing|currently completing|working towards|planned (?:for|in)|scheduled (?:for|in)|not yet (?:taken|completed|obtained|awarded))\b", re.I), CertificationStatus.IN_PROGRESS),
    (re.compile(r"\bcertificate of (?:participation|attendance)\b|\bparticipat(?:ed|ion)\b|\battended\b", re.I), CertificationStatus.PARTICIPATION),
    (re.compile(r"\b(?:workshop|seminar|webinar|conference)\b", re.I), CertificationStatus.WORKSHOP),
    (re.compile(r"\b(?:course|training|bootcamp|boot camp|programme|program|masterclass|mooc|tutorial)\b", re.I), CertificationStatus.TRAINING_COURSE),
    (re.compile(r"\b(?:certified|certification|certificate|licen[cs]e[d]?|accredited|accreditation|chartered|registered|practitioner|professional|associate|specialist|expert|foundation|green belt|black belt|member)\b", re.I), CertificationStatus.COMPLETED),
)  # fmt: skip


_SENTENCE_SECTIONS: Final = frozenset(
    {
        CVSectionType.SUMMARY,
        CVSectionType.EXPERIENCE,
        CVSectionType.INTERNSHIPS,
        CVSectionType.EDUCATION,
    }
)


@dataclass(slots=True)
class CertificationSpan:
    record: CertificationRecord
    start: int
    end: int


def certification_status(text: str, section_type: CVSectionType) -> CertificationStatus:
    for pattern, status in _STATUS_RULES:
        if pattern.search(text):
            return status
    if section_type is CVSectionType.TRAINING:
        return CertificationStatus.TRAINING_COURSE
    return CertificationStatus.UNKNOWN


class CertificationExtractor:
    def __init__(self, reference_date: date, corrected: bool = False) -> None:
        self.reference_date = reference_date
        self.corrected = corrected  # extraction configuration 1.1.0
        self._counter = 0

    def extract(
        self, text: ExtractionText, sections: list[CVSection], deadline: Deadline | None = None
    ) -> list[CertificationSpan]:
        out: list[CertificationSpan] = []
        kinds = {CVSectionType.CERTIFICATIONS, CVSectionType.TRAINING}
        for section in (s for s in sections if s.section_type in kinds):
            if deadline is not None:
                deadline.check()
            lines = [
                ln for ln in text.lines_between(section.char_start, section.char_end)
                if not (section.evidence and ln.start == section.char_start)
            ]  # fmt: skip
            groups: list[list[Line]] = []
            for ln in lines:
                if groups and _DETAIL_RE.match(ln.content):
                    groups[-1].append(ln)
                else:
                    groups.append([ln])
            for group in groups:
                rec = self._record(text, section, group)
                if rec is not None:
                    out.append(rec)
        return out + (self._in_sentences(text, sections) if self.corrected else [])

    def _in_sentences(
        self, text: ExtractionText, sections: list[CVSection]
    ) -> list[CertificationSpan]:
        """ "I hold the CIMA certification" in a summary or among the duties of a job."""
        out: list[CertificationSpan] = []
        for section in (s for s in sections if s.section_type in _SENTENCE_SECTIONS):
            for line in text.lines_between(section.char_start, section.char_end):
                for m in PROSE_CERT_RE.finditer(text.text, line.start, line.end):
                    status, exam = certificate_state(m.group()) or (
                        certification_status(m.group(), section.section_type), None,
                    )  # fmt: skip
                    dates = find_dates(m.group(), m.start())
                    self._counter += 1
                    record = CertificationRecord(
                        record_id=f"cert-{self._counter:03d}", name=m["n"] or m["t"],
                        issue_date=dates[0].range if dates else None,
                        certification_status=status, exam_result=exam,
                        evidence=[
                            text.evidence(
                                m.start(), m.end(), method="sentence_rule", extractor=COMPONENT,
                                version=VERSION, rule_id="CER-002",
                                section=section.section_type.value, section_id=section.section_id,
                            )
                        ],
                    )  # fmt: skip
                    out.append(CertificationSpan(record, m.start(), m.end()))
        return out

    def _record(
        self, text: ExtractionText, section: CVSection, group: list[Line]
    ) -> CertificationSpan | None:
        head = group[0]
        joined = " ".join(ln.content for ln in group)
        dates = [m for ln in group for m in find_dates(ln.text, ln.start)]
        issue: DateRange | None = None
        expiry: DateRange | None = None
        for m in dates:
            ln = next(x for x in group if x.start <= m.start <= x.end)
            before = text.text[ln.start : m.start]
            if _EXPIRY_RE.search(before):
                expiry = m.range
            elif m.is_range and m.range.end is not None and issue is None:
                issue, expiry = m.range, None
            elif issue is None:
                issue = m.range
        remove = [(m.start, m.end) for m in dates]
        cred = _CRED_RE.search(joined)
        # With explicit field separators ("|", tab), a comma belongs to the name
        # ("Oracle Certified Professional, Java SE 11 Developer").
        segments = split_fields(
            head,
            remove,
            _CERT_SEPARATORS,
            commas="|" not in head.content and "\t" not in head.content,
        )
        if not segments:
            return None
        name_seg = segments[0]
        issuer = None
        by = _BY_RE.search(head.content)
        if by:
            issuer = by.group("i").strip()
        else:
            for seg in segments[1:]:
                key = seg.text.strip().casefold()
                if key in _ISSUER_SET:
                    issuer = _ISSUER_SET[key]
                    break
            else:
                # "Title | The Example Foundation": an organisation word ends the issuer.
                issuer = next(
                    (s.text.strip() for s in segments[1:] if _ORG_RE.search(s.text.strip())),
                    None,
                )
        name = name_seg.text
        if by and by.start() > 0:
            cut = name.casefold().find(by.group().casefold()[: len(by.group()) // 2])
            if cut > 0:
                name = name[:cut].strip(" ,-–—")
        name = _STATUS_PAREN_RE.sub("", name).strip()
        status_value = certification_status(joined, section.section_type)
        if (
            expiry is not None
            and expiry.end is not None
            and status_value is not CertificationStatus.IN_PROGRESS
        ):
            end = (expiry.end.year, expiry.end.month or 12)
            if end < (self.reference_date.year, self.reference_date.month):
                status_value = CertificationStatus.EXPIRED
        if issue is not None and issue.is_expected:
            status_value = CertificationStatus.IN_PROGRESS
        exam_result = None
        notes: list[str] = []
        if self.corrected:
            stated = certificate_state(joined)
            if stated is not None:
                status_value, exam_result = stated
            elif status_value is CertificationStatus.UNKNOWN and expiry is not None:
                status_value = CertificationStatus.COMPLETED  # "valid until" a date to come
            if exam_result == "passed":
                notes = ["an exam was passed; that the certificate was awarded is not stated"]
            name = certificate_name(name)
        dated_listing = False
        if (
            status_value is CertificationStatus.UNKNOWN
            and section.section_type is CVSectionType.CERTIFICATIONS
            and exam_result is None
            and issue is not None
            and issue.end is not None
            and not issue.is_expected
        ):
            # Listed under a certifications heading with a past date and no other cue:
            # read as obtained (the CV's claim; never verified), with a note saying so.
            status_value = CertificationStatus.COMPLETED
            dated_listing = True
        self._counter += 1
        record = CertificationRecord(
            record_id=f"cert-{self._counter:03d}",
            name=name or head.content,
            issuer=issuer,
            issue_date=issue,
            expiry_date=expiry,
            credential_id=cred.group("c") if cred else None,
            certification_status=status_value,
            exam_result=exam_result,
            evidence=[
                text.evidence(
                    head.content_start, group[-1].end, method="line_rule", extractor=COMPONENT,
                    version=VERSION, rule_id="CER-001", section=section.section_type.value,
                    section_id=section.section_id,
                )
            ],
            status=ExtractionStatus.CLEAR if status_value is not CertificationStatus.UNKNOWN else ExtractionStatus.PARTIAL,
            uncertainty=notes or (["completion read from a dated listing; not stated explicitly"] if dated_listing
                         else [] if status_value is not CertificationStatus.UNKNOWN else ["completion status not stated"]),
        )  # fmt: skip
        return CertificationSpan(record, head.start, group[-1].end)
