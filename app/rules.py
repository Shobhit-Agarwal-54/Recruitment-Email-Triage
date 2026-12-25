"""Extractor A: keywords and patterns. No AI."""
import re
from email.utils import parseaddr

from app import deadlines
from app.importer import Email, latest_text
from app.schema import Item

# Checked from top to bottom. The first event with a matching sentence wins.
KEYWORDS = [
    ("withdrawn", r"\bhave to cancel|\b(?:is|are|been|be|was) cancell?ed|\bwithdraw(?:ing|n)?\b"
                  r"|(?:position|role|opening) (?:has been|is|was) (?:filled|closed)"
                  r"|not (?:be )?(?:moving|proceeding|going) (?:forward|ahead)|not (?:to )?(?:move|proceed|go) (?:forward|ahead)"
                  r"|no longer (?:moving|proceeding|available|hiring)|regret to inform"),
    ("reschedule", r"\breschedul|\bpostpone|\bnew (?:date|time|slot)\b"
                   r"|\b(?:interview|call|slot|meeting|round|time)\b.{0,30}\b(?:moved|pushed|shifted|changed) (?:from|to)\b"),
    ("interview_invite", r"\binvit(?:e|ing) you\b.{0,40}\b(?:interview|call|round|chat|discussion)"
                         r"|\b(?:like|love|glad|happy|pleased) to interview\b|\binterview you\b"
                         r"|\b(?:pick|choose|select|book) (?:a|an|your)\b.{0,15}\b(?:slot|time)\b"
                         r"|\bschedule (?:a|an|your)\b.{0,20}\b(?:interview|call)\b"
                         r"|\binterview (?:is|has been) (?:scheduled|confirmed|set|booked)\b"
                         r"|\b(?:scheduled|confirmed|booked) (?:a|an|your)\b.{0,15}\binterview\b"
                         r"|\bshortlisted\b.{0,60}\binterview\b"),
    ("action_needed", r"\b(?:please|kindly|could you|can you)\b.{0,20}\b(?:complete|submit|send|share|upload|fill|confirm"
                      r"|provide|sign|take|finish|return)\b|\b(?:complete|submit|finish|take) (?:the|your|this)\b"
                      r"|\baction (?:is )?(?:required|needed)\b"),
    ("receipt", r"\b(?:received|got) your (?:application|resume|cv)\b|\bapplication\b.{0,60}\b(?:received|submitted)\b"
                r"|\bthank(?:s| you) for (?:applying|your application)\b"),
]
KEYWORDS = [(event, re.compile(pattern, re.I)) for event, pattern in KEYWORDS]

ROLE = re.compile(
    r"\b(?:(?:[A-Z][\w+#&/-]*(?:\.\w+)*|iOS)\s+){1,4}(?:Intern|Internship|Engineer|Developer|Analyst|Designer|Scientist"
    r"|Associate|Consultant|Trainee|Administrator|Architect|Manager)\b(?:\s+Intern\b)?")
NOT_IN_ROLE = {"the", "a", "an", "your", "our", "for", "interview", "application", "re", "hi", "hello", "dear", "as"}
RECRUITER_TITLE = re.compile(r"\b(?:HR|Talent|Recruit\w*|Hiring|Campus|People)\b")

TEAM_WORDS = re.compile(
    r"[\s,|-]+(?:Careers?|Recruit(?:ing|ment|ers?)|Talent(?: Acquisition)?|Hiring|Jobs|HR|Campus|University|People"
    r"|Team|Notifications?|via \w+)$", re.I)
COMPANY_WORDS = r"((?:[A-Z][\w&'-]*)(?:\s+(?:[A-Z][\w&'-]*|&)){0,3})"


def sentences(text: str) -> list[tuple[int, str]]:
    """(paragraph number, sentence) pairs. A bullet starts a new paragraph."""
    result = []
    for number, block in enumerate(re.split(r"\n\s*\n|\n(?=\s*(?:[-*•]|\d+[.)])\s)", text)):
        block = re.sub(r"^(?:[-*•]|\d+[.)])\s+", "", re.sub(r"\s+", " ", block).strip())
        for sentence in re.split(r"(?<=[.!?])(?<![ap]\.m\.)\s+(?=[\"'A-Z0-9])", block):
            if sentence:
                result.append((number, sentence))
    return result


def find_roles(text: str) -> list[str]:
    roles = []
    for match in ROLE.finditer(text):
        words = match[0].split()
        while words and words[0].lower().strip(":") in NOT_IN_ROLE:
            words.pop(0)
        role = " ".join(words)
        if len(words) > 1 and not RECRUITER_TITLE.search(role) and role not in roles:
            roles.append(role)
    return [r for r in roles if not any(r != other and r in other for other in roles)]


def find_company(email: Email, text: str) -> str | None:
    name = parseaddr(email.sender)[0].strip()
    inside = re.search(r"\(([^)]+)\)$", name) or re.search(r"\b(?:from|at)\s+(.+)$", name)
    if inside:
        return inside[1].strip()
    short = name
    while TEAM_WORDS.search(short):
        short = TEAM_WORDS.sub("", short)
    if short != name:                         # "Nimbus Labs Hiring Team" -> "Nimbus Labs"
        return short or None
    for place in (email.subject, text):       # the sender is a person, so look for "at Nimbus Labs"
        found = re.search(r"\bat " + COMPANY_WORDS, place)
        if found:
            return found[1]
    return None


def classify(texts: list[str]) -> tuple[str, str] | None:
    """The first matching event and its sentence."""
    for event, pattern in KEYWORDS:
        for sentence in texts:
            maybe = re.search(r"\b(?:if|should you|in case)\b", sentence, re.I)
            if maybe and not deadlines.mentions_date(sentence):
                continue                      # "If selected, we will invite you" is not an invite
            if re.search(r"\bdo not reply\b|\bno (?:further )?action\b", sentence, re.I):
                continue
            if pattern.search(sentence):
                return event, sentence
    return None


def pick_deadline(event: str, evidence: str, texts: list[str]) -> tuple[str | None, str]:
    """Returns (date words, sentence to quote). None means no single clear choice."""
    dated = [s for s in texts if deadlines.find_span(s)]
    by = [s for s in dated if re.search(r"\b(?:by|before|due|deadline|no later than)\b", s, re.I)]
    choices = by or dated
    if event == "reschedule":
        choices = dated
    if len(choices) > 1:
        choices = [s for s in choices if s == evidence]
    if not choices:
        return None, evidence
    sentence = part = choices[0]
    if event == "reschedule":                 # "from OLD to NEW": keep only the new time
        moved = re.search(r"\bfrom\b.+?\bto\b(.+)", sentence)
        part = moved[1] if moved else re.split(r"\binstead of\b", sentence)[0]
    return deadlines.find_span(part), sentence


class RulesExtractor:
    name = "rules"

    def extract(self, email: Email) -> list[Item]:
        text = latest_text(email.body)
        pairs = sentences(text)
        company = find_company(email, text)
        roles = find_roles(re.sub(r"\s+", " ", text))
        parts = self._split_by_role(pairs, roles) if len(roles) > 1 else {}
        used = {s for part in parts.values() for s in part}
        shared = [s for _, s in pairs if s not in used]
        items = []
        for role, part in parts.items():
            found = classify(part)
            if found is None and any(deadlines.mentions_date(s) for s in part):
                common = classify(shared)     # event in the intro, date next to the role
                found = (common[0], next(s for s in part if deadlines.mentions_date(s))) if common else None
            if found:
                items.append(self._item(company, role, found, part))
            elif dated := next((s for s in part if deadlines.mentions_date(s)), None):
                # A date for this role, but no known event. "other" plus a date goes to review.
                items.append(Item(company=company, role=role, event="other", deadline_text=None, quote=dated))
        if items:
            return items
        everything = [s for _, s in pairs]
        found = classify(everything)
        if found is None:
            return []
        role = next(iter(find_roles(email.subject) or roles), None)
        return [self._item(company, role, found, everything)]

    @staticmethod
    def _split_by_role(pairs, roles):
        """Each role owns the sentences from its mention to the next role or paragraph."""
        parts, current, paragraph = {}, None, None
        for number, sentence in pairs:
            named = [r for r in roles if r in sentence]
            if number != paragraph or len(named) > 1:
                current = None
            if len(named) == 1:
                current = named[0]
            paragraph = number
            if current:
                parts.setdefault(current, []).append(sentence)
        return parts

    @staticmethod
    def _item(company, role, found, texts) -> Item:
        event, evidence = found
        words, quote = None, evidence
        if event not in ("withdrawn", "receipt"):
            words, quote = pick_deadline(event, evidence, texts)
        return Item(company=company, role=role, event=event, deadline_text=words, quote=quote)
