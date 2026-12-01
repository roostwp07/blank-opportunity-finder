"""Rules-first parsing of messy listing text into structured fields.

Everything here is a heuristic. Anything uncertain returns None (never a guess)
and the pipeline flags the listing for admin review instead.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

# ---------------------------------------------------------------- deadlines
MONTHS = {"jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
          "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12}
_M = (r"(?P<m>january|jan|february|feb|march|mar|april|apr|may|june|jun|july|jul|"
      r"august|aug|september|sept|sep|october|oct|november|nov|december|dec)")
_PAT_DMY = re.compile(rf"\b(?P<d>\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?{_M}\b\.?,?(?:\s+(?P<y>\d{{4}}))?", re.I)
_PAT_MDY = re.compile(rf"\b{_M}\b\.?\s+(?P<d>\d{{1,2}})(?!\d)(?:st|nd|rd|th)?(?:,?\s+(?P<y>\d{{4}}))?", re.I)
_PAT_ISO = re.compile(r"\b(?P<y>\d{4})-(?P<mo>\d{2})-(?P<d>\d{2})\b")
_TIME = re.compile(r"\b(?P<h>\d{1,2})(?::(?P<mi>\d{2}))?\s*(?P<ap>[ap]\.?m\.?)(?![a-z])"
                   r"|\b(?P<h24>[01]?\d|2[0-3]):(?P<m24>[0-5]\d)\b", re.I)
_TZ = re.compile(r"\b(EST|EDT|ET|CST|CDT|MST|MDT|PST|PDT|PT|CET|CEST|GMT|BST|UTC)\b")
TZ_ABBR = {"EST": "America/Toronto", "EDT": "America/Toronto", "ET": "America/Toronto",
           "CST": "America/Winnipeg", "CDT": "America/Winnipeg",
           "MST": "America/Edmonton", "MDT": "America/Edmonton",
           "PST": "America/Vancouver", "PDT": "America/Vancouver", "PT": "America/Vancouver",
           "CET": "Europe/Paris", "CEST": "Europe/Paris",
           "GMT": "Europe/London", "BST": "Europe/London", "UTC": "UTC"}
_DEADLINE_KW = re.compile(
    r"\b(?:deadline|closes?|closing|due(?: date)?|apply by|submit by|"
    r"applications? (?:close|due)|submissions? (?:close|due)|entries (?:close|due)|"
    r"last day to (?:apply|submit))\b", re.I)


@dataclass
class Deadline:
    utc: datetime
    tz: str
    time_assumed: bool  # True when the source gave a date but no time


def _find_date(snippet: str, today: date):
    """Earliest unambiguous date in snippet -> (date, end_pos). Needs a month *name*
    or ISO format: '01/02/2027' is ambiguous (Jan 2 or Feb 1?) so we refuse it."""
    best = None
    for pat in (_PAT_ISO, _PAT_DMY, _PAT_MDY):
        m = pat.search(snippet)
        if m and (best is None or m.start() < best[0].start()):
            best = (m, pat)
    if not best:
        return None
    m, pat = best
    try:
        if pat is _PAT_ISO:
            d = date(int(m["y"]), int(m["mo"]), int(m["d"]))
        else:
            mo, day = MONTHS[m["m"].lower()[:3]], int(m["d"])
            if m["y"]:
                d = date(int(m["y"]), mo, day)
            else:  # no year given: next occurrence
                d = date(today.year, mo, day)
                if d < today:
                    d = date(today.year + 1, mo, day)
    except ValueError:
        return None
    return d, m.end()


def parse_deadline(text: str, default_tz: str, today: date | None = None) -> Deadline | None:
    today = today or datetime.now(timezone.utc).date()
    for kw in _DEADLINE_KW.finditer(text):
        window = text[kw.end(): kw.end() + 110]
        found = _find_date(window, today)
        if not found:  # "January 15 deadline" (date before keyword)
            found = _find_date(text[max(0, kw.start() - 40): kw.start()], today)
            window = text[max(0, kw.start() - 40): kw.end() + 40]
        if not found:
            continue
        d, _ = found
        h, mi, assumed = 23, 59, True
        t = _TIME.search(window)
        if t:
            assumed = False
            if t["ap"]:
                h, mi = int(t["h"]) % 12, int(t["mi"] or 0)
                if t["ap"].lower().startswith("p"):
                    h += 12
            else:
                h, mi = int(t["h24"]), int(t["m24"])
        tzm = _TZ.search(window)
        tz = TZ_ABBR[tzm.group(1)] if tzm else default_tz
        local = datetime(d.year, d.month, d.day, h, mi, tzinfo=ZoneInfo(tz))
        return Deadline(local.astimezone(timezone.utc), tz, assumed)
    return None


# --------------------------------------------------------------------- fees
_CUR = {"C$": "CAD", "CA$": "CAD", "CAD": "CAD", "US$": "USD", "USD": "USD",
        "EUR": "EUR", "€": "EUR", "GBP": "GBP", "£": "GBP", "$": None}
_AMT = (r"(?P<cur>CA\$|C\$|US\$|USD|CAD|EUR|GBP|\$|€|£)\s?"
        r"(?P<amt>\d{1,3}(?:,\d{3})+(?:\.\d{2})?|\d+(?:\.\d{1,2})?)(?:\s?(?P<cur2>CAD|USD|EUR|GBP))?")
_FEE_AFTER = re.compile(rf"(?:fees?|cost|charge)[^.\n]{{0,40}}?{_AMT}", re.I)
_FEE_BEFORE = re.compile(rf"{_AMT}[^.\n]{{0,25}}?(?:fee|entry|to (?:apply|enter|submit)|per (?:submission|entry|image|work))", re.I)
_FREE = re.compile(
    r"\b(?:no|zero)\s+(?:entry\s+|application\s+|submission\s+|registration\s+)?(?:fees?|charge|cost)\b"
    r"|\bfree\s+(?:to\s+(?:apply|enter|submit)|entry|of\s+charge|application)\b"
    r"|\bthere\s+is\s+no\s+(?:fee|charge)\b|\bno\s+cost\b", re.I)
_WAIVER = re.compile(r"fee waivers?|waive[sd]?\s+(?:the\s+)?(?:application\s+|entry\s+)?fee|waiver (?:available|of)", re.I)


@dataclass
class Fee:
    status: str  # free | paid | not_stated
    amount: float | None = None
    currency: str | None = None
    waiver: bool | None = None


def parse_fee(text: str, default_currency: str = "CAD") -> Fee:
    waiver = True if _WAIVER.search(text) else None
    if _FREE.search(text):
        return Fee("free")
    m = _FEE_AFTER.search(text) or _FEE_BEFORE.search(text)
    if m:
        cur = (m["cur2"] or _CUR.get(m["cur"].upper() if m["cur"].isalpha() else m["cur"]) or default_currency).upper()
        amt = float(m["amt"].replace(",", ""))
        return Fee("free" if amt == 0 else "paid", amt, cur, waiver)
    return Fee("not_stated", waiver=waiver)


# ------------------------------------------------------- mediums, type, etc.
MEDIUM_KEYWORDS = {
    "painting": r"paint",
    "drawing": r"drawing",
    "photography": r"photograph",
    "sculpture": r"sculpt",
    "mixed_media": r"mixed[- ]media",
    "printmaking": r"printmak|print making|lithograph|screen ?print|etching",
    "textile_fibre": r"textile|fib(?:re|er)|weaving|quilt",
    "ceramics": r"ceramic|pottery",
    "installation": r"installation",
    "digital_new_media": r"digital art|new media|digital media|interactive",
    "video_film": r"\bvideo\b|\bfilm\b",
    "performance": r"performance art|\bperformance\b",
    "illustration": r"illustrat",
    "murals_public_art": r"mural|public art",
    "sound": r"sound art|\baudio\b|sonic",
    "craft": r"\bcraft",
}
_ALL_MEDIUMS = re.compile(r"all (?:disciplines|media|mediums)|open to all (?:disciplines|media|mediums)|any (?:discipline|medium)|all art forms", re.I)


def detect_mediums(text: str) -> tuple[list[str], bool]:
    if _ALL_MEDIUMS.search(text):
        return [], True
    return [k for k, rx in MEDIUM_KEYWORDS.items() if re.search(rx, text, re.I)], False


TYPE_RULES = [
    ("residency", r"residenc"),
    ("fellowship", r"fellowship"),
    ("grant", r"\bgrants?\b|funding program"),
    ("commission", r"commission|public art|mural"),
    ("competition", r"competition|\bprize\b|\bawards?\b"),
    ("art_fair", r"art fair|artist market|\bmarket\b"),
    ("publication", r"\bzine\b|publication|journal|call for (?:writing|submissions to)"),
    ("open_call", r"open call|call for (?:entries|submissions|artists|proposals|applications)|exhibition"),
    ("job", r"\bjob\b|\bposition\b|instructor|hiring"),
]


def detect_type(text: str) -> str:
    for name, rx in TYPE_RULES:
        if re.search(rx, text, re.I):
            return name
    return "other"


_PAYS = re.compile(r"artist fees?|honorarium|stipend|\bprize\b|\bawards?\b|CARFAC|paid (?:to|opportunity)|commission fee|production budget", re.I)
_PAY_TO_SHOW = re.compile(r"(?:pay|fees?) (?:to|for) (?:exhibit|show|display|be featured)|exhibit(?:ion)? fees?(?!\s+(?:is |are |will be )?paid)|participation fee|hanging fee|wall space (?:fee|rental)|gallery rental", re.I)
_NOT_CANADIAN = re.compile(r"(?:u\.?s\.?|american|united states)\s+(?:residents|citizens|artists)\s+only|open (?:only )?to (?:u\.?s\.?|united states) (?:residents|citizens)", re.I)
_CANADIAN_OK = re.compile(r"canadian|canada|international|all nationalit|worldwide", re.I)
_ONLINE = re.compile(r"online only|fully online|virtual (?:exhibition|residency|call|show)|remote residency|online exhibition", re.I)
_STAGE = {"emerging": r"emerging", "mid_career": r"mid[- ]career", "established": r"established|senior"}


def detect_pay(text: str):
    m = _PAYS.search(text)
    return (True, m.group(0)) if m else (None, None)


def fingerprint(org: str | None, title: str) -> str:
    """Stable id for de-duplication. Deadline is deliberately NOT included, so a
    deadline extension updates the same row instead of creating a duplicate."""
    slug = lambda s: re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()  # noqa: E731
    return hashlib.sha1(f"{slug(org)}|{slug(title)}".encode()).hexdigest()


def detect_stages(text: str) -> list[str]:
    return [k for k, rx in _STAGE.items() if re.search(rx, text, re.I)]


def flag_pay_to_show(text: str) -> bool:
    return bool(_PAY_TO_SHOW.search(text))


def canadian_eligibility(text: str, country: str | None, default: bool | None):
    if _NOT_CANADIAN.search(text):
        return False
    if country == "CA" or _CANADIAN_OK.search(text):
        return True
    return default


def looks_online(text: str) -> bool:
    return bool(_ONLINE.search(text))
