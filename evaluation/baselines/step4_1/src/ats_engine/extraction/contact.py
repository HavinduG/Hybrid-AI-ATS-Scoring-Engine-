"""Candidate contact extraction (personal data, kept apart from the profile).

Never logged, never scored, never sent anywhere. Links are recorded and not fetched.
Phone numbers are searched only in the top region and on labelled lines, so that date
ranges and figures elsewhere are not mistaken for phone numbers. Nothing about the
person (gender, age, nationality, ethnicity...) is inferred.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Final

from ats_engine.domain.cv import ContactInformation, CVSection, CVSectionType
from ats_engine.extraction.dates import find_dates
from ats_engine.extraction.sections import lookup_heading
from ats_engine.extraction.segments import TITLE_NOUNS, words
from ats_engine.extraction.text import ExtractionText, Line

COMPONENT: Final = "contact_extractor"
VERSION: Final = "1.0.0"

EMAIL_RE: Final = re.compile(
    r"[A-Za-z0-9._%+\-]{1,64}@[A-Za-z0-9\-]{1,63}(?:\.[A-Za-z0-9\-]{1,63}){0,4}\.[A-Za-z]{2,24}"
)
PHONE_RE: Final = re.compile(r"(?<![\w/])\+?\(?\d[\d ()\-.]{6,18}\d(?![\w/])")
URL_RE: Final = re.compile(
    r"\b(?:https?://|www\.)[^\s<>\"'()|,]{1,200}|\b(?:[a-z0-9\-]{1,63}\.)?(?:linkedin|github)\.com/[^\s<>\"'()|,]{1,200}",
    re.I,
)
_PHONE_LABEL_RE: Final = re.compile(r"\b(?:phone|tel|telephone|mobile|mob|cell|whatsapp)\b", re.I)
_NAME_LABEL_RE: Final = re.compile(r"^\s*(?:full )?name\s*:\s*(?P<n>.+)$", re.I)
_NAME_TOKEN_RE: Final = re.compile(r"^[^\W\d_][^\W\d_'’.\-]*(?:[-'’][^\W\d_]+)*\.?$")


def _looks_like_name(text: str) -> bool:
    parts = text.split()
    if not 2 <= len(parts) <= 4 or len(text) > 60:
        return False
    if any(not _NAME_TOKEN_RE.match(p) or not p[0].isupper() for p in parts):
        return False
    if lookup_heading(text) is not None:
        return False
    return not (set(words(text)) & TITLE_NOUNS)


class ContactExtractor:
    def extract(self, text: ExtractionText, sections: list[CVSection]) -> ContactInformation:
        top = [
            s
            for s in sections
            if s.section_type in {CVSectionType.CONTACT, CVSectionType.UNCLASSIFIED}
        ]
        top_end = (
            top[0].char_end
            if top and top[0].char_start == (text.lines[0].start if text.lines else 0)
            else -1
        )
        evidence = []
        emails: list[str] = []
        phones: list[str] = []
        linkedin: list[str] = []
        github: list[str] = []
        sites: list[str] = []
        name: str | None = None

        def ev(a: int, b: int, rule: str) -> None:
            evidence.append(
                text.evidence(a, b, method="pattern", extractor=COMPONENT, version=VERSION, rule_id=rule,
                              section="contact")
            )  # fmt: skip

        contact_sections = [s for s in sections if s.section_type is CVSectionType.CONTACT]
        for line in text.lines:
            in_top = line.end <= top_end or any(
                s.char_start <= line.start <= s.char_end for s in contact_sections
            )
            for m in EMAIL_RE.finditer(line.text):
                if m.group() not in emails:
                    emails.append(m.group())
                    ev(line.start + m.start(), line.start + m.end(), "CON-001")
            masked = EMAIL_RE.sub(lambda mm: " " * len(mm.group()), line.text)
            for m in URL_RE.finditer(masked):
                url = m.group().rstrip(".;:")
                low = url.casefold()
                target = (
                    linkedin if "linkedin.com" in low else github if "github.com" in low else sites
                )
                if url not in target:
                    target.append(url)
                    ev(line.start + m.start(), line.start + m.start() + len(url), "CON-003")
            if in_top or _PHONE_LABEL_RE.search(line.text):
                masked2 = URL_RE.sub(lambda mm: " " * len(mm.group()), masked)
                date_spans = [(d.start, d.end) for d in find_dates(masked2)]
                for m in PHONE_RE.finditer(masked2):
                    digits = sum(c.isdigit() for c in m.group())
                    if not 7 <= digits <= 15:
                        continue
                    if any(not (m.end() <= s or m.start() >= e) for s, e in date_spans):
                        continue
                    phone = m.group().strip()
                    if phone not in phones:
                        phones.append(phone)
                        ev(line.start + m.start(), line.start + m.end(), "CON-002")
            label = _NAME_LABEL_RE.match(line.text)
            if name is None and label and _looks_like_name(label.group("n").strip()):
                name = label.group("n").strip()
                start = line.start + label.start("n")
                ev(start, start + len(name), "CON-004")
        if name is None:
            name = self._name_from_top(text, top_end, ev)
        return ContactInformation(
            name=name, emails=emails, phones=phones, linkedin_urls=linkedin, github_urls=github,
            websites=sites, evidence=evidence,
        )  # fmt: skip

    @staticmethod
    def _name_from_top(
        text: ExtractionText, top_end: int, ev: Callable[[int, int, str], object]
    ) -> str | None:
        candidates: list[Line] = [
            ln for ln in text.lines[:3] if top_end < 0 or ln.end <= top_end
        ] or text.lines[:1]
        for line in candidates:
            content = line.content
            first = re.split(r"\s+[|·•—–]\s+", content)[0].strip()
            if _looks_like_name(first):
                start = line.content_start
                ev(start, start + len(first), "CON-005")
                return first
        return None


def redact(contact: ContactInformation) -> ContactInformation:
    """A representation safe for evaluation output and debugging: presence only."""
    return ContactInformation(
        name="[REDACTED]" if contact.name else None,
        emails=["[REDACTED_EMAIL]"] * len(contact.emails),
        phones=["[REDACTED_PHONE]"] * len(contact.phones),
        linkedin_urls=["[REDACTED_URL]"] * len(contact.linkedin_urls),
        github_urls=["[REDACTED_URL]"] * len(contact.github_urls),
        websites=["[REDACTED_URL]"] * len(contact.websites),
        evidence=[],
        is_redacted=True,
    )
