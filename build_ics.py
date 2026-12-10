#!/usr/bin/env python3
"""Build docs/ipm-classes.ics from the public "Dynamic tt" Google Sheet.

Usage:
    python build_ics.py              # fetch the live sheet as CSV
    python build_ics.py --csv FILE   # use a local CSV export instead (for testing)

The output is deterministic: if the timetable has not changed, the file is
byte-for-byte identical, so the sync workflow makes no commit.
"""
import csv
import hashlib
import io
import json
import re
import sys
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CONFIG = json.loads((ROOT / "courses.json").read_text(encoding="utf-8"))
OUT = ROOT / "docs" / "ipm-classes.ics"

IST = timezone(timedelta(hours=5, minutes=30))
MONTH3 = {m: i for i, m in enumerate(
    ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"], 1)}

TIME_RANGE_RE = re.compile(r"^(\d{1,2}):(\d{2})\s*-\s*(\d{1,2}):(\d{2})$")
CLASS_RE = re.compile(r"^(.+?)\s*-\s*(\d+)\s*$")
BREAK_RE = re.compile(r"\b(break|holiday)\b", re.IGNORECASE)
EXTRA_TIME_RE = re.compile(r"(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b", re.IGNORECASE)

# Fixed stamp keeps the file identical between runs when nothing changed.
DTSTAMP = "20260101T000000Z"


def norm(text):
    return re.sub(r"\s+", " ", text.replace("&", "and")).strip().lower()


COURSES = {norm(c["name"]): c for c in CONFIG["courses"]}


def fetch_csv():
    sheet = CONFIG["sheet"]
    url = ("https://docs.google.com/spreadsheets/d/{id}/export?format=csv&gid={gid}"
           .format(id=sheet["id"], gid=sheet["gid"]))
    req = urllib.request.Request(url, headers={"User-Agent": "tt-sync/1.0"})
    with urllib.request.urlopen(req, timeout=45) as resp:
        return resp.read().decode("utf-8-sig")


def to_utc(d, hh, mm):
    return datetime(d.year, d.month, d.day, hh, mm, tzinfo=IST).astimezone(timezone.utc)


def parse(text):
    rows = list(csv.reader(io.StringIO(text)))

    slots = {}
    extra_col = None
    header_idx = None
    for idx, r in enumerate(rows):
        found = {}
        for i, cell in enumerate(r):
            m = TIME_RANGE_RE.match(cell.strip())
            if m:
                found[i] = tuple(int(x) for x in m.groups())
        if len(found) >= 3:
            slots = found
            header_idx = idx
            break
    if not slots:
        raise ValueError("could not find the row of class timings in the sheet")
    for r in rows[:header_idx + 1]:
        for i, cell in enumerate(r):
            if cell.strip().lower() == "extra activities":
                extra_col = i

    events = []
    warnings = []
    cur_month = None
    prev_day = 0
    start_year = CONFIG["academic_start_year"]

    for r in rows[header_idx + 1:]:
        r = list(r) + [""] * 14
        label = r[0].strip().upper()
        if label[:3] in MONTH3:
            cur_month = MONTH3[label[:3]]
            prev_day = 0
        day_txt = r[1].strip()
        if not day_txt.isdigit() or cur_month is None:
            continue
        day = int(day_txt)
        if day < prev_day and not label:
            cur_month = cur_month % 12 + 1  # month rolled over without a label
        prev_day = day
        year = start_year if cur_month >= 8 else start_year + 1
        try:
            d = date(year, cur_month, day)
        except ValueError:
            continue

        for col, (sh, sm, eh, em) in sorted(slots.items()):
            text_cell = r[col].strip()
            if not text_cell:
                continue
            m = CLASS_RE.match(text_cell)
            if m and not BREAK_RE.search(text_cell):
                name, n = m.group(1), int(m.group(2))
                course = COURSES.get(norm(name))
                if course is None:
                    warnings.append("unknown course %r on %s" % (name, d))
                    title = "%s - S%d" % (name.strip(), n)
                    desc = "Class %d" % n
                    key = norm(name)
                    short = None
                else:
                    short = course["short"]
                    title = "%s - S%d - %s" % (course["name"], n, course["surname"])
                    desc = "\n".join([
                        course["faculty"],
                        "%s / %s" % (course["code"], course["short"]),
                        "Class %d of %d - %d credits" % (n, course["total"], course["credits"]),
                    ])
                    key = course["short"]
                events.append({
                    "uid": "%s-%d-%s@sem4tt" % (key, n, d.isoformat()),
                    "start": to_utc(d, sh, sm), "end": to_utc(d, eh, em),
                    "title": title, "desc": desc, "loc": CONFIG.get("venue", ""),
                    "course": short,
                })
            elif BREAK_RE.search(text_cell):
                events.append({
                    "uid": "break-%s@sem4tt" % d.isoformat(),
                    "allday": d, "title": text_cell.title(), "desc": "From the timetable", "loc": "",
                })
            else:
                slug = hashlib.md5(norm(text_cell).encode()).hexdigest()[:8]
                events.append({
                    "uid": "slot-%s-%s-%02d%02d@sem4tt" % (slug, d.isoformat(), sh, sm),
                    "start": to_utc(d, sh, sm), "end": to_utc(d, eh, em),
                    "title": text_cell, "desc": "From the timetable", "loc": CONFIG.get("venue", ""),
                })

        if extra_col is not None:
            extra = r[extra_col].strip()
            if extra:
                m = EXTRA_TIME_RE.search(extra)
                title = re.sub(r"\s+", " ", EXTRA_TIME_RE.sub("", extra)).strip(" -,")
                if m:
                    hh = int(m.group(1)) % 12 + (12 if m.group(3).lower() == "pm" else 0)
                    mm = int(m.group(2) or 0)
                    start = to_utc(d, hh, mm)
                    end = start + timedelta(minutes=CONFIG.get("extra_activity_minutes", 60))
                    desc = "Extra activity. End time is not in the timetable, so %d minutes is assumed." % \
                        CONFIG.get("extra_activity_minutes", 60)
                    events.append({
                        "uid": "extra-%s-%s@sem4tt" % (hashlib.md5(norm(extra).encode()).hexdigest()[:8], d.isoformat()),
                        "start": start, "end": end, "title": title or extra, "desc": desc, "loc": "",
                    })
                else:
                    events.append({
                        "uid": "extra-%s-%s@sem4tt" % (hashlib.md5(norm(extra).encode()).hexdigest()[:8], d.isoformat()),
                        "allday": d, "title": extra, "desc": "Extra activity", "loc": "",
                    })

    seen = set()
    unique = []
    for e in events:
        if e["uid"] in seen:
            continue
        seen.add(e["uid"])
        unique.append(e)
    unique.sort(key=lambda e: (e.get("start") or datetime.combine(e["allday"], datetime.min.time(), tzinfo=timezone.utc),
                               e["title"]))
    return unique, warnings


def esc(text):
    return (text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
            .replace("\r\n", "\n").replace("\n", "\\n"))


def fold(line):
    """Fold a content line at 75 octets, as RFC 5545 asks."""
    raw = line.encode("utf-8")
    if len(raw) <= 75:
        return line
    parts = []
    while raw:
        limit = 75 if not parts else 74
        chunk = raw[:limit]
        while True:  # do not cut a multi-byte character in half
            try:
                chunk.decode("utf-8")
                break
            except UnicodeDecodeError:
                chunk = chunk[:-1]
        parts.append(chunk.decode("utf-8"))
        raw = raw[len(chunk):]
    return "\r\n ".join(parts)


def fmt(dt):
    return dt.strftime("%Y%m%dT%H%M%SZ")


BY_SHORT = {c["short"]: c for c in CONFIG["courses"]}


def to_ics(events, name=None, course=None, emoji=False):
    """Render events as a calendar.

    emoji=True puts each subject's colour square in front of its class titles
    (one feed, colour visible in any view). course=<course dict> gives the
    calendar itself that subject's colour, for the one-feed-per-subject files.
    """
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//SEM-4-TT Timetable Sync//EN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        "X-WR-CALNAME:" + esc(name or CONFIG["calendar_name"]),
        "X-WR-TIMEZONE:" + CONFIG["timezone"],
        "REFRESH-INTERVAL;VALUE=DURATION:PT15M",
        "X-PUBLISHED-TTL:PT15M",
    ]
    if course:
        lines += ["X-APPLE-CALENDAR-COLOR:" + course["color"], "COLOR:" + course["css"]]
    for e in events:
        e = dict(e)
        if emoji and e.get("course") in BY_SHORT:
            e["title"] = "%s %s" % (BY_SHORT[e["course"]]["emoji"], e["title"])
        lines += ["BEGIN:VEVENT", "UID:" + e["uid"], "DTSTAMP:" + DTSTAMP]
        if "allday" in e:
            d = e["allday"]
            lines += ["DTSTART;VALUE=DATE:" + d.strftime("%Y%m%d"),
                      "DTEND;VALUE=DATE:" + (d + timedelta(days=1)).strftime("%Y%m%d"),
                      "TRANSP:TRANSPARENT"]
        else:
            lines += ["DTSTART:" + fmt(e["start"]), "DTEND:" + fmt(e["end"])]
        lines.append("SUMMARY:" + esc(e["title"]))
        if e["desc"]:
            lines.append("DESCRIPTION:" + esc(e["desc"]))
        if e["loc"]:
            lines.append("LOCATION:" + esc(e["loc"]))
        lines += ["STATUS:CONFIRMED", "END:VEVENT"]
    lines.append("END:VCALENDAR")
    return "\r\n".join(fold(l) for l in lines) + "\r\n"


def main():
    if "--csv" in sys.argv:
        text = Path(sys.argv[sys.argv.index("--csv") + 1]).read_text(encoding="utf-8-sig")
    else:
        text = fetch_csv()
    events, warnings = parse(text)
    for w in warnings:
        print("WARNING:", w)
    if not events:
        print("No events parsed; leaving the existing calendar untouched.")
        sys.exit(1)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(to_ics(events, emoji=True), encoding="utf-8", newline="")
    print("Wrote %d events to %s" % (len(events), OUT.relative_to(ROOT)))

    # One feed per subject, so each can be given its own colour on the phone.
    for c in CONFIG["courses"]:
        mine = [e for e in events if e.get("course") == c["short"]]
        path = OUT.parent / ("ipm-%s.ics" % c["short"].lower())
        if not mine:
            continue
        path.write_text(to_ics(mine, name="%s - IPM Sem 4" % c["name"], course=c),
                        encoding="utf-8", newline="")
        print("Wrote %d events to %s" % (len(mine), path.relative_to(ROOT)))


if __name__ == "__main__":
    main()
