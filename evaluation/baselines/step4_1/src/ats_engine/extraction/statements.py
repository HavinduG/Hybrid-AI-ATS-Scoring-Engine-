"""What a sentence says about a name it mentions: claimed, denied, planned, someone else's.

``read`` works on the tokens of one sentence. It looks for a negator, then for what the negator
governs: the name itself ("no Docker"), a knowing noun ("no experience of working with Docker")
or a verb of practice ("never deployed applications using AWS"). A negated mishap ("never missed
a release", "no issues") and a double negative ("never released without Docker") are not denials.
A negated verb the lexicon does not know gives ``UNCERTAIN``, never a confirmed skill.

The word lists are word classes, not sentences. Used for skills while extracting a CV, and by the
matching safeguards for any piece of evidence, whatever found it.
"""

from __future__ import annotations

import re
from collections.abc import Collection, Sequence
from typing import Final, NamedTuple

from ats_engine.domain.cv import MentionQualifier, SkillContext
from ats_engine.extraction.text import tokenize

Q, C = MentionQualifier, SkillContext


class Reading(NamedTuple):
    """``context`` is None when the sentence does not change the meaning of the section."""

    context: SkillContext | None
    qualifier: MentionQualifier | None
    start: int  # token range of the cue
    end: int


def _set(words: str) -> frozenset[str]:
    return frozenset(words.split())


def _verbs(stems: str, irregular: str = "") -> frozenset[str]:
    """Regular verb forms: "deploy" -> deploy, deploys, deployed, deploying."""
    out = set(irregular.split())
    for v in stems.split():
        base = v[:-1] if v.endswith("e") else v
        y = v[:-1] + "i" if v.endswith("y") and v[-2] not in "aeiou" else None
        out |= {v, v + "s", base + "ing", (y or base) + "ed"}
        if y:
            out.add(y + "es")
        if re.fullmatch(r".*[^aeiou][aeiou][bgmnpt]", v):  # plan -> planned
            out |= {v + v[-1] + "ed", v + v[-1] + "ing"}
    return frozenset(out)


# Verbs that mean working with something.
_PRACTICE: Final = _verbs(
    "use work deploy develop design create configure administer program code manage maintain operate "
    "implement handle apply touch try learn study practise practice perform install host automate "
    "support test integrate migrate model train teach produce publish release launch prepare process "
    "analyse analyze document script query provision orchestrate customise customize own supervise "
    "encounter explore master demonstrate show prove claim offer list include involve need require "
    "complete attempt deliver conduct carry organise organize plan edit draft engineer construct "
    "extend cover assemble draw say state speak oversee play ship set",
    "used built build builds building written wrote write writes writing made make makes making run "
    "ran runs running led lead leads leading taught spoken spoke done do does doing did known know "
    "knows knew had have has having gone seen got get been held hold holds holding taken took shipped "
    "set setting looked look looking drawn drew driven drove dealt deal",
)
# Not doing one of these is good news: the sentence is not a denial of the skill.
_MISHAP: Final = _verbs(
    "miss fail cause exceed drop breach delay crash compromise stop hesitate mind doubt regret "
    "struggle disappoint interrupt corrupt damage violate abandon suffer overlook skip complain "
    "refuse stall degrade tire ignore neglect",
    "lost lose loses losing broke broken break breaks breaking forgot forgotten forget fell fallen "
    "quit afraid shy late behind",
) | _set(
    "issue issues problem problems trouble difficulty difficulties error errors failure failures "
    "incident incidents outage outages downtime delay delays loss complaints complaint defects "
    "defect doubt hesitation fear interruption interruptions bugs stranger mistakes mistake"
)
_KNOWING: Final = _set(
    "experience knowledge exposure familiarity understanding background expertise proficiency "
    "proficiencies skill skills training use usage involvement qualification qualifications "
    "competence competency grasp command awareness practice work working contact history dealings "
    "certification certifications certificate certificates licence license"
)
_CREDENTIAL: Final = _set(
    "training certification certifications certificate certificates licence license qualification "
    "qualifications accreditation"
)
_CHANCE: Final = _set("opportunity chance need occasion reason access time call cause")
# Adjectives that claim ability ("not experienced in", "not comfortable with").
_ABLE: Final = _set(
    "experienced proficient skilled familiar comfortable confident able capable competent fluent "
    "trained exposed introduced versed qualified certified expert conversant acquainted knowledgeable strong good sure"
)
_UNABLE: Final = _set(
    "unfamiliar inexperienced untrained unskilled unqualified unable incapable unacquainted "
    "uncertified ignorant"
)
_MODIFIERS: Final = _set(
    "a an the any my our much such - yet ever have had has got possess am are is was were be been "
    "being do did does can could would will to of in hands on hands-on prior previous practical "
    "professional professionally commercial commercially production industry industrial real actual "
    "actually direct directly formal formally relevant technical first-hand firsthand personal "
    "personally real-world real-life world life job paid advanced expert in-depth depth deep detailed "
    "extensive significant substantial solid strong specific significant single particular true proper "
    "properly really fully truly even currently presently recent recently great meaningful whatsoever "
    "especially very particularly so also either still own independent independently"
)
_DETERMINERS: Final = _set("no zero nil neither nor none")
_NEGATIVE: Final = _DETERMINERS | _set("not never without cannot") | _UNABLE
_LIST: Final = _set(", / & and or nor either both")
_PRONOUN: Final = _set("i we he she they you i've i'm i'd")
_PREPOSITION: Final = _set("with in on using of for to at via through by about around from")
# Nouns that may follow a tool's name and still mean the tool ("no Python code").
_HEAD: Final = _KNOWING | _set(
    "code programming development projects project applications application administration scripting "
    "coding engineering role roles developer engineer specialist expert user programmer administrator"
)
_BREAK: Final = _set(
    "but however while whereas although though because when before after until where unless instead"
)
_CONFIDENT: Final = _ABLE | _set("solid excellent extensive advanced accomplished adept")
_PEOPLE: Final = _set(
    "team teams colleague colleagues coworker coworkers developers engineers company employer client "
    "clients customer customers department departments vendor vendors supplier suppliers agency "
    "agencies contractor contractors consultant consultants office offices bureau partner partners "
    "organisation organization someone others staff group analysts designers administrators "
    "specialists squad provider firm business manager sister brother friend people"
)
_WITH_PEOPLE: Final = _verbs(
    "collaborate liaise coordinate partner recruit interview support manage brief assist train advertise",
    "hired hire hiring led advert adverts vacancy vacancies alongside supervised sourced",
)
_COLLECTIVE: Final = _set("team staff people group")
# After a collective noun only clear verbs count: "team lead", "staff support" are nouns.
_PLAIN_VERB: Final = _set("use know run build write own maintain operate handle manage")
_ENABLE: Final = _verbs("help enable encourage train assist allow", "taught teach teaching let")
_INTENT: Final = _set(
    "plan plans planning hope hopes hoping intend intends intending aim aims aiming want wants "
    "wanting wish looking keen eager interested aspire aspiring goal ambition ready willing"
)
_ACQUIRE: Final = _set(
    "learn learning obtain obtaining get getting gain gaining take taking study studying earn earning "
    "complete completing move moving start starting explore exploring pursue pursuing become becoming "
    "acquire acquiring begin beginning train training retrain pick expand grow"
)
_PAST: Final = _set("previously formerly once historically")
_HALF: Final = _set("rarely seldom barely hardly scarcely occasionally briefly")

_EXCLUDED_RE: Final = re.compile(
    r"\b(?:except(?: for)?|excepting|excluding|apart from|aside from|other than|bar|barring)$"
)
_INSTEAD_RE: Final = re.compile(r"\b(?:rather than|instead of|as opposed to|in place of)$")
_NOT_REALLY_RE: Final = re.compile(
    r"^(?:not (?:only|just|merely|simply|solely|limited|least|least because|to mention|afraid|to worry|new to)"
    r"|no (?:longer|stranger|doubt|matter|more than|less than|fewer than|wonder|sooner)"
    r"|none the less|never ending)\b"
)
_STALE_RE: Final = re.compile(
    r"\b(?:since(?: \d{4}| then)?|any ?more|recently|lately|of late|for (?:\w+ ){0,2}(?:years?|months?)"
    r"|in (?:\w+ )?(?:years|months)|in (?:the )?(?:last|past|recent) (?:\w+ )?(?:years?|months?))\b"
)
_NOW_RE: Final = re.compile(r"\b(?:currently|presently|at present|at the moment|right now)\b")
_USED_TO_RE: Final = re.compile(r"\b(?:used to|in the past|no longer|not any ?more)\b")
_UNTIL_RE: Final = re.compile(
    r"\b(?:until|till|up to|before) (?:\w+ )?(?:19|20)\d\d\b|\bnot since\b"
)
_PERSONAL_RE: Final = re.compile(
    r"\b(?:personal|hobby|home|side|private|spare[- ]time) (?:\w+ )?(?:projects?|applications?|apps?|"
    r"websites?|sites?|use|lab|server|network|scripts?)\b|\b(?:at home|in my (?:spare|free) time)\b"
)
_COURSE_RE: Final = re.compile(
    r"\b(?:enrolled|enrolling|registered|signed up|taking|attending|doing|following|halfway through|"
    r"currently (?:on|completing))\b[^.;,]*\b(?:course|class|classes|module|bootcamp|programme|program|"
    r"training|certificate|certification|lessons|tutorial)\b"
)
_STUDIED_RE: Final = re.compile(
    r"^studied$|\b(?:university|college|school|degree|lectures|semester)\b"
)
_SCOPES: Final = (
    (Q.PRODUCTION_DENIED, re.compile(r"\b(?:production|live (?:system|environment)s?)\b")),
    (
        Q.PROFESSIONAL_DENIED,
        re.compile(
            r"\b(?:professional(?:ly)?|commercial(?:ly)?|industry|industrial|paid|at work|"
            r"in (?:a|any|the) (?:job|workplace|work setting)|workplace|on the job|for (?:a )?clients?)\b"
        ),
    ),
    (
        Q.ADVANCED_DENIED,
        re.compile(
            r"\b(?:advanced|expert|in[- ]depth|in - depth|deep|extensive|significant|substantial|"
            r"detailed|much|great)\b"
        ),
    ),
)
# After the name, up to the end of its clause: "Kafka is something I have not touched".
_DENIED_AFTER_RE: Final = re.compile(
    r"^(?:,? ?(?:is|are|was|were|remains|has been|have been)? ?(?:still )?(?:all |both |the only )?(?:something|one|a \w+|tools?|"
    r"areas?|skills?|things?)? ?(?:that|which)? ?)"
    r"(?P<i>(?:i|we) (?:personally |simply |just )?)?(?P<n>(?:have|has|had|do|did|does|can|could|would|"
    r"am|was|is|are) )?(?:not|never|\w+n't|cannot|have yet to|has yet to|yet to|lack)"
    r"(?P<rest>(?: [^ ]+)*)$"
)
# "Regarding Kubernetes, I have no experience".
_TOPIC_RE: Final = re.compile(
    r"^(?:regarding|as for|concerning|when it comes to|in terms of|with regard to|with|as regards|about)"
    r"(?: \w+)?$"
)
_TOPIC_DENIED_RE: Final = re.compile(
    r"^,? ?(?:i|we) (?:have |had |am |do |did |can )?(?:no|not|never|zero|cannot|lack|\w+n't)\b"
)
# "Have used Docker, though never commercially": a positive statement with a limit.
_LIMIT_AFTER_RE: Final = re.compile(
    r"\b(?:never|not|no) (?:yet )?(?P<s>commercially|professionally|(?:in|for|at) (?:a |any |the )?(?:\w+ )?"
    r"(?:production|job|work|workplace|clients?))\b"
)
_LITTLE_AFTER_RE: Final = re.compile(
    r"\b(?:briefly|a little|a bit|once or twice|occasionally|not (?:my |a |one of my )(?:strength|strong|"
    r"forte|main|primary)\w*)\b"
)
_WEAK_BEFORE_RE: Final = re.compile(
    r"\b(?:struggl\w+ (?:with|using|in)|avoid(?:ed|ing)?(?: using)?|weak (?:in|at|with))$"
)
_GOAL_RE: Final = re.compile(
    r"\b(?:goals?|ambitions?|aims?|next steps?|plans?)(?: is| are)? ?(?::|to\b)"
)
_AMONG: Final = _set(
    "part something one language tool technology skill area expertise among amongst within in"
)
_OUTSIDE_RE: Final = re.compile(
    r"^,? ?(?:is|are|was|were|falls?|lies?|sits?|remains?|would be)\b ?(?:\w+ ){0,2}?(?:outside|beyond|"
    r"unfamiliar|unknown|non - existent|nonexistent|nil|zero|new to me|foreign|missing|absent|a gap|an? (?:\w+ )?(?:gap|weakness|mystery|unknown))\b"
)
_LABEL_AFTER_RE: Final = re.compile(
    r"^[:\-–—(] ?(?:none|nil|n / a|zero|never|not (?:yet )?(?:used|applicable|known)|"
    r"no (?:prior |practical |professional |commercial |hands - on )?(?:experience|knowledge|exposure|use)|"
    r"no(?= ?$| [).,;|]))\b"
)
_NOT_ME_RE: Final = re.compile(
    r"\b(?:not|never) by me\b|\bnot (?:me|myself)\b|\bwithout my (?:involvement|input|help)\b"
    r"|\b(?:i|me) (?:was|am|have been|had been) (?:not|never)(?: \w+)? (?:involved|part|responsible)\b"
    r"|\bi (?:wasn't|haven't been)(?: \w+)? (?:involved|part|responsible)\b"
    r"|\bi (?:did not|didn't|do not|don't|have not|haven't|never did|was not|wasn't)(?: myself| personally)?"
    r"(?= ?$| ?[.,;])|\bi (?:had|have|played|took) no (?:part|role|involvement|hand|say)\b"
)
_I_DID_RE: Final = re.compile(
    r"\b(?:i|we) (?:also |then |personally |have |had )?(?!did not|was not|am not)(?:\w+ed|ran|built|led|"
    r"wrote|made|did)\b"
)


def _negator(word: str) -> bool:
    return (
        word in _NEGATIVE or word.endswith("n't") or word in {"lack", "lacks", "lacked", "lacking"}
    )


def _clause_start(low: Sequence[str], i: int, names: Collection[int]) -> int:
    """First token of the clause that contains token ``i``."""
    for k in range(i - 1, -1, -1):
        w = low[k]
        phrasal = w == "after" and k and low[k - 1].startswith("look")  # "looked after"
        if w in {".", ";", "!", "?", "•"} or (w in _BREAK and not phrasal):
            return k + 1
        nxt = low[k + 1] if k + 1 < i else ""
        starts = nxt in _PRONOUN or nxt in _CONFIDENT or (nxt in _PRACTICE and k + 1 not in names)
        if starts and w in {",", "and", "–", "—"} and k > 0:
            before = low[k - 1]
            # "never built and deployed": one verb group, not a new clause
            if before not in _PRACTICE or k - 1 in names:
                return k + 1
    return 0


def _clause_end(low: Sequence[str], j: int) -> int:
    for k in range(j, len(low)):
        if (
            low[k] in {".", ";", "!", "?"}
            or low[k] in _BREAK
            or (
                low[k] in {",", "–", "—", "and"}
                and k + 1 < len(low)
                and (low[k + 1] in _PRONOUN or low[k + 1] in _CONFIDENT or low[k + 1] in _BREAK)
            )
        ):
            return k
    return len(low)


def _scope(text: str, following: Sequence[str]) -> MentionQualifier:
    if any(w in _CREDENTIAL for w in (*text.split(), *following[:2])):
        return Q.CREDENTIAL_DENIED
    return next((q for q, rx in _SCOPES if rx.search(text)), Q.DENIED)


def _governs_name(low: Sequence[str], j: int, end: int) -> bool:
    """Is the name itself negated, not a noun it describes ("no Docker *issues*")?"""
    if j >= end:
        return True
    w = low[j]
    return (
        w in _HEAD
        or w in _PREPOSITION
        or w in _MODIFIERS
        or not w[:1].isalnum()
        or w in {"and", "or", "nor", "which", "that", "here", "there"}
    )


def _negated(low: Sequence[str], q: int, i: int, j: int, end: int, names: Collection[int]) -> str:
    """Verdict "denied", "affirmed" (harmless), "unknown" or "" for the negator at ``q``."""
    word = low[q]
    if word == "zero" and q and low[q - 1] == "to":
        return "affirmed"  # "reduced errors to zero"
    if _NOT_REALLY_RE.match(" ".join(low[q : q + 3])):
        return "affirmed"
    between = list(range(q + 1, i))
    while between and (between[-1] in names or low[between[-1]] in _LIST):
        between.pop()  # "no Docker, Ansible or X": the negator reaches the whole list
    inner = [low[k] for k in between]
    earlier = any(_negator(w) or w in {"nothing", "nobody"} for w in low[max(0, q - 12) : q])
    if word == "without":
        if earlier:
            return "affirmed"  # "never released without X"
        rest = [w for w in inner if w not in _MODIFIERS and w not in _PREPOSITION]
        if not rest:
            return "denied" if _governs_name(low, j, end) else ""
        if rest[0] in _MISHAP:
            return ""
        if rest[0] in _KNOWING or (rest[0] in _PRACTICE and len(rest) == 1):
            return "denied"
        return ""  # "without supervision using X"
    k = 0
    while k < len(inner) and inner[k] in _MODIFIERS:
        k += 1
    rest = inner[k:]
    if any(w in _MISHAP for w in (*rest, *low[j : min(end, j + 5)])):
        return "affirmed"
    if word == "none" and any(w in _PRACTICE for w in rest):
        return "denied"  # "none of my projects used X"
    if rest and rest[0] in {"point", "time", "stage"} and q and low[q - 1] == "at":
        return "denied" if any(w in _PRACTICE for w in rest) else ""
    if any(w in _PRONOUN for w in rest) and word in _DETERMINERS | {"without"}:
        return ""  # "with no prior experience I learned X"
    if "without" in rest:
        return "affirmed"
    if word in _UNABLE or word.startswith("lack"):
        return "denied"
    if not rest:
        # "no X", "not X", "not with X": but "zero using X" is not a denial
        if word in {"zero", "nil"} and any(w in _PREPOSITION for w in inner):
            return ""
        return "denied" if _governs_name(low, j, end) else ""
    if word in _DETERMINERS:
        if rest[0] in _KNOWING | _CHANCE or rest[0] in _PRACTICE:
            return "denied"
        # "no production Docker deployments" and the like: name inside the noun phrase
        return ""
    if rest[0] in _PRACTICE | _ABLE | _KNOWING | _CHANCE or rest[0] in _PREPOSITION:
        return "denied"
    if any(w in _HEAD for w in rest) and len(rest) <= 2:
        return "denied"  # "not a Java developer" reaches here as "not an expert"
    return "unknown"


def _others(low: Sequence[str], a: int, i: int, j: int, end: int) -> tuple[int, int] | None:
    """Token range showing that other people, not the candidate, do this."""
    window = low[a:i]
    if any(w in {"i", "i've", "we"} for w in window):
        return None
    for k in range(i - 1, a - 1, -1):
        if low[k] not in _PEOPLE or (k and low[k - 1] == "as"):
            continue
        between = low[k + 1 : i]
        head = [w for w in between if w not in {"who", "that", "which", "had", "have", "also"}]
        own = (
            k > a
            and any(w in _PRACTICE and w not in _WITH_PEOPLE for w in low[a:k])
            and not any(w in _WITH_PEOPLE or w == "where" for w in low[a:k])
        )
        # "our teams use X" is a clause; in "customer support executive" the second word is a noun.
        plural = low[k].endswith("s") or low[k] in _COLLECTIVE
        bare = bool(head) and f"{head[0]}s" in _PRACTICE
        finite = (
            bool(head)
            and head[0] in _PRACTICE
            and not head[0].endswith("ing")
            and (plural or not bare)
            and not (bare and low[k] in _COLLECTIVE and head[0] not in _PLAIN_VERB)
        ) or head[:1] in (["is"], ["was"], ["are"], ["were"])
        in_charge = " ".join(head).startswith(
            ("responsible for", "in charge of", "using", "working on", "working with", "running")
        )
        causative = any(w in _ENABLE for w in low[a:k])  # "helped clients use X"
        participle = in_charge and not head[0].startswith(("responsible", "in"))
        if participle and (own or "alongside" not in low[a:k]):
            break
        if (finite and not causative and (not own or "who" in between or "that" in between)) or (
            in_charge
        ):
            return k, i
        break
    # "an Angular development team", "recruited Java developers"
    k = j
    while k < end and (low[k] in _HEAD or low[k] in _LIST) and low[k] not in _PEOPLE:
        k += 1
    if k < end and low[k] in _PEOPLE and low[k] not in {"office", "offices"}:
        with_people = [m for m in range(a, i) if low[m] in _WITH_PEOPLE]
        if with_people:
            return with_people[-1], k + 1
        joined = " ".join(window)
        if re.search(r"\bwork(?:ed|ing)? (?:closely )?(?:with|alongside)\b", joined):
            return a, k + 1
    # "SAP was used by head office", "Payroll is handled by a bureau"
    after = " ".join(low[j:end])
    m = re.match(
        r"(?:\w+ )?(?:is|was|were|are|has been) (?:\w+ )?\w+(?:ed|un|lt|de) by (?!me\b|my\b)", after
    )
    if m or re.match(r"(?:is|was|were|are|has been) (?:\w+ )?outsourced\b", after):
        return i, min(end, j + 4)
    return None


def activity_denied(low: Sequence[str], i: int) -> int | None:
    """Position of a negator right before a phrase that contains its own verb
    ("never *managed a team*"), else None."""
    k = i - 1
    while k >= 0 and low[k] in _MODIFIERS:
        k -= 1
    if k < 0 or not _negator(low[k]) or _NOT_REALLY_RE.match(" ".join(low[k : k + 3])):
        return None
    return k


def denied_phrase(text: str, start: int, end: int) -> bool:
    """Does the line around ``text[start:end]`` deny that phrase?"""
    a = text.rfind("\n", 0, start) + 1
    b = text.find("\n", end)
    tokens = tokenize(text[a : b if b >= 0 else len(text)])
    low = [t.lower for t in tokens]
    i = next((k for k, t in enumerate(tokens) if t.end > start - a), len(tokens))
    j = next((k for k, t in enumerate(tokens) if t.start >= end - a), len(tokens))
    if i >= j:
        return False
    reading = read(low, i, j)
    return activity_denied(low, i) is not None or (
        reading is not None and reading.context is C.NEGATED
    )


def read(low: Sequence[str], i: int, j: int, names: Collection[int] = ()) -> Reading | None:
    """Interpret tokens ``low[i:j]`` (the name). ``names``: tokens of other known names."""
    a, end = _clause_start(low, i, names), _clause_end(low, j)
    clause_after = " ".join(low[j:end])
    before = " ".join(low[a:i])

    # 1. Said after the name.
    tail = j
    while tail < end and (tail in names or low[tail] in _LIST):
        tail += 1
    if tail < end and low[tail] in _HEAD and low[tail] not in _PRACTICE:
        tail += 1
    if any(_LABEL_AFTER_RE.match(" ".join(low[p : p + 7])) for p in (j, tail)):
        return Reading(C.NEGATED, _scope(" ".join(low[j : j + 6]), ()), j, min(len(low), j + 3))
    own = " ".join(w for w in low[tail:end] if w not in {",", "("})
    m = _DENIED_AFTER_RE.match(own)
    if m and not _NOT_REALLY_RE.match(own[m.end("n") if m.group("n") else 0 :].strip()):
        rest = [w for w in m.group("rest").split() if w not in _MODIFIERS]
        if any(w in _MISHAP for w in rest):
            return None
        subject = (
            m.group("i") or re.match(r",? ?(?:is|are|was|were|remains) ", own) or not m.group("n")
        )
        object_follows = (
            len(rest) > 1
            and rest[0] in _PRACTICE
            and rest[1] not in _PREPOSITION
            and not re.match(
                r"(?:before|yet|ever|myself|since|any|much|anymore|there|so)\b", rest[1]
            )
        )
        if (
            subject
            and not object_follows
            and (not rest or rest[0] in _PRACTICE | _ABLE | _KNOWING or rest[0] in _AMONG)
        ):
            if _STALE_RE.search(own):
                return Reading(None, Q.HISTORICAL, tail, end)
            return Reading(C.NEGATED, _scope(own, ()), tail, end)
    if _OUTSIDE_RE.match(own):
        return Reading(C.NEGATED, Q.DENIED, tail, end)
    if low[j - 1 : j] and _TOPIC_RE.match(before) and _TOPIC_DENIED_RE.match(" ".join(low[j:])):
        stop = min(len(low), j + 8)
        return Reading(C.NEGATED, _scope(" ".join(low[j:stop]), ()), j, stop)
    sentence_end = next((k for k in range(j, len(low)) if low[k] in {".", "!", "?"}), len(low))
    later = " ".join(low[j:sentence_end])
    said = _NOT_ME_RE.search(later)
    if (
        said
        and not re.search(r"\b(?:i|we)\b", before)
        and not _I_DID_RE.search(later[: said.start()])
    ):
        return Reading(C.NEGATED, Q.DENIED, j, sentence_end)

    # 2. Left out on purpose.
    lead = i
    while lead > a and (lead - 1 in names or low[lead - 1] in _LIST):
        lead -= 1
    ahead = " ".join(low[a:lead])
    m = _EXCLUDED_RE.search(ahead)
    if m and m.start() > 0:
        if any(_negator(w) for w in low[a:lead]):
            return None  # "nothing but", "no tool other than X"
        return Reading(C.NEGATED, Q.DENIED, lead - 1, i)
    if _INSTEAD_RE.search(ahead):
        return Reading(C.UNCERTAIN, None, max(a, lead - 2), i)

    # 3. A negator before the name.
    for q in range(i - 1, a - 1, -1):
        if q in names:
            continue
        if (
            low[q] not in _DETERMINERS
            and (
                "who" in low[max(a, q - 3) : q]
                or (any(w in _PEOPLE for w in low[max(a, q - 2) : q]) and "i" not in low[a:q])
            )
            and _negator(low[q])
        ):
            return Reading(C.THIRD_PARTY, None, max(a, q - 3), i)  # "users who do not know X"
        yet = low[q : q + 2] == ["yet", "to"] or (
            low[q] == "nothing" and low[q - 1 : q] in (["know"], ["knew"], ["done"], ["learned"])
        )
        if not yet and not _negator(low[q]) and low[q] != "lack":
            continue
        verdict = "denied" if yet else _negated(low, q, i, j, end, names)
        if verdict == "affirmed":
            break
        if not verdict or any(w in {"if", "whether"} for w in low[a:q]):
            continue
        around = " ".join(low[q:i]) + " | " + clause_after
        if verdict == "unknown":
            return Reading(C.UNCERTAIN, None, q, min(i, q + 3))
        if low[q] not in _DETERMINERS and low[q] != "without":
            if _STALE_RE.search(clause_after):
                return Reading(None, Q.HISTORICAL, q, i)
            if _NOW_RE.search(around):
                return Reading(C.UNCERTAIN, Q.NOT_CURRENT, q, i)
        return Reading(C.NEGATED, _scope(around, low[j:end]), q, i)

    # 4. Other people, plans, courses, limited or past use.
    theirs = _others(low, a, i, j, end)
    if theirs:
        return Reading(C.THIRD_PARTY, None, *theirs)
    m = _COURSE_RE.search(" ".join((*low[a:i], *low[j : min(end, j + 3)])))
    if m:
        return Reading(C.LEARNING, None, a, i)
    if _GOAL_RE.search(before):
        return Reading(C.LEARNING, Q.PLANNED, a, i)
    limit = _LIMIT_AFTER_RE.search(later)
    if limit:
        return Reading(C.UNCERTAIN, _scope(limit.group(), ()), j, sentence_end)
    if (
        _LITTLE_AFTER_RE.search(clause_after)
        or _WEAK_BEFORE_RE.search(ahead)
        or any(w in {"beginner", "novice", "newcomer"} for w in low[a:i])
    ):
        return Reading(C.UNCERTAIN, None, a, min(end, j + 4))
    for k in range(a, i):
        if low[k] in _INTENT:
            got = next((n for n in range(k + 1, min(i, k + 6)) if low[n] in _ACQUIRE), None)
            if got is not None:
                return Reading(C.LEARNING, Q.PLANNED, k, got + 1)
        if low[k] in _HALF:
            return Reading(C.UNCERTAIN, None, k, k + 1)
        if low[k] == "studied" and _STUDIED_RE.search(clause_after or "studied"):
            return Reading(C.EDUCATION, None, k, k + 1)
        if low[k] in _PAST:
            return Reading(None, Q.HISTORICAL, k, k + 1)
    if _USED_TO_RE.search(before) or _UNTIL_RE.search(" ".join(low[j:sentence_end])):
        return Reading(None, Q.HISTORICAL, a, i)
    if _PERSONAL_RE.search(before) or _PERSONAL_RE.search(clause_after):
        return Reading(None, Q.PERSONAL, a, i)
    return None
