"""Shared helpers for record extraction: entry grouping, field splitting and lexicons.

An *entry* is a header group (one to three short non-bullet lines: title, organisation,
dates, location) followed by its description lines (bullets or sentences). Fields are
classified from cue words only. A segment that no cue explains is reported as
uncertain, never silently assigned.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Final

from ats_engine.extraction.dates import DateMatch, find_dates
from ats_engine.extraction.text import Line

TITLE_NOUNS: Final = frozenset(
    [
        "engineer",
        "developer",
        "programmer",
        "architect",
        "analyst",
        "scientist",
        "consultant",
        "manager",
        "director",
        "lead",
        "head",
        "officer",
        "executive",
        "assistant",
        "associate",
        "specialist",
        "coordinator",
        "administrator",
        "accountant",
        "auditor",
        "clerk",
        "cashier",
        "teller",
        "banker",
        "nurse",
        "physician",
        "doctor",
        "pharmacist",
        "therapist",
        "technician",
        "technologist",
        "teacher",
        "lecturer",
        "tutor",
        "instructor",
        "professor",
        "trainer",
        "designer",
        "writer",
        "editor",
        "marketer",
        "representative",
        "agent",
        "advisor",
        "adviser",
        "supervisor",
        "intern",
        "trainee",
        "apprentice",
        "receptionist",
        "chef",
        "cook",
        "waiter",
        "bartender",
        "housekeeper",
        "attendant",
        "driver",
        "planner",
        "buyer",
        "controller",
        "partner",
        "founder",
        "owner",
        "president",
        "vp",
        "ceo",
        "cto",
        "cfo",
        "coo",
        "recruiter",
        "generalist",
        "secretary",
        "operator",
        "inspector",
        "surveyor",
        "strategist",
        "volunteer",
        "tester",
        "steward",
        "concierge",
        "merchandiser",
        "dispatcher",
        "storekeeper",
        "researcher",
        "fellow",
        "paralegal",
        "bookkeeper",
        "underwriter",
        "actuary",
        "economist",
        "midwife",
        "paramedic",
        "radiographer",
        "dietitian",
        "counsellor",
        "counselor",
        "caregiver",
        "principal",
        "headteacher",
        "coach",
        "mentor",
        "ambassador",
        "associate-director",
        "superintendent",
        "foreman",
        "fitter",
        "electrician",
        "mechanic",
        "welder",
        "machinist",
        "draughtsman",
        "draftsman",
        "sre",
        "devops",
        "administrator-officer",
        "consultant-intern",
        "host",
        "hostess",
        "server",
        "barista",
        "porter",
        "valet",
        "expert",
    ]
)
ORG_SUFFIXES: Final = frozenset(
    [
        "ltd",
        "ltd.",
        "limited",
        "inc",
        "inc.",
        "llc",
        "llp",
        "plc",
        "pvt",
        "pvt.",
        "gmbh",
        "corp",
        "corp.",
        "corporation",
        "company",
        "co",
        "co.",
        "group",
        "holdings",
        "bank",
        "hospital",
        "clinic",
        "university",
        "college",
        "school",
        "academy",
        "institute",
        "solutions",
        "technologies",
        "technology",
        "systems",
        "services",
        "labs",
        "laboratories",
        "hotel",
        "hotels",
        "resort",
        "resorts",
        "partners",
        "associates",
        "agency",
        "council",
        "ministry",
        "foundation",
        "trust",
        "logistics",
        "consulting",
        "consultancy",
        "studio",
        "studios",
        "industries",
        "enterprises",
        "international",
        "global",
        "networks",
        "health",
        "healthcare",
        "pharma",
        "pharmaceuticals",
        "motors",
        "airlines",
        "retail",
        "stores",
        "foods",
        "finance",
        "capital",
        "insurance",
        "media",
        "digital",
        "software",
        "ventures",
        "cooperative",
        "authority",
        "bureau",
        "firm",
        "exports",
        "imports",
        "manufacturing",
        "engineering",
        "construction",
        "telecom",
        "telecommunications",
        "analytics",
        "marketing",
        "travels",
        "tours",
        "apparel",
        "textiles",
        "plantations",
        "energy",
        "power",
        "hospitality",
        "mart",
        "supermarkets",
        "restaurant",
        "restaurants",
        "cafe",
        "bakery",
        "charity",
        "ngo",
    ]
)
EMPLOYMENT_TYPE_CUES: Final[tuple[tuple[re.Pattern[str], str], ...]] = (
    (re.compile(r"\bself[- ]employed\b", re.I), "self_employed"),
    (re.compile(r"\bfreelanc(?:e|er|ing)\b", re.I), "freelance"),
    (re.compile(r"\bpart[- ]time\b", re.I), "part_time"),
    (re.compile(r"\bfull[- ]time\b", re.I), "full_time"),
    (re.compile(r"\b(?:fixed[- ]term )?contract(?:or)?\b", re.I), "contract"),
    (
        re.compile(
            r"\bintern(?:ship)?\b|\bindustrial (?:training|placement)\b|\bplacement\b", re.I
        ),
        "internship",
    ),
    (re.compile(r"\bvolunteer(?:ing)?\b|\bvoluntary\b", re.I), "volunteer"),
)
COUNTRIES: Final = frozenset(
    """sri lanka|india|united kingdom|uk|united states|usa|us|singapore|australia|canada|germany
    |united arab emirates|uae|qatar|maldives|ireland|netherlands|france|spain|italy|japan
    |malaysia|new zealand|south africa|kenya|nigeria|pakistan|bangladesh|nepal|sweden|norway
    |denmark|finland|switzerland|belgium|portugal|poland|saudi arabia|oman|kuwait|bahrain
    |hong kong|china|philippines|thailand|vietnam|indonesia|egypt|brazil|mexico|chile
    |argentina|scotland|england|wales""".replace("\n", "")
    .replace(" |", "|")
    .split("|")
)
CITIES: Final = frozenset(
    """colombo|kandy|galle|jaffna|negombo|kurunegala|matara|batticaloa|trincomalee|anuradhapura
    |ratnapura|badulla|moratuwa|dehiwala|nugegoda|malabe|kaduwela|gampaha|kelaniya
    |battaramulla|rajagiriya|panadura|kalutara|wattala|ja-ela|katunayake|london|manchester
    |leeds|birmingham|bristol|edinburgh|glasgow|cardiff|belfast|bangalore|bengaluru|chennai
    |mumbai|hyderabad|pune|delhi|new delhi|sydney|melbourne|brisbane|perth|auckland|toronto
    |vancouver|dubai|abu dhabi|doha|muscat|riyadh|berlin|munich|dublin|amsterdam|paris
    |madrid|new york|san francisco|seattle|austin|boston|chicago|los angeles|singapore
    |kuala lumpur|male|tokyo|cape town|nairobi|lagos|karachi|dhaka|kathmandu|stockholm
    |oslo|copenhagen|zurich|brussels|lisbon|warsaw""".replace("\n", "")
    .replace(" |", "|")
    .split("|")
)
WORK_MODES: Final = frozenset({"remote", "hybrid", "on-site", "onsite", "work from home", "wfh"})

# Strong separators between header fields. A plain hyphen must be spaced.
SEPARATOR_RE: Final = re.compile(r"\s+[|·•—–]\s+|\s+-\s+|\s*\|\s*|\s+@\s+|\s+at\s+|\t+")
_PAREN_RE: Final = re.compile(r"\(([^()]{1,60})\)")
_WORD_RE: Final = re.compile(r"[^\W_][\w&.'-]*")


def words(text: str) -> list[str]:
    return [w.casefold().rstrip(".") for w in _WORD_RE.findall(text)]


def is_location(text: str) -> bool:
    t = text.strip().strip(",").casefold()
    if not t:
        return False
    if t in WORK_MODES or t in CITIES or t in COUNTRIES:
        return True
    parts = [p.strip() for p in t.split(",") if p.strip()]
    if len(parts) >= 2 and all(
        p in CITIES or p in COUNTRIES or p in WORK_MODES for p in parts[-1:]
    ):
        head = parts[0]
        return len(head.split()) <= 3 and not (set(head.split()) & TITLE_NOUNS)
    return False


def title_score(text: str) -> int:
    ws = words(text)
    if not ws:
        return 0
    score = 0
    if ws[-1] in TITLE_NOUNS:
        score += 3
    elif any(w in TITLE_NOUNS for w in ws):
        score += 1
    if any(
        w in {"senior", "junior", "principal", "chief", "trainee", "graduate", "assistant"}
        for w in ws[:2]
    ):
        score += 1
    return score


def org_score(text: str) -> int:
    ws = words(text)
    if not ws:
        return 0
    score = 0
    if ws[-1] in ORG_SUFFIXES or ws[-1] in {"ltd", "plc", "inc", "llc", "pvt"}:
        score += 3
    elif any(w in ORG_SUFFIXES for w in ws):
        score += 1
    if ws[0] in {"university", "bank", "ministry", "department"} and "of" in ws:
        score += 3
    if "&" in text:
        score += 1
    return score


def employment_type_of(text: str) -> str | None:
    for pattern, kind in EMPLOYMENT_TYPE_CUES:
        if pattern.search(text):
            return kind
    return None


@dataclass(slots=True)
class Segment:
    text: str
    start: int  # absolute
    end: int


_ORG_TAILS: Final = frozenset(
    {"inc", "inc.", "ltd", "ltd.", "llc", "plc", "co", "co.", "pvt ltd", "limited", "llp"}
)
_LABEL_LINE_RE: Final = re.compile(r"^[A-Za-z][\w &/-]{0,30}:\s*\S")


def _split_commas(seg: Segment) -> list[Segment]:
    if ", " not in seg.text:
        return [seg]
    parts: list[Segment] = []
    pos = 0
    for m in re.finditer(r",\s+", seg.text):
        parts.append(Segment(seg.text[pos : m.start()], seg.start + pos, seg.start + m.start()))
        pos = m.end()
    parts.append(Segment(seg.text[pos:], seg.start + pos, seg.end))
    merged: list[Segment] = []
    for part in parts:
        prev = merged[-1] if merged else None
        low = part.text.strip().casefold()
        if prev is not None and (
            low in _ORG_TAILS
            or (is_location(part.text) and is_location(prev.text) and low not in WORK_MODES)
        ):
            merged[-1] = Segment(
                seg.text[prev.start - seg.start : part.end - seg.start], prev.start, part.end
            )
        else:
            merged.append(part)
    return merged


def _strip_field(raw: str) -> str:
    """Strip separators and *unbalanced* brackets; keep "Name (ABC)" intact."""
    s = raw.strip(" ,;:[]")
    while s:
        if s.endswith(")") and s.count(")") > s.count("("):
            s = s[:-1].rstrip(" ,;:[]")
        elif s.endswith(("(", "[")):
            s = s[:-1].rstrip(" ,;:[]")  # "Ltd (" left by a removed "(2021 – 2023)"
        elif s.startswith(("(", ")")) and s.count("(") != s.count(")"):
            s = s[1:].lstrip(" ,;:[]")
        elif s.startswith("(") and s.endswith(")") and s.count("(") == 1:
            s = s[1:-1].strip(" ,;:[]")  # a whole field in brackets: "(Remote)"
        else:
            break
    return s


def split_fields(
    line: Line,
    remove: list[tuple[int, int]],
    separators: re.Pattern[str] | None = None,
    commas: bool = True,
) -> list[Segment]:
    """Split a header line into field segments, skipping ``remove`` spans (dates)."""
    text = line.text
    base = line.start
    chars = list(text)
    for a, b in remove:
        for k in range(max(a - base, 0), min(b - base, len(chars))):
            chars[k] = "\x00"
    masked = "".join(chars)
    if line.has_bullet:
        start_at = line.bullet_offset
        masked = " " * start_at + masked[start_at:]
    pieces: list[Segment] = []
    pos = 0
    for m in (separators or SEPARATOR_RE).finditer(masked):
        pieces.append(Segment(masked[pos : m.start()], base + pos, base + m.start()))
        pos = m.end()
    pieces.append(Segment(masked[pos:], base + pos, base + len(masked)))
    out: list[Segment] = []
    for seg in pieces:
        # Split out "\x00" holes (removed dates) and parentheses.
        for chunk in re.finditer(r"[^\x00]+", seg.text):
            raw = chunk.group()
            s = seg.start + chunk.start()
            stripped = _strip_field(raw)
            if not stripped or not any(c.isalnum() for c in stripped):
                continue
            lead = raw.find(stripped)
            piece = Segment(stripped, s + lead, s + lead + len(stripped))
            out += _split_commas(piece) if commas else [piece]
    return [Segment(_strip_field(p.text), p.start, p.end) for p in out if _strip_field(p.text)]


@dataclass(slots=True)
class Entry:
    header: list[Line] = field(default_factory=list)
    body: list[Line] = field(default_factory=list)

    @property
    def start(self) -> int:
        return (self.header or self.body)[0].start

    @property
    def end(self) -> int:
        return (self.body or self.header)[-1].end

    @property
    def lines(self) -> list[Line]:
        return [*self.header, *self.body]


_CONTACT_LINE_RE: Final = re.compile(
    r"@|https?://|www\.|\+\d[\d ()-]{7,}\d|\b0\d{2}[ -]?\d{3}[ -]?\d{4}\b"
)
_ABBREV_ENDINGS: Final = frozenset(
    {"co.", "ltd.", "inc.", "corp.", "pvt.", "plc.", "llc.", "bros.", "intl.", "dept."}
)


def _is_body(line: Line) -> bool:
    text = line.content
    if line.has_bullet or _LABEL_LINE_RE.match(text):
        return True
    # Count words with letters only: separators ("|", "–") and numbers are not prose.
    n = sum(1 for w in text.split() if any(ch.isalpha() for ch in w))
    dated = bool(find_dates(text))
    if n >= 16 or (n >= 12 and not dated):
        return True
    if not text.endswith(".") or dated or n < 6:
        return False
    last = text.rsplit(None, 1)[-1].casefold()
    # "Meridian Data Co." / "Example Pvt. Ltd." end with an abbreviation, not a sentence.
    return last not in _ABBREV_ENDINGS and not (title_score(text) >= 3 and n <= 10)


def has_header_signal(line: Line) -> bool:
    text = line.content
    return bool(
        find_dates(text) or title_score(text) >= 3 or org_score(text) >= 3 or is_location(text)
    )


def _next_job(header: list[Line], line: Line, following: Line | None) -> bool:
    """Title, dates, title, dates: ``line`` begins another job although no duties came between.

    ``Employer, title, dates`` and a line below the dates (a place, an employer) stay together.
    """

    def dated(ln: Line) -> bool:
        return any(m.is_range or m.range.is_current for m in find_dates(ln.text))

    return (
        not dated(header[0])
        and dated(header[-1])
        and not dated(line)
        and following is not None
        and not _is_body(following)
        and dated(following)
        and title_score(line.text) >= 1
        and title_score(following.text) < 1
    )


def group_entries(lines: list[Line], *, repeats: bool = False) -> list[Entry]:
    """Group lines into header + body entries. ``repeats``: also split jobs without duties."""
    entries: list[Entry] = []
    cur: Entry | None = None
    prev_end: int | None = None
    for n, line in enumerate(lines):
        # blank lines are not in ``lines``: detect them from the offsets
        gap = prev_end is not None and line.start - prev_end > 1
        prev_end = line.end
        body = _is_body(line)
        if body:
            if cur is None:
                cur = Entry()
                entries.append(cur)
            cur.body.append(line)
            continue
        dated = any(m.is_range or m.range.is_current for m in find_dates(line.text))
        starts_new = (
            cur is None
            # a blank-line gap ends a contact block (name, e-mail, phone) that would
            # otherwise merge into the first job of a headless CV. Document paragraphs
            # always look "gapped", so a gap alone never splits a job header.
            or (gap and any(_CONTACT_LINE_RE.search(h.text) for h in cur.header))
            or bool(cur.body)
            or len(cur.header) >= 3
            or (
                repeats
                and _next_job(cur.header, line, lines[n + 1] if n + 1 < len(lines) else None)
            )
            or (
                dated
                and any(
                    any(m.is_range or m.range.is_current for m in find_dates(h.text))
                    for h in cur.header
                )
                and title_score(line.text) >= 1
            )
        )
        if starts_new:
            cur = Entry()
            entries.append(cur)
        if cur is None:  # unreachable: set just above
            continue
        cur.header.append(line)
    return entries


def date_matches(lines: list[Line]) -> list[DateMatch]:
    out: list[DateMatch] = []
    for line in lines:
        out += find_dates(line.text, line.start)
    return out


def parentheticals(text: str) -> list[str]:
    return [m.group(1).strip() for m in _PAREN_RE.finditer(text)]
