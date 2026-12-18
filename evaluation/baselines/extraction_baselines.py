"""Phase 3 comparison baselines (deliberately simple, written to the spec).

Baseline A - regex section headings + exact dictionary of canonical skill names + basic
            "Mon YYYY - Mon YYYY" dates. Every skill found is an asserted skill; every JD
            skill is a required requirement; no groups.
Baseline B - spaCy ``en_core_web_sm``: PhraseMatcher over every taxonomy alias (LOWER)
            + NER (ORG for employers, DATE for dates) + a sentence-level "preferred" cue
            for JD priority; no groups, no context handling.

Both emit the evaluation format of ``ats_engine.evaluation.extraction_metrics``.
They reuse the taxonomy's names/aliases (the same knowledge as the engine), so the
comparison measures the extraction logic, not the vocabulary.
"""

from __future__ import annotations

import re
from typing import Any

from ats_engine.extraction.taxonomy import Taxonomy

STANDARD_HEADINGS = {
    "summary": "summary", "profile": "summary", "professional summary": "summary",
    "experience": "experience", "work experience": "experience", "professional experience": "experience",
    "education": "education", "skills": "skills", "technical skills": "skills", "projects": "projects",
    "certifications": "certifications", "languages": "languages", "internships": "internships",
    "volunteer experience": "volunteering",
}  # fmt: skip
JD_HEADINGS = {
    "about us": "company", "responsibilities": "responsibilities", "requirements": "requirements",
    "qualifications": "requirements", "nice to have": "preferred", "preferred qualifications": "preferred",
    "benefits": "benefits", "how to apply": "application",
}  # fmt: skip
MON = {
    m: i + 1
    for i, m in enumerate(
        ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
    )
}
DATE = r"(?:(?P<m{0}>Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+)?(?P<y{0}>(?:19|20)\d\d)"
RANGE_RE = re.compile(
    DATE.format(1) + r"\s*[-–—]\s*(?:" + DATE.format(2) + r"|(?P<cur>Present|Current|Now))", re.I
)
DEGREE_RE = re.compile(
    r"\b(?:(?P<b>BSc|BA|BBA|Bachelor)|(?P<m>MSc|MBA|Master)|(?P<d>PhD|Doctor)|(?P<h>HND|Higher National Diploma)|(?P<dip>Diploma)|(?P<s>GCE))\b"
)
LANGS = ["English", "Sinhala", "Tamil", "French", "German", "Hindi", "Spanish", "Arabic"]


def _sections(lines: list[str], table: dict[str, str]) -> list[tuple[int, str, str]]:
    out = []
    for i, ln in enumerate(lines):
        key = ln.strip().rstrip(":").casefold()
        if key in table:
            out.append((i, table[key], ln.strip()))
    return out


def _section_of(secs: list[tuple[int, str, str]], i: int) -> str | None:
    cur = None
    for start, kind, _ in secs:
        if start <= i:
            cur = kind
    return cur


def _ym(m: re.Match[str], n: int) -> dict[str, int | None]:
    mon = m.group(f"m{n}")
    return {"year": int(m.group(f"y{n}")), "month": MON[mon[:3].lower()] if mon else None}


class BaselineA:
    name = "baseline_a_regex_dictionary"

    def __init__(self, taxonomy: Taxonomy) -> None:
        names = sorted(((r.canonical_name, r.skill_id) for r in taxonomy.records.values() if not r.abstract),
                       key=lambda x: -len(x[0]))  # fmt: skip
        self.patterns = [
            (re.compile(r"(?<![\w.+#])" + re.escape(n) + r"(?![\w+#])", re.I), sid)
            for n, sid in names
        ]

    def skills_in(self, text: str) -> list[str]:
        found: list[str] = []
        for pat, sid in self.patterns:
            if pat.search(text) and sid not in found:
                found.append(sid)
        return found

    def cv(self, text: str) -> dict[str, Any]:
        lines = text.splitlines()
        secs = _sections(lines, STANDARD_HEADINGS)
        employment = []
        for i, ln in enumerate(lines):
            m = RANGE_RE.search(ln)
            if not m or _section_of(secs, i) not in {"experience", "internships", None}:
                continue
            head = ln[: m.start()].strip(" |,(") or (lines[i - 1] if i else "")
            parts = [p.strip() for p in re.split(r"\s*\|\s*|,\s+| at ", head) if p.strip()]
            employment.append({
                "title": parts[0] if parts else None, "employer": parts[1] if len(parts) > 1 else None,
                "start": _ym(m, 1), "end": None if m.group("cur") else _ym(m, 2),
                "is_current": bool(m.group("cur")), "employment_type": "unspecified",
            })  # fmt: skip
        education = []
        for i, ln in enumerate(lines):
            d = DEGREE_RE.search(ln)
            if d and _section_of(secs, i) == "education":
                kind = next(k for k, v in d.groupdict().items() if v)
                qt = {
                    "b": "bachelor",
                    "m": "master",
                    "d": "doctorate",
                    "h": "higher_diploma",
                    "dip": "diploma",
                    "s": "school",
                }[kind]
                parts = [p.strip() for p in re.split(r"\s*\|\s*|,\s+", ln)]
                education.append({"qualification_type": qt, "field": None,
                                  "institution": parts[1] if len(parts) > 1 else None, "status": "completed"})  # fmt: skip
        certs = [{"name": re.split(r"\s*\|\s*|,\s+", ln)[0], "status": "completed"}
                 for i, ln in enumerate(lines) if ln.strip() and _section_of(secs, i) == "certifications"
                 and ln.strip().casefold() not in STANDARD_HEADINGS]  # fmt: skip
        achievements = [{"value": float(m.group(1).replace(",", "")), "type": "percentage_change"}
                        for m in re.finditer(r"(\d+(?:\.\d+)?)\s?%", text)]  # fmt: skip
        achievements += [{"value": float(m.group(1).replace(",", "")), "type": "currency"}
                         for m in re.finditer(r"\$\s?(\d[\d,]*)", text)]  # fmt: skip
        email = re.findall(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", text)
        phone = re.findall(r"\+?\d[\d ()-]{7,}\d", text)
        return {
            "sections": [{"type": k, "heading": h} for _, k, h in secs],
            "skills": [
                {"skill_id": s, "status": "listed", "asserted": True} for s in self.skills_in(text)
            ],
            "skill_records": {},
            "employment": employment,
            "total_months": None,
            "education": education,
            "certifications": certs,
            "projects": [],
            "achievements": achievements,
            "languages": [
                {"language": lang, "level_text": None}
                for lang in LANGS
                if re.search(rf"\b{lang}\b", text)
            ],
            "contact": {
                "name": lines[0].strip() if lines else None,
                "emails": email[:1],
                "phones": phone[:1],
            },
            "evidence": None,
        }

    def jd(self, text: str) -> dict[str, Any]:
        lines = text.splitlines()
        secs = _sections(lines, JD_HEADINGS)
        reqs = [{"key": s, "category": "technical_skill", "priority": "required", "explicit": True, "polarity": "positive"}
                for s in self.skills_in(text)]  # fmt: skip
        for m in re.finditer(r"(\d+)\+?\s*years?", text):
            reqs.append({"key": f"exp:{m.group(1)}:-:general:", "category": "work_experience", "priority": "required",
                         "explicit": True, "polarity": "positive"})  # fmt: skip
        return {"title": lines[0].strip() if lines else None, "sections": [{"type": k, "heading": h} for _, k, h in secs],
                "requirements": reqs, "groups": []}  # fmt: skip


class BaselineB:
    name = "baseline_b_spacy_phrasematcher_ner"

    def __init__(self, taxonomy: Taxonomy) -> None:
        from spacy.matcher import PhraseMatcher

        from ats_engine.extraction.nlp import load_spacy_model

        self.nlp, self.load_seconds = load_spacy_model()
        self.matcher = PhraseMatcher(self.nlp.vocab, attr="LOWER")
        for rec in taxonomy.records.values():
            if rec.abstract:
                continue
            self.matcher.add(rec.skill_id, [self.nlp.make_doc(a.text) for a in rec.aliases])
        self.a = BaselineA(taxonomy)

    def _skills(self, doc: Any) -> list[tuple[str, Any]]:
        out = []
        for match_id, start, end in self.matcher(doc):
            out.append((self.nlp.vocab.strings[match_id], doc[start:end]))
        return out

    def cv(self, text: str) -> dict[str, Any]:
        doc = self.nlp(text)
        base = self.a.cv(text)
        seen: list[str] = []
        for sid, _span in self._skills(doc):
            if sid not in seen:
                seen.append(sid)
        base["skills"] = [{"skill_id": s, "status": "listed", "asserted": True} for s in seen]
        # NER: an ORG on (or next to) a dated line is the employer.
        orgs = [(e.start_char, e.text) for e in doc.ents if e.label_ == "ORG"]
        lines = text.splitlines()
        offsets, pos = [], 0
        for ln in lines:
            offsets.append(pos)
            pos += len(ln) + 1
        for rec in base["employment"]:
            title = rec["title"] or ""
            idx = next((i for i, ln in enumerate(lines) if title and title in ln), None)
            if idx is None:
                continue
            lo, hi = (
                offsets[max(0, idx - 1)],
                offsets[min(len(lines) - 1, idx + 1)] + len(lines[min(len(lines) - 1, idx + 1)]),
            )
            near = [t for s, t in orgs if lo <= s <= hi and t not in title]
            if near:
                rec["employer"] = near[0]
        return base

    def jd(self, text: str) -> dict[str, Any]:
        doc = self.nlp(text)
        base = self.a.jd(text)
        reqs = []
        for sid, span in self._skills(doc):
            sent = span.sent.text.lower()
            prio = (
                "preferred"
                if re.search(r"prefer|advantage|nice to have|plus|desirable|bonus", sent)
                else "required"
            )
            if not any(r["key"] == sid for r in reqs):
                reqs.append({"key": sid, "category": "technical_skill", "priority": prio, "explicit": True,
                             "polarity": "positive"})  # fmt: skip
        base["requirements"] = reqs + [
            r for r in base["requirements"] if r["key"].startswith("exp:")
        ]
        return base
