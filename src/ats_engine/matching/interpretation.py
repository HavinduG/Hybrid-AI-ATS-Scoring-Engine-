"""Evidence interpretation (matching policy 1.3.0 and later).

Extraction decides *where* a mention is (a job, a summary, a skills list) and whether its
sentence denies it. This module reads the sentence of each piece of evidence once more to say
*what the candidate did* with the named thing: used it, helped with it, is learning it, only
received its output, named it as the setting of the work, or ruled it out. The confirmation
guard turns the readings into decisions (``ConfirmationGuard``, rules MAT-IN-001 to MAT-IN-009).

Deterministic word classes and patterns only; no model. A sentence this module does not
understand is ``OWN_STATEMENT``: it never strengthens a decision by itself.
"""

from __future__ import annotations

import re
from collections.abc import Collection, Mapping
from typing import Final

from ats_engine.domain.cv import SkillContext
from ats_engine.domain.matching import EvidenceReading
from ats_engine.extraction.statements import _ABLE, _EXPOSURE, _PRACTICE, _set

R = EvidenceReading
_C = SkillContext

# Verbs of _PRACTICE that do not describe doing something with the thing.
_NOT_DOING: Final = _set(
    "know knows knew known have has had having claim claims claimed list lists listed include "
    "includes included involve involves involved need needs needed require requires required "
    "offer offers offered show shows showed prove proves proved learn learns learned learning "
    "study studies studied studying encounter encountered explore explored exploring try tried "
    "touch touched demonstrate demonstrated say said state stated speak spoke plan planned "
    "planning master mastered been gone seen got get look looked looking"
)
_DOING: Final = (_PRACTICE - _NOT_DOING) | _set(
    "script scripted scripting kept keep keeps rebuilt rewrote shipped migrated moved delivered "
    "processed reconciled audited filed booked invoiced sold negotiated coded tested debugged"
)
# Openers that do not mean the candidate did the work, whatever their tense.
_NOT_OWN: Final = (
    _EXPOSURE
    | _ABLE
    | _set(
        "received receive receives receiving viewed watched observed shadowed witnessed "
        "consulted attended interested based employed exposed introduced involved supported "
        "assisted helped contributed experienced skilled trained certified qualified "
        "specialised specialized focused passionate dedicated motivated excited"
    )
)
_CONSUME: Final = _set(
    "received receive receives receiving read viewed watched observed shadowed witnessed saw "
    "heard consulted got"
)
_OVERSIGHT: Final = _CONSUME | _set(
    "reviewed review reviews reviewing checked approved signed audited analysed analyzed "
    "distributed circulated presented forwarded summarised summarized interpreted used"
)
_RECEIVER: Final = _set(
    "sent given copied cc'd shown provided forwarded emailed handed passed briefed told "
    "informed updated notified"
)
_MANAGER: Final = _set(
    "managed supervised line-managed oversaw led directed coordinated headed ran"
)
_EVENT_RE: Final = re.compile(
    r"\b(?:demos?|demonstrations?|webinars?|talks?|presentations?|conferences?|meetups?|"
    r"briefings?|showcases?|launch events?|lunch and learns?)\b"
)
_COURSE_RE: Final = re.compile(
    r"\b(?:tutorials?|courses?|training|workshops?|bootcamps?|modules?|classes|lessons|"
    r"e-?learning|mooc|programme in|program in)\b"
)
_FINISHED_RE: Final = re.compile(
    r"^(?:successfully )?(?:completed|finished|took|undertook|followed|passed|did|attended|"
    r"enrolled on|worked through)\b"
)
_LEARNING_RE: Final = re.compile(
    r"\b(?:(?:currently|now|still) )?(?:learning|studying|exploring|teaching myself|"
    r"self[- ]teaching|"
    r"self[- ]taught in|experimenting with|getting (?:started|to grips) with|picking up|"
    r"familiari[sz]ing myself with|working through|preparing for|revising for|"
    r"(?:am|is) (?:new|still new) to)\b"
)
_PLANNED_RE: Final = re.compile(
    r"\b(?:plan(?:ned|ning|s)?|intend(?:ed|ing|s)?|hope|hoping|aim(?:ing|s)?|would (?:like|love)|"
    r"want(?:ing|s)?|keen|eager|looking|next step is|goal is) to (?:learn|study|obtain|take|get|"
    r"gain|pursue|start|explore|begin|sit|earn|achieve|try|pick up|move into)\b"
)
_PLANNED_CERT_RE: Final = re.compile(
    r"\b(?:planned|planning|plan to|intend|booked|scheduled|registered for|will (?:take|sit)|"
    r"to be taken|due (?:in|to be taken))\b"
)
_DONE_CERT_RE: Final = re.compile(r"\b(?:passed|awarded|achieved|obtained|earned)\b")
_DENIED_BEFORE_RE: Final = re.compile(
    r"(?:\bstops? short of|\bdoes(?:n't| not) (?:extend|stretch|reach) to|\brather than|"
    r"\binstead of|\bas opposed to|\bnever got (?:round|around) to(?: \w+ing)?|"
    r"\bhave yet to(?: \w+)?|\bhas yet to(?: \w+)?)\s*$"
)
_DENIED_AFTER_RE: Final = re.compile(
    r"^\W*(?:is|are|was|remains|would be)\s+(?:\w+\s+){0,2}?(?:new territory|uncharted"
    r"(?: territory)?|unfamiliar territory|a closed book|a blank|terra incognita)\b"
    r"|^\W*i would (?:have|need) to ask\b"
    r"|^\W*(?:\w+,\s*)?(?:is|are|was|remains) (?:not|never|still not) (?:something|an area|a tool|"
    r"one|a skill)\b"
)
_ASK_RE: Final = re.compile(r"\bfor \S+$")  # "for Tableau I would have to ask a colleague"
_ENVIRONMENT_RE: Final = re.compile(
    r"^\W*(?:[\w-]+\s+){0,2}?(?:environments?|ecosystems?|estates?|landscapes?|settings?|"
    r"shops?|houses?|-based (?:environment|company|organisation|organization))\b"
)
_ENV_OPENER_RE: Final = re.compile(
    r"^(?:worked|work|working|employed|based|operated|operating)\s+(?:in|within|inside|on)\b"
)
_NEAR_RE: Final = re.compile(
    r"\b(?:shared (?:an |a )?(?:office|desk|floor|room)s? with|sat (?:next to|near|with)|"
    r"worked (?:next to|near|beside|in the same (?:office|building|team) as)|"
    r"located (?:next to|near))\b"
)
_GENERATED_BEFORE_RE: Final = re.compile(
    r"\b(?:generated|produced|prepared|created|built|written|sent|provided|supplied|compiled|"
    r"exported|output|run|maintained|developed|managed|operated|owned|delivered) "
    r"(?:by|from|in|with|using|through|out of)(?:\s+[\w&'-]+){0,3}\s*$"
)
_PREPARED_AFTER_RE: Final = re.compile(
    r"^\W*(?:[\w-]+\s+){0,2}?(?:prepared|produced|generated|created|written|built|done|"
    r"processed|run|completed|submitted|developed|drafted) by (?!me\b|myself\b)"
)
_ORG_AFTER_RE: Final = re.compile(
    r"^\W*(?:development |engineering |support |delivery |implementation )?(?:teams?|vendors?|"
    r"suppliers?|companies|company|clients?|customers?|agency|agencies|consultancy|consultancies|"
    r"partners?|department|developers|engineers|specialists|contractors|community|squad|"
    r"practice team|house)\b"
)
_ASSIST_RE: Final = re.compile(
    r"^(?:assisted|assisting|assist|helped|helping|help|contributed|contributing|supported|"
    r"supporting) (?:(?:the |a |our |senior |lead )?(?:[\w-]+ ){0,3}?(?:with|in|on|to)\b|"
    r"(?:with|in|on|to)\b|(?:the|a|an|our|my|senior|junior)\b)"
)
_MY_WORK_RE: Final = re.compile(
    r"\bmy (?:[\w-]+ ){0,2}(?:work|role|job|day|time|career|projects?) "
    r"(?:was|is|has been|were|are) (?:\w+ ){0,2}?(?:on|in|with|using|around|built on)\s*$"
)
_PRONOUN_RE: Final = re.compile(r"\b(?:i|we)\s+(?:also |then |now |personally |\w+ly )?(\w+)")
_SPLIT_RE: Final = re.compile(
    r"[;:]|,\s|\s[\u2013\u2014-]\s|\b(?:but|while|whereas|although|though|however|yet)\b"
)
_SEGMENT_MARKS: Final = ",;|•·/\n"


def _sentence(text: str, start: int, end: int) -> tuple[str, int]:
    """The sentence (or list line) around ``text[start:end]`` and the offset of ``start`` in it."""
    a = max(text.rfind(c, 0, start) for c in ".\n;!?•") + 1
    stops = [i for c in ".\n!?" if (i := text.find(c, end)) >= 0]
    b = min(stops) if stops else len(text)
    return text[a:b].casefold(), start - a


def _before(sentence: str, pos: int) -> str:
    """Words before ``pos`` inside its clause."""
    a = 0
    for m in _SPLIT_RE.finditer(sentence):  # stops at ``pos``: a list line can be very long
        if m.end() > pos:
            break
        a = m.end()
    return sentence[a:pos].strip(" \t-*•\u2013\u2014")


def _opener(before: str) -> str:
    words = [w for w in re.findall(r"[a-z][a-z'-]*", before) if not w.endswith("ly")]
    while words and words[0] in {"i", "we", "also", "then", "and", "have", "had", "has"}:
        words.pop(0)
    if len(words) > 1 and words[0] in {"was", "were", "am", "been", "being", "get", "got"}:
        # The candidate as receiver: "was sent", "was copied on", "got forwarded".
        return "received" if words[1] in _RECEIVER else words[1]
    return words[0] if words else ""


def read_evidence(  # noqa: PLR0911, PLR0912 - one return per reading, checked in order
    text: str, start: int, end: int, context: str | None
) -> tuple[EvidenceReading, str | None]:
    """How the sentence around ``text[start:end]`` relates the candidate to the named thing."""
    sentence, pos = _sentence(text, start, end)
    named_end = pos + (end - start)
    before = _before(sentence, pos)
    after = sentence[named_end:]
    if context == _C.SKILL_LIST.value:
        # Only a note attached to this entry counts: "Go (learning)", "learning Go"; list lines
        # joined by the parser must not lend one entry the note of another.
        note = re.match(r"\s*[(\-\u2013:]\s*([^)\n,;]*)", after)
        lead = _segment(sentence, pos, named_end)[: pos - max(0, sentence.rfind(",", 0, pos) + 1)]
        cue = (note.group(1) if note else "") + " | " + lead[-30:]
        if re.search(r"\b(?:planned|planning)\b", cue):
            return R.PLANNED, "planned"
        if re.search(r"\b(?:learning|in progress|studying)\b", cue):
            return R.LEARNING, "learning"
        return R.LISTED, None
    whole = sentence.strip(" \t-*•\u2013\u2014")
    # 1. Ruled out without a negator: "stops short of X", "AWS rather than X", "X is new territory".
    m = _DENIED_BEFORE_RE.search(before) or _DENIED_AFTER_RE.search(after)
    if m or (_ASK_RE.search(before) and re.search(r"\bwould (?:have|need) to ask\b", after)):
        return R.DENIED, (m.group().strip() if m else "would have to ask")
    # 2. Intention only.
    m = _PLANNED_RE.search(before)
    if m:
        return R.PLANNED, m.group()
    # 3. Learning, and courses or tutorials completed.
    m = _LEARNING_RE.search(before)
    if m:
        return R.LEARNING, m.group().strip()
    opener = _opener(before) or _opener(whole)
    if _FINISHED_RE.match(whole) and _COURSE_RE.search(whole) and not _EVENT_RE.search(whole):
        return R.TRAINING, _COURSE_RE.search(whole).group()  # type: ignore[union-attr]
    # 4. Passive contact: received, watched, reviewed what others produced, sat near them.
    if opener in _CONSUME or (opener == "attended" and _EVENT_RE.search(whole)):
        return R.PASSIVE_EXPOSURE, opener
    if opener in _OVERSIGHT and (
        _GENERATED_BEFORE_RE.search(before) or _PREPARED_AFTER_RE.search(after)
    ):
        return R.PASSIVE_EXPOSURE, f"{opener} others' output"
    m = _NEAR_RE.search(before)
    if m:
        return R.PASSIVE_EXPOSURE, m.group()
    if opener in _MANAGER and re.search(r"\b(?:who|that)\s+\S+", before):
        return R.OTHERS_WORK, f"{opener} people who did it"
    # 5. Somebody else's: "a Java vendor", "the Kubernetes team".
    if _ORG_AFTER_RE.match(after) and opener not in _DOING - {"managed", "led", "supervised"}:
        return R.OTHERS_WORK, _ORG_AFTER_RE.match(after).group().strip()  # type: ignore[union-attr]
    # 6. Only the setting of the work.
    if _ENV_OPENER_RE.match(before.lstrip("i ").lstrip()) and _ENVIRONMENT_RE.match(after):
        return R.ENVIRONMENT, _ENVIRONMENT_RE.match(after).group().strip()  # type: ignore[union-attr]
    # 7. Helped with somebody else's activity.
    m = _ASSIST_RE.match(before)
    if m:
        return R.ASSISTED, m.group().strip()
    # 8. The candidate did it.
    pronoun = next((p.group(1) for p in _PRONOUN_RE.finditer(before) if p.group(1) in _DOING), None)
    if pronoun or _MY_WORK_RE.search(before):
        return R.OWN_PRACTICE, pronoun or "my work"
    if (
        opener
        and opener not in _NOT_OWN
        and (opener in _DOING or (opener.endswith("ed") and len(opener) > 4))
    ):
        return R.OWN_PRACTICE, opener
    return R.OWN_STATEMENT, None


def _segment(sentence: str, pos: int, end: int) -> str:
    a = max(sentence.rfind(c, 0, pos) for c in _SEGMENT_MARKS) + 1
    stops = [i for c in _SEGMENT_MARKS if (i := sentence.find(c, end)) >= 0]
    return sentence[a : min(stops, default=len(sentence))]


def _levels_in(text: str, levels: Mapping[str, int]) -> set[int]:
    return {
        lvl
        for word, lvl in levels.items()
        if re.search(rf"(?<![\w-]){re.escape(word)}(?![\w-])", text)
    }


def stated_level(text: str, start: int, end: int, levels: Mapping[str, int]) -> int | None:
    """The proficiency the CV states for the named thing, in its own list entry or clause."""
    sentence, pos = _sentence(text, start, end)
    found = _levels_in(_segment(sentence, pos, pos + (end - start)), levels)
    return max(found) if found else None


def required_level(
    clause: str, levels: Mapping[str, int], cv_only: Collection[str] = ()
) -> int | None:
    """The proficiency a requirement asks for; None when it names none or several."""
    found = _levels_in(clause.casefold(), {w: n for w, n in levels.items() if w not in cv_only})
    return found.pop() if len(found) == 1 else None


_LAPSED_RE: Final = re.compile(
    r"\b(?:lapsed|expired|no longer (?:valid|current|held|active)|out of date|not renewed|"
    r"(?:was|were) valid until)\b"
)


def lapsed_credential(text: str) -> bool:
    return bool(_LAPSED_RE.search(text.casefold()))


def planned_credential(text: str) -> bool:
    low = text.casefold()
    return bool(_PLANNED_CERT_RE.search(low)) and not _DONE_CERT_RE.search(low)
