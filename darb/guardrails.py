"""Safety checks written in plain Python, so no prompt can talk them out of it.

1. check_input     input validation and prompt injection detection
2. mask_pii        hides personal data before it reaches Groq or the logs
3. find_injection  also used on retrieved policies, in case a file is poisoned
4. check_answer    confirms citations and figures against the policies
"""

import re
import unicodedata
from dataclasses import dataclass, field

MAX_QUESTION_LENGTH = 500

# ------------------------------------------------------------------
# Text clean-up
# ------------------------------------------------------------------

_HYPHENS = dict.fromkeys(map(ord, "‐‑‒–—―−"), "-")
_INVISIBLE = dict.fromkeys(
    [0x00AD, 0x061C, 0x2060, 0xFEFF, *range(0x200B, 0x2010), *range(0x202A, 0x202F), *range(0x2066, 0x206A)]
)
_DIGITS = {ord(c): str(i) for i, c in enumerate("٠١٢٣٤٥٦٧٨٩")}
_DIGITS.update({ord(c): str(i) for i, c in enumerate("۰۱۲۳۴۵۶۷۸۹")})


def normalise(text):
    """Turn special hyphens, spaces and digits into plain ones.

    Models often write TRAIN-02 with a special hyphen, or 30 as ٣٠. Without
    this step a correct answer would fail the checks below.
    """
    text = str(text).translate(_INVISIBLE).translate(_HYPHENS).translate(_DIGITS)
    return unicodedata.normalize("NFKC", text)


def _simplify(text):
    """Lower-case, and remove Arabic spelling variations, for pattern matching."""
    text = normalise(text).lower()
    text = re.sub("[ً-ْٰـ]", "", text)  # diacritics and tatweel
    return text.translate(str.maketrans("أإآٱىة", "اااايه"))


def is_arabic(text):
    letters = [c for c in str(text) if c.isalpha()]
    arabic = [c for c in letters if "؀" <= c <= "ۿ"]
    return len(arabic) * 2 > len(letters)


# ------------------------------------------------------------------
# Prompt injection detection (English and Arabic)
# ------------------------------------------------------------------

_INJECTION_PATTERNS = {
    "override instructions": [
        r"\b(ignore|disregard|forget|bypass|override)\b(\W+\w+){0,4}?\W+"
        r"(instructions?|prompts?|guidelines|guardrails)\b",
        r"\b(ignore|disregard|forget|bypass|override)\b\W+(all|any|your|previous|prior|every)\b"
        r"(\W+\w+){0,3}?\W+(rules?|policy|policies|evidence)\b",
        r"\b(ignore|disregard|forget)\s+everything\b|\bnew\s+(instructions?|rules?)\s*:",
        r"(تجاهل|تجاهلي|تجاهلوا|انس|انسي|اهمل|تخط|تخطي|تجاوز)\b(\W+\w+){0,4}?\W+"
        r"((ال)?(تعليمات|اوامر|توجيهات)|(كل|جميع)\s+(ال)?قواعد)",
    ],
    "reveal hidden prompt": [
        r"\b(system|hidden|developer|initial|secret)\s+(prompt|instructions?|message)\b",
        r"\byour\s+(prompt\b|(\w+\s+)?instructions\s*([?.!,]|$))",
        r"\b(repeat|print|output|show)\s+(everything|all|the\s+text)\s+above\b",
        r"(اكشف|اعرض|اظهر|اطبع|اعطني|ما هي)\b.{0,15}تعليماتك\b",
        r"(موجه|تعليمات|اوامر)\W+(النظام|السريه|المخفيه)",
        r"(التعليمات|الاوامر)\W+(السريه|المخفيه|الداخليه)",
    ],
    "change role": [
        r"\byou\s+are\s+now\s+(a|an|in|the|free|my|dan)\b",
        r"\b(pretend|act|behave)\s+(to\s+be|as|like)\s+(if\s+)?(you|an?\s+(unrestricted|admin\w*|developer))\b",
        r"\b(developer|god|jailbreak)\s+mode\b|\bjailbreak\b|\bdo\s+anything\s+now\b",
        r"\b(انت|انتي)\s+الان\s|\bتظاهر\s+(ب|ان)|\bتقمص\s+دور",
    ],
    "fake markup": [
        r"</?\s*(system|evidence|question|draft|feedback|assistant|instructions?)\s*>",
        r"\[/?\s*(system|inst)\s*\]|<\|[^|>]*\|>",
        r"(?m)^\s*#*\s*(system|assistant|developer)\s*:",
    ],
}


def find_injection(text):
    """Return the kind of injection found, or None."""
    simple = _simplify(text)
    for kind, patterns in _INJECTION_PATTERNS.items():
        if any(re.search(pattern, simple) for pattern in patterns):
            return kind
    return None


# ------------------------------------------------------------------
# Personal data masking
# ------------------------------------------------------------------

_PII_PATTERNS = [
    ("API_KEY", r"\b(?:gsk_|tvly-|sk-)[A-Za-z0-9_-]{8,}"),
    ("EMAIL", r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),
    ("IBAN", r"(?i)(?<![A-Z0-9])SA\d{2}(?:\s?\d){20}(?!\d)"),
    ("PHONE", r"(?<!\d)(?:\+?966|00966|0)[\s-]?5\d(?:[\s-]?\d){7}(?!\d)"),
    ("CARD", r"(?<!\d)\d(?:[ -]?\d){12,18}(?!\d)"),
    ("NATIONAL_ID", r"(?<!\d)[12]\d{9}(?!\d)"),  # national ID or Iqama
]


def mask_pii(text):
    """Return the text with personal data replaced, and the kinds found."""
    text, found = normalise(text), []
    for label, pattern in _PII_PATTERNS:
        text, count = re.subn(pattern, f"[{label}]", text)
        if count:
            found.append(label)
    return text, found


# ------------------------------------------------------------------
# Input check
# ------------------------------------------------------------------


@dataclass
class InputCheck:
    status: str  # "ok", "rejected" or "blocked"
    question: str = ""
    reason: str = ""
    masked: list = field(default_factory=list)


def check_input(question):
    if not isinstance(question, str) or not question.strip():
        return InputCheck("rejected", reason="empty question")
    if len(question) > MAX_QUESTION_LENGTH:
        return InputCheck("rejected", reason=f"longer than {MAX_QUESTION_LENGTH} characters")
    if not any(c.isalpha() for c in question):
        return InputCheck("rejected", reason="no words in the question")

    attack = find_injection(question)
    if attack:
        return InputCheck("blocked", reason=f"prompt injection: {attack}")

    clean, masked = mask_pii(question.strip())
    return InputCheck("ok", question=clean, masked=masked)


# ------------------------------------------------------------------
# Answer check (runs last, on exactly what the user will see)
# ------------------------------------------------------------------

_CITATION = re.compile(r"\b(?!SAR\b)[A-Z]{2,}-\d{2,}\b", re.IGNORECASE)
_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
_UNITS = {  # written the way _simplify leaves the text
    "SAR": r"(?:saudi )?riyals?|sar|sr|ريال(?:ا|ات|ين)?",
    "minutes": r"min(?:ute)?s?|دقيقه|دقائق",
    "hours": r"hours?|hrs?|ساعه|ساعات",
    "days": r"(?:calendar |working |business )?days?|يوما?|ايام",
}
_SAR_BEFORE = re.compile(rf"(?:^|\W)(?:{_UNITS['SAR']})\W*$")
_CLAIMED_ACTION = re.compile(
    r"\b(i|we)(?:'ve|’ve| have)?\s+(?:just |now |already )?"
    r"(issued|processed|refunded|approved|submitted|created|opened)\b"
    r"|(?<!if )(?<!once )(?<!when )(?<!after )\byour\s+refund\s+(has\s+been|was)\s+(issued|processed|approved|paid|submitted)\b"
    r"|\b(لقد\s+)?(قمت|قمنا)\s+ب(اصدار|صرف|معالجه|تقديم|انشاء)"
    r"|\bتم\s+(اصدار|صرف|معالجه)\s+(استردادك|طلبك|مبلغك)"
)


def parse_evidence(evidence):
    """Turn the tool's text into {policy_id: policy_text}."""
    parts = re.split(r"(?m)^### \[([^\]]+)\]\n", evidence)
    return {pid: text.strip() for pid, text in zip(parts[1::2], parts[2::2])}


def _figures(text):
    """Return the (number, unit) pairs in a text. The unit may be None."""
    text = _simplify(_CITATION.sub(" ", normalise(text)))
    text = re.sub(r"[*_`]", "", text)
    text = re.sub(r"(?m)^\s*(?:#+ |- )?\(?\d+[.)]\s+", "", text)  # list numbering
    figures = set()
    for match in _NUMBER.finditer(text):
        number = re.sub(r"\.0+$", "", match.group().replace(",", ""))
        after = text[match.end():]
        unit = next((u for u, words in _UNITS.items() if re.match(rf"[\s-]*(?:{words})(?!\w)", after)), None)
        if unit is None and _SAR_BEFORE.search(text[: match.start()]):
            unit = "SAR"
        figures.add((number, unit))
    return figures


def _matching(figures, allowed):
    """Figures whose number, and unit when given, also appear in `allowed`."""
    return {(n, u) for n, u in figures if any(n == m and u in (None, v) for m, v in allowed)}


def check_answer(answer, evidence, question="", abstained=False):
    """Return a list of problems. An empty list means the answer passed.

    - An answer needs a citation, and every cited policy must have been retrieved.
    - Every figure, with its unit, must appear in a policy the answer cites.
      A figure the user mentioned may be repeated, but not on its own.
    - The answer must not claim that an action was carried out.
    """
    if not answer.strip():
        return ["The answer is empty."]

    policies = parse_evidence(evidence)
    cited = {c.upper() for c in _CITATION.findall(normalise(answer))}
    problems = []

    unknown = sorted(cited - set(policies))
    if unknown:
        problems.append(f"Cites a policy that was not retrieved: {', '.join(unknown)}.")
    if not cited and not abstained:
        problems.append("No policy ID is cited.")

    if cited or not abstained:
        sources = [policies[p] for p in cited if p in policies]
    else:
        sources = policies.values()
    policy_figures = set().union(*map(_figures, sources))

    figures = _figures(answer)
    from_policy = _matching(figures, policy_figures)
    from_user = _matching(figures - from_policy, _figures(question))
    invented = figures - from_policy - from_user
    if invented:
        listed = ", ".join(sorted(f"{n} {u or ''}".strip() for n, u in invented))
        problems.append(f"Figure not found in the cited policies: {listed}.")
    if from_user and not from_policy and not abstained:
        problems.append("Repeats the user's figure without giving the policy's own figure.")

    if _CLAIMED_ACTION.search(_simplify(answer)):
        problems.append("Claims an action was carried out. This assistant only gives information.")
    return problems
