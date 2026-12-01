"""Small, dependency-free formatting helpers (unit-testable on their own)."""
import re
from datetime import datetime

try:
    from zoneinfo import ZoneInfo
except ImportError:  # pragma: no cover
    ZoneInfo = None

# No I / O / 0 / 1 - a reference is read aloud and typed from paper.
REF_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
REF_RE = re.compile(r"^BPR-\d{6}-[A-HJ-NP-Z2-9]{6}$")

DEFAULT_TZ = "Asia/Kolkata"


def local_now(tz_name=None, now_utc=None):
    """(aware datetime, label) in the user's tz, falling back to IST."""
    name = tz_name or DEFAULT_TZ
    try:
        tz = ZoneInfo(name)
    except Exception:
        name, tz = DEFAULT_TZ, ZoneInfo(DEFAULT_TZ)
    base = now_utc or datetime.utcnow()
    from datetime import timezone
    aware = base.replace(tzinfo=timezone.utc).astimezone(tz)
    label = "IST" if name == DEFAULT_TZ else (aware.tzname() or name)
    return aware, label


def inr(value, decimals=2):
    """12345678.9 -> '1,23,45,678.90' (lakh/crore grouping)."""
    if value is None or value == "":
        return ""
    negative = value < 0
    value = abs(float(value))
    whole, _dot, frac = ("%.*f" % (decimals, value)).partition(".")
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        if head:
            parts.insert(0, head)
        whole = ",".join(parts + [tail])
    text = whole + ("." + frac if decimals else "")
    return "-" + text if negative else text


def clean_part(text, limit=40):
    """Make one file-name part safe: ASCII-ish, no spaces, bounded."""
    text = str(text or "").strip()
    text = re.sub(r"[^A-Za-z0-9._-]+", "_", text)
    text = re.sub(r"_+", "_", text).strip("_.-")
    return text[:limit].strip("_.-")


def file_name(parts, ref, ext, printed_at, max_len=150):
    """``Part1_Part2_..._2026-10-10_1652_BPR-261010-K7M2QX.ext``.

    The date, time and reference are never cut; the descriptive parts
    are trimmed (last first) to keep the whole name under ``max_len``.
    """
    tail = "_".join([printed_at.strftime("%Y-%m-%d"),
                     printed_at.strftime("%H%M"), ref])
    cleaned = [p for p in (clean_part(x) for x in parts) if p]
    suffix = "." + ext.lstrip(".")
    while cleaned and len("_".join(cleaned + [tail])) + len(suffix) > max_len:
        last = cleaned[-1]
        if len(last) > 8:
            cleaned[-1] = last[: max(8, len(last) - 10)].strip("_.-")
        else:
            cleaned.pop()
    return "_".join(cleaned + [tail]) + suffix
