#!/usr/bin/env python3
"""Build a public static family-tree site from a local family-tree.html export.

The source file is kept outside this folder because it includes later
generations and private research notes. This script writes only the
pages that are safe to publish.

Usage:
    python3 build.py
    FAMILY_TREE_SOURCE=/path/to/family-tree.html python3 build.py
    python3 build.py --source /path/to/family-tree.html --out .
"""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import shutil
import sys
from collections import defaultdict, deque
from datetime import date
from pathlib import Path


# The eight grandparents are the youngest generation this site may show.
CHANEY_GRANDPARENTS = [
    ("@I48538620339@", "John Bishop Chaney"),
    ("@I48538719142@", "Rebecca Quine"),
    ("@I48538738884@", "Floyd Ellis Willis"),
    ("@I48538738889@", "Edna Garrett"),
]
OSHEA_GRANDPARENTS = [
    ("@I90271110005@", "Edward Aloysius O'Shea"),
    ("@I90271110006@", "Gertrude Louise Phelan"),
    ("@I90271110011@", "John Vincent McKeown"),
    ("@I90271110012@", "Mildred Cecilia Blaine"),
]
CHANEY_COUPLES = [
    ("@I48538620339@", "@I48538719142@"),
    ("@I48538738884@", "@I48538738889@"),
]
OSHEA_COUPLES = [
    ("@I90271110005@", "@I90271110006@"),
    ("@I90271110011@", "@I90271110012@"),
]

# Born after this year, with no death record, is treated as possibly living.
# 1926 is about 100 years before this build (2026).
LIVING_CUTOFF_YEAR = 1926
# Deaths in this year or later are shown as a year only.
RECENT_DEATH_YEAR = 2001

ALLOWED_URL = re.compile(
    r"^https?://("
    r"(?:www\.)?findagrave\.com/"
    r"|(?:www\.)?familysearch\.org/ark:"
    r"|files\.usgwarchives\.net/"
    r"|(?:www\.)?usgwarchives\.net/"
    r"|(?:chroniclingamerica|www)\.loc\.gov/"
    r")",
    re.I,
)
DROP_URL = re.compile(
    r"ancestry\.com|drive\.google\.com|familysearch\.org/(?:en/)?tree/person",
    re.I,
)
YEAR_RE = re.compile(r"\b(1[4-9]\d{2}|20[0-2]\d)\b")
SSN_RE = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
ZIP_RE = re.compile(r"\b\d{5}(?:-\d{4})?\b")
FS_PID_RE = re.compile(
    r"\b(?:FamilySearch|FS)\s+(?!1:1:)([A-Z0-9]{4}-[A-Z0-9]{3,4})\b"
)

MONTHS = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3,
    "apr": 4, "april": 4, "may": 5, "jun": 6, "june": 6, "jul": 7, "july": 7,
    "aug": 8, "august": 8, "sep": 9, "sept": 9, "september": 9, "oct": 10,
    "october": 10, "nov": 11, "november": 11, "dec": 12, "december": 12,
}


def e(text):
    return html.escape("" if text is None else str(text), quote=True)


def default_source_path():
    here = Path(__file__).resolve().parent
    candidates = [
        Path("/workspace/family-tree-site-src/family-tree.html"),
        here.parent / "family-tree-site-src" / "family-tree.html",
    ]
    for cand in candidates:
        if cand.exists():
            return cand
    return candidates[0]


def load_tree(source: Path):
    text = source.read_text(encoding="utf-8")
    match = re.search(
        r'<script[^>]*id=["\']data["\'][^>]*>(.*?)</script>', text, re.S
    )
    if not match:
        raise SystemExit(f"Could not find the tree data block in {source}")
    data = json.loads(match.group(1))
    people = {p["id"]: p for p in data["people"]}
    families = {f["id"]: f for f in data["families"]}
    return data, people, families


def check_roots(people):
    missing = []
    for pid, name in CHANEY_GRANDPARENTS + OSHEA_GRANDPARENTS:
        person = people.get(pid)
        if not person:
            missing.append(f"{name} ({pid})")
        elif person.get("name") and name.split()[0] not in person["name"]:
            missing.append(
                f"{name} ({pid}) name in file is {person.get('name')!r}"
            )
    if missing:
        raise SystemExit(
            "The expected grandparents were not found in the source:\n  "
            + "\n  ".join(missing)
        )


def parse_year(value):
    if not value:
        return None
    years = [int(y) for y in YEAR_RE.findall(str(value))]
    if not years:
        return None
    good = [y for y in years if 1400 <= y <= 2026]
    return good[0] if good else None


def format_date(value, *, death=False):
    if not value:
        return ""
    raw = str(value).strip()
    year = parse_year(raw)
    if death and year is not None and year >= RECENT_DEATH_YEAR:
        return str(year)
    if not raw:
        return ""

    about = bool(re.search(r"^\s*(?:abt\.?|about)\s+", raw, re.I))
    body = re.sub(r"^\s*(?:abt\.?|about)\s+", "", raw, flags=re.I).strip()
    body = re.sub(r"[.,]+\s*$", "", body)

    m = re.fullmatch(r"(\d{1,2})\s+([A-Za-z]+)\.?\s+(\d{4})", body)
    if m and m.group(2).lower() in MONTHS:
        day = int(m.group(1))
        month = MONTHS[m.group(2).lower()]
        year = int(m.group(3))
        shown = date(year, month, day).strftime("%-d %B %Y")
        return f"about {shown}" if about else shown

    m = re.fullmatch(r"([A-Za-z]+)\.?\s+(\d{1,2}),?\s+(\d{4})", body)
    if m and m.group(1).lower() in MONTHS:
        month = MONTHS[m.group(1).lower()]
        day = int(m.group(2))
        year = int(m.group(3))
        shown = date(year, month, day).strftime("%-d %B %Y")
        return f"about {shown}" if about else shown

    m = re.fullmatch(r"([A-Za-z]+)\.?\s+(\d{4})", body)
    if m and m.group(1).lower() in MONTHS:
        month_name = date(2000, MONTHS[m.group(1).lower()], 1).strftime("%B")
        shown = f"{month_name} {m.group(2)}"
        return f"about {shown}" if about else shown

    m = re.fullmatch(r"(\d{4})", body)
    if m:
        return f"about {m.group(1)}" if about else m.group(1)

    if year:
        return f"about {year}" if about else str(year)
    return raw


def tidy_commas(text):
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"\s*,\s*", ", ", text)
    text = re.sub(r"(?:,\s*){2,}", ", ", text)
    text = re.sub(r"^[,\s]+|[,\s]+$", "", text)
    text = re.sub(r"\s+\.", ".", text)
    return text.strip(" ,;")


def strip_plot_language(text):
    if not text:
        return text
    # Only plot identifiers (section 17, lot 133, grave 1). Do not match
    # ordinary words such as "Security" or "Find a Grave memorial".
    text = re.sub(
        r"\b(?:section|sect\.?|sec\.?)\s+[A-Za-z0-9-]+"
        r"(?:\s+lot\s+[A-Za-z0-9-]+)?"
        r"(?:\s+grave\s+[A-Za-z0-9-]+)?\b",
        "",
        text,
        flags=re.I,
    )
    text = re.sub(r"\blot\s+\d+[A-Za-z0-9-]*(?:\s+grave\s+\d+)?\b", "", text, flags=re.I)
    text = re.sub(r"\bgrave\s+\d+\b", "", text, flags=re.I)
    text = re.sub(r"\brow\s+\d+\b", "", text, flags=re.I)
    return text


def clean_place(value):
    if not value:
        return ""
    text = str(value).strip()
    text = strip_plot_language(text)
    text = ZIP_RE.sub("", text)
    text = SSN_RE.sub("", text)
    text = re.sub(
        r"^\s*\d{1,6}\s+[\w.'-]+(?:\s+[\w.'-]+){0,4}\s+"
        r"(?:st|street|ave|avenue|rd|road|blvd|drive|dr|ln|lane|hwy|ct|court|way|pkwy|ter|terrace)\.?\s*,\s*",
        "",
        text,
        flags=re.I,
    )
    return tidy_commas(text)


def cemetery_name(burial_place):
    return clean_place(burial_place)


PROCESS_NOISE = re.compile(
    r"("
    r"entered in ancestry[^.]*(?:\.|$)"
    r"|every save was reload-confirmed[^.]*(?:\.|$)"
    r"|citations were attached to the person sources list[^.]*(?:\.|$)"
    r"|html applied[^.]*(?:\.|$)"
    r"|ancestry entered[^.]*(?:\.|$)"
    r"|owner[- ]approved[^.]*(?:\.|$)"
    r"|mike(?:'s)?\s+(?:approved|approval|said|has|told)[^.]*(?:\.|$)"
    r"|FamilySearch remains blocked from this research box[^.]*(?:\.|$)"
    r"|add the ARK link once captured[^.]*(?:\.|$)"
    r")",
    re.I,
)

CERT_NO_RE = re.compile(
    r"\b(?:standard\s+)?(?:death\s+|birth\s+|marriage\s+)?"
    r"cert(?:ificate|\.)?(?:\s+(?:of\s+death))?"
    r"(?:\s+(?:no\.?|#|number))?\s*\d{3,}\b",
    re.I,
)

PRIVATE_MARKERS = (
    "mike said",
    "mike approved",
    "mike chaney",
    "supplied by mike",
    "owner-approved",
    "owner approved",
    "waiting on mike",
    "living people",
    "personal details",
    "chat context",
    "shawn o'shea line",
    "shawn o’shea line",
    "mineral interest",
    "mineral interests",
    "tax parcel",
    "current ownership",
)


def looks_private_note(text):
    if not text:
        return True
    lowered = text.lower()
    return any(m in lowered for m in PRIVATE_MARKERS)



def strip_ancestry_locators(text):
    """Remove Ancestry collection/record identifiers and bare Ancestry tags."""
    s = text or ""
    s = re.sub(r"Ancestry collection, record \d+", "census record", s, flags=re.I)
    s = re.sub(r"\bAncestry collection\b[^.,;]*", "", s, flags=re.I)
    s = re.sub(
        r"\bAncestry\b(?:\s+\d+)?(?:\s*,\s*)?(?:rec(?:ord)?\.?\s*\d+(?:\s*\([^)]*\))?)?(?:\s*,\s*\d+\s*\([^)]*\))*\.?",
        "",
        s,
        flags=re.I,
    )
    s = re.sub(r"(?:,\s*)?records?\s+\d{5,}\b", "", s, flags=re.I)
    return s


def strip_young_census_household_members(text):
    """Drop household members whose census age implies a birth after 1926."""
    if not text:
        return text

    def scrub(match):
        year = int(match.group(1))
        block = match.group(0)

        def person(pm):
            age = int(pm.group(2))
            if year - age > LIVING_CUTOFF_YEAR:
                return ""
            return pm.group(0)

        block = re.sub(
            r"([A-Za-z][A-Za-z.'\-]*(?:\s+[A-Za-z.][A-Za-z.'\-]*){0,4}),\s*(\d{1,3})(?:,\s*[^;]*)?;?\s*",
            person,
            block,
        )
        block = re.sub(r";\s*;+", ";", block)
        block = re.sub(r";\s*$", "", block)
        return block

    return re.sub(
        r"\b((?:18|19|20)\d{2}) U\.S\. Census[\s\S]{0,900}",
        scrub,
        text,
        flags=re.I,
    )


def sanitize_text(text):
    if not text:
        return ""
    s = str(text)
    s = re.sub(r"https?://(?:www\.)?ancestry\.com/\S+", "", s)
    s = re.sub(r"https?://drive\.google\.com/\S+", "", s)
    s = strip_ancestry_locators(s)
    s = CERT_NO_RE.sub("death record", s)
    s = re.sub(r"\bcertificate\s+\d{3,}\b", "", s, flags=re.I)
    s = strip_plot_language(s)
    s = SSN_RE.sub("", s)
    s = ZIP_RE.sub("", s)
    s = FS_PID_RE.sub("FamilySearch", s)
    s = re.sub(
        r"(?:,\s*)?(?:cause of death|died of|killed by)\s+[^.;]*",
        "",
        s,
        flags=re.I,
    )
    s = PROCESS_NOISE.sub("", s)
    s = re.sub(r",?\s*photo supplied by[^.,;<]*", "", s, flags=re.I)
    s = re.sub(r"\([^)]*shea line[^)]*\)", "", s, flags=re.I)
    s = re.sub(r"\(certificate not opened; no cause recorded\)", "", s, flags=re.I)
    s = re.sub(r"the son was not added as a person\.?", "", s, flags=re.I)
    s = re.sub(r"\bno social security number recorded\.?", "", s, flags=re.I)
    s = re.sub(r"\bno social number recorded\.?", "", s, flags=re.I)
    s = re.sub(r"\bno ssn recorded\.?", "", s, flags=re.I)
    # Deaths in 2001 or later: keep the year only, including in citations.
    month = (
        r"(?:January|February|March|April|May|June|July|August|"
        r"September|October|November|December|"
        r"Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)\.?"
    )
    s = re.sub(
        rf"\b\d{{1,2}}\s+{month}\s+(200[1-9]|20[1-2]\d)\b",
        r"\1",
        s,
        flags=re.I,
    )
    s = re.sub(
        rf"\b{month}\s+\d{{1,2}},?\s+(200[1-9]|20[1-2]\d)\b",
        r"\1",
        s,
        flags=re.I,
    )
    s = re.sub(r"\bZIP\s*\(([^)]*)\)", r"\1", s, flags=re.I)
    s = re.sub(r"\bZIP\b\s*", "", s, flags=re.I)
    s = re.sub(r"\(\s*,\s*\)", "", s)
    s = re.sub(r"Ancestry collection, record \d+", "census record", s, flags=re.I)
    s = re.sub(r"\bAncestry collection\b[^.,;]*", "", s, flags=re.I)
    # Slash- or hyphen-style dates for deaths in 2001 or later: year only.
    s = re.sub(
        r"(\d{1,2}/\d{1,2}/(?:1\d{3}|2000)-)\d{1,2}/\d{1,2}/(200[1-9]|20[1-2]\d)",
        r"\1\2",
        s,
    )
    s = re.sub(r"\b\d{1,2}/\d{1,2}/(200[1-9]|20[1-2]\d)\b", r"\1", s)
    s = re.sub(r"\b\d{1,2}-\d{1,2}-(200[1-9]|20[1-2]\d)\b", r"\1", s)
    # House-number street addresses; city/county/state are kept.
    s = re.sub(
        r"\b(?:(?:late of|of|at)\s+)?"
        r"\d{1,6}\s+(?:(?:North|South|East|West|N|S|E|W)\.?\s+)?"
        r"[A-Za-z0-9.'-]+(?:\s+[A-Za-z0-9.'-]+){0,4}\s+"
        r"(?:Streets?|St|Avenues?|Ave|Roads?|Rd|Boulevards?|Blvd|"
        r"Lanes?|Ln|Drives?|Dr|Courts?|Ct|Circles?|Cir|Highways?|Hwy|"
        r"Parkways?|Pkwy|Way|Places?|Pl|Terraces?|Ter|Trails?|Trl)\.?",
        "",
        s,
        flags=re.I,
    )
    s = re.sub(
        r"\bstate file(?:\s+(?:no\.?|#|number))?\s*\d+\b",
        "",
        s,
        flags=re.I,
    )
    s = re.sub(
        r"\b(?:file|cert(?:ificate|\.))\s*(?:no\.?|#|number)\s*\d+\b",
        "",
        s,
        flags=re.I,
    )
    # Cemetery grave abbreviations such as "Gr 1" (not "Find a Grave").
    s = re.sub(r"\bGr\.?\s+\d+[A-Za-z]?\b", "", s)
    # Any Ancestry locator remnant after ZIP stripping.
    s = strip_ancestry_locators(s)
    s = strip_young_census_household_members(s)
    s = re.sub(
        r"(?:,\s*)?(?:current ownership and )?mineral interests[^.;]*",
        "",
        s,
        flags=re.I,
    )
    s = re.sub(
        r"\b(?:tax parcel|parcel (?:no\.?|number|id|#))\b[^.;]*",
        "",
        s,
        flags=re.I,
    )
    s = tidy_commas(s)
    s = re.sub(r"\s{2,}", " ", s)
    s = re.sub(r"\s+([;:.])", r"\1", s)
    s = re.sub(r",\s*([;:.])", r"\1", s)
    s = re.sub(r";\s*\.", ".", s)
    s = re.sub(r"\.{2,}", ".", s)
    s = re.sub(r"\(\s*\)", "", s)
    s = re.sub(r"\[\s*\]", "", s)
    return s.strip(" ,;:-")


def allowed_url(url):
    if not url:
        return ""
    url = url.strip()
    if not url or DROP_URL.search(url):
        return ""
    if ALLOWED_URL.match(url):
        return url
    return ""


def findagrave_url_from_text(text):
    if not text:
        return ""
    m = re.search(
        r"https?://(?:www\.)?findagrave\.com/memorial/\d+[^\s)\"']*", text, re.I
    )
    if m:
        return m.group(0).rstrip(".,;)")
    m = re.search(r"(?:memorial|find a grave(?: memorial)?)\s+#?(\d{5,})", text, re.I)
    if m:
        return f"https://www.findagrave.com/memorial/{m.group(1)}"
    return ""


def parents_of(pid, people, families):
    out = []
    person = people.get(pid)
    if not person:
        return out
    for fid in person.get("family_as_child") or []:
        fam = families.get(fid)
        if not fam:
            continue
        out.extend(fam.get("husbands") or [])
        out.extend(fam.get("wives") or [])
    return [p for p in out if p]


def children_of(pid, people, families):
    out = []
    person = people.get(pid)
    if not person:
        return out
    for fid in person.get("family_as_partner") or []:
        fam = families.get(fid)
        if not fam:
            continue
        out.extend(fam.get("children") or [])
    return [p for p in out if p]


def spouses_of(pid, people, families):
    out = []
    person = people.get(pid)
    if not person:
        return out
    for fid in person.get("family_as_partner") or []:
        fam = families.get(fid)
        if not fam:
            continue
        for other in (fam.get("husbands") or []) + (fam.get("wives") or []):
            if other and other != pid:
                out.append(other)
    return out


def siblings_of(pid, people, families):
    out = []
    person = people.get(pid)
    if not person:
        return out
    for fid in person.get("family_as_child") or []:
        fam = families.get(fid)
        if not fam:
            continue
        for other in fam.get("children") or []:
            if other and other != pid:
                out.append(other)
    return out


def assign_generations(people, families):
    """Generation 0 = the eight grandparents. Ancestors are negative."""
    gen = {}
    roots = [pid for pid, _ in CHANEY_GRANDPARENTS + OSHEA_GRANDPARENTS]
    for pid in roots:
        gen[pid] = 0

    queue = deque(roots)
    while queue:
        pid = queue.popleft()
        g = gen[pid]
        for parent in parents_of(pid, people, families):
            proposed = g - 1
            if parent not in gen or gen[parent] > proposed:
                gen[parent] = proposed
                queue.append(parent)
        for sib in siblings_of(pid, people, families):
            if sib not in gen or gen[sib] > g:
                gen[sib] = g

    grand_ids = set(roots)
    changed = True
    while changed:
        changed = False
        for pid, g in list(gen.items()):
            if g > 0:
                continue
            for spouse in spouses_of(pid, people, families):
                if spouse not in gen or gen[spouse] > g:
                    gen[spouse] = g
                    changed = True
            if pid in grand_ids:
                for child in children_of(pid, people, families):
                    if child not in gen:
                        gen[child] = g + 1
                        changed = True
                continue
            # For collateral relatives (not the eight grandparents), include
            # children only through generation 0. Descendants of the
            # grandparents are still tagged with generation +1, +2, ... so
            # the report can call them a newer generation.
            for child in children_of(pid, people, families):
                proposed = g + 1
                if g > 0 or (g == 0 and pid in grand_ids) or proposed <= 0:
                    if child not in gen or gen[child] > proposed:
                        gen[child] = proposed
                        changed = True
                elif g == 0:
                    # Spouse or sibling of a grandparent: their children
                    # are a newer generation and are not published.
                    if child not in gen or gen[child] > 1:
                        gen[child] = 1
                        changed = True
    # Walk the rest of the descendants of anyone already marked +1 or later,
    # including spouses, so the exclusion report is complete.
    changed = True
    while changed:
        changed = False
        for pid, g in list(gen.items()):
            if g <= 0:
                continue
            for spouse in spouses_of(pid, people, families):
                if spouse not in gen or gen[spouse] > g:
                    gen[spouse] = g
                    changed = True
            for child in children_of(pid, people, families):
                proposed = g + 1
                if child not in gen or gen[child] > proposed:
                    gen[child] = proposed
                    changed = True
    return gen


def infer_born_by_cutoff(pid, people, families, gen):
    """True if relatives make a birth after 1926 implausible."""
    g = gen.get(pid)
    if g is not None and g <= -1:
        return True
    for child in children_of(pid, people, families):
        cy = parse_year(people.get(child, {}).get("birth_date"))
        if cy is not None and cy <= LIVING_CUTOFF_YEAR:
            return True
        if child in {p for p, _ in CHANEY_GRANDPARENTS + OSHEA_GRANDPARENTS}:
            return True
    for other in siblings_of(pid, people, families) + spouses_of(pid, people, families):
        oy = parse_year(people.get(other, {}).get("birth_date"))
        if oy is not None and oy <= 1910:
            return True
        dy = parse_year(people.get(other, {}).get("death_date"))
        if dy is not None and dy <= 1940 and g is not None and g <= 0:
            return True
    return False


def is_possibly_living(pid, people, families, gen):
    person = people.get(pid) or {}
    if parse_year(person.get("death_date")) is not None:
        return False
    if (person.get("death_date") or "").strip():
        return False
    birth = parse_year(person.get("birth_date"))
    if birth is not None and birth > LIVING_CUTOFF_YEAR:
        return True
    if birth is not None and birth <= LIVING_CUTOFF_YEAR:
        return False
    if person.get("potentially_living"):
        return True
    g = gen.get(pid)
    if g is not None and g > 0:
        return True
    return not infer_born_by_cutoff(pid, people, families, gen)


def classify_people(people, families, gen):
    roots = {pid for pid, _ in CHANEY_GRANDPARENTS + OSHEA_GRANDPARENTS}
    included = {}
    excluded = {}

    for pid, person in people.items():
        name = person.get("name") or pid
        g = gen.get(pid)
        reasons = []
        if g is None:
            reasons.append("unconnected")
        elif g > 0:
            reasons.append("newer_generation")
        living = is_possibly_living(
            pid, people, families, gen if g is not None else {}
        )
        if living:
            reasons.append("possibly_living")
        # The eight grandparents are the youngest cohort we publish.
        # A later spouse or younger relative born after 1926 is omitted
        # even if they have a death record.
        birth = parse_year(person.get("birth_date"))
        if (
            birth is not None
            and birth > LIVING_CUTOFF_YEAR
            and pid not in roots
        ):
            reasons.append("born_after_grandparent_cohort")
        if g == 0 and pid not in roots:
            # Grandparent siblings stay unpublished unless a death is recorded,
            # even if their birth year is 1926 or earlier.
            has_death = bool(parse_year(person.get("death_date"))) or bool(
                (person.get("death_date") or "").strip()
            )
            for root in roots:
                if pid in siblings_of(root, people, families):
                    if living or not has_death:
                        reasons.append("grandparent_sibling_possibly_living")
                    break

        keep = (
            g is not None
            and g <= 0
            and "possibly_living" not in reasons
            and "grandparent_sibling_possibly_living" not in reasons
            and "born_after_grandparent_cohort" not in reasons
        )
        if keep:
            included[pid] = {"generation": g, "name": name}
        else:
            excluded[pid] = {
                "generation": g,
                "name": name,
                "reasons": reasons or ["unconnected"],
                "birth": person.get("birth_date") or "",
                "death": person.get("death_date") or "",
                "potentially_living": bool(person.get("potentially_living")),
            }
    return included, excluded


def sides_for(pid, people, families, included):
    chaney_roots = {p for p, _ in CHANEY_GRANDPARENTS}
    oshea_roots = {p for p, _ in OSHEA_GRANDPARENTS}
    flags = set()

    def walk_from(roots):
        found = set()
        q = deque(roots)
        seen = set(roots)
        while q:
            cur = q.popleft()
            found.add(cur)
            for parent in parents_of(cur, people, families):
                if parent not in seen:
                    seen.add(parent)
                    q.append(parent)
            for sib in siblings_of(cur, people, families):
                if sib not in seen:
                    seen.add(sib)
                    q.append(sib)
        changed = True
        while changed:
            changed = False
            for cur in list(found):
                for spouse in spouses_of(cur, people, families):
                    if spouse in included and spouse not in found:
                        found.add(spouse)
                        changed = True
                if cur in roots:
                    continue
                for child in children_of(cur, people, families):
                    if child in included and child not in found:
                        found.add(child)
                        changed = True
        return found

    if pid in walk_from(chaney_roots):
        flags.add("chaney")
    if pid in walk_from(oshea_roots):
        flags.add("oshea")
    return flags


def iter_overlay_items(data):
    for key, value in data.items():
        if key in ("people", "families"):
            continue
        if not isinstance(value, dict):
            continue
        items = value.get("items")
        if isinstance(items, dict):
            for pid, item in items.items():
                if isinstance(item, dict):
                    yield key, pid, item



UNPUBLISHED_REASONS = {
    "possibly_living",
    "grandparent_sibling_possibly_living",
    "newer_generation",
    "born_after_grandparent_cohort",
}


def _name_parts(name):
    return [p for p in re.sub(r"[,]", " ", name or "").split() if p]


def unpublished_name_regexes(people, included, excluded):
    """Build name regexes for unpublished people, longest first.

    Living names are derived from the tree at build time and are not hardcoded.
    Names that also belong to an included person (two Mary Ann Chaneys, for
    example) are left untouched.
    """
    included_names = {
        (people[pid].get("name") or "").strip().lower()
        for pid in included
        if pid in people
    }
    phrases = []
    for pid, info in excluded.items():
        reasons = set(info.get("reasons") or [])
        if not reasons.intersection(UNPUBLISHED_REASONS):
            continue
        name = (info.get("name") or (people.get(pid) or {}).get("name") or "").strip()
        if not name or name.lower() in included_names:
            continue
        phrases.append(name)
        parts = _name_parts(name)
        # "Susan Ann McKeown" -> also "Susan Ann"
        if len(parts) >= 3 and not re.fullmatch(r"[A-Z]\.", parts[1]):
            phrases.append(" ".join(parts[:-1]))
    uniq = []
    seen = set()
    for phrase in sorted(set(phrases), key=len, reverse=True):
        key = phrase.lower()
        if key in seen or len(phrase) < 4:
            continue
        seen.add(key)
        uniq.append(phrase)
    return [
        re.compile(r"\b" + re.escape(phrase) + r"\b", re.I)
        for phrase in uniq
    ]


def close_relative_given_names(pid, people, families, included, excluded):
    """Given names of unpublished children and spouses of one included person."""
    names = []
    person = people.get(pid) or {}
    rel_ids = set()
    for fid in person.get("family_as_partner") or []:
        fam = families.get(fid) or {}
        for role in ("husbands", "wives", "children"):
            for rel in fam.get(role) or []:
                rel_ids.add(rel)
    for rid in rel_ids:
        if rid == pid or rid in included or rid not in excluded:
            continue
        reasons = set((excluded[rid].get("reasons") or []))
        if not reasons.intersection(UNPUBLISHED_REASONS):
            continue
        name = excluded[rid].get("name") or ""
        parts = _name_parts(name)
        if not parts:
            continue
        if len(parts) >= 3 and not re.fullmatch(r"[A-Z]\.", parts[1]):
            names.append(" ".join(parts[:-1]))
        elif len(parts) >= 2 and re.fullmatch(r"[A-Z]\.", parts[1]):
            names.append(" ".join(parts[:2]))
        else:
            names.append(parts[0])
    # longest first, skip very short tokens
    out = []
    seen = set()
    for n in sorted(set(names), key=len, reverse=True):
        if len(n) < 3:
            continue
        key = n.lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(n)
    return out


def tidy_after_redaction(text):
    s = text or ""
    s = re.sub(r"\s*,\s*,+", ",", s)
    s = re.sub(r",\s*and\s*,", ",", s)
    s = re.sub(r"\band\s+and\b", "and", s, flags=re.I)
    s = re.sub(r",\s*and\s*$", "", s)
    s = re.sub(r"\s+and\s+([.;:])", r"\1", s, flags=re.I)
    s = re.sub(
        r"\b((?:children|child|father of|mother of|sons?|daughters?)\s+),",
        r"\1",
        s,
        flags=re.I,
    )
    return tidy_commas(s)


def redact_unpublished_text(text, name_regexes, given_names=None):
    if not text:
        return ""
    s = text
    for rx in name_regexes:
        s = rx.sub("", s)
    if given_names:
        alt = "|".join(re.escape(n) for n in given_names)
        def _clip(match):
            head, body = match.group(1), match.group(2)
            body = re.sub(r"\b(?:" + alt + r")\b", "", body, flags=re.I)
            return head + body
        s = re.sub(
            r"\b((?:children|child|father of|mother of|sons?|daughters?|"
            r"husband of|wife of|spouse)\s+)([^.;:<]{0,240})",
            _clip,
            s,
            flags=re.I,
        )
    return tidy_after_redaction(s)


def scrub_records_of_unpublished_names(records, people, families, included, excluded):
    name_rx = unpublished_name_regexes(people, included, excluded)
    for pid, rec in records.items():
        given = close_relative_given_names(pid, people, families, included, excluded)
        rec["conflicts"] = [
            redact_unpublished_text(c, name_rx, given) for c in (rec.get("conflicts") or [])
        ]
        rec["conflicts"] = [c for c in rec["conflicts"] if c]
        cleaned = []
        for cite in rec.get("citations") or []:
            item = dict(cite)
            for key in ("fact", "source", "citation"):
                item[key] = redact_unpublished_text(item.get(key) or "", name_rx, given)
            if item.get("citation") or item.get("source") or item.get("url"):
                cleaned.append(item)
        rec["citations"] = cleaned
    return records


def collect_citations(data):
    by_person = defaultdict(list)
    seen = defaultdict(set)
    for _key, pid, item in iter_overlay_items(data):
        for cite in item.get("citations") or []:
            if not isinstance(cite, dict):
                continue
            url = allowed_url(cite.get("url") or "")
            raw_text = " ".join(
                str(cite.get(k) or "")
                for k in ("source", "citation", "label", "description")
            )
            if not url:
                url = allowed_url(findagrave_url_from_text(raw_text))
            source = sanitize_text(cite.get("source") or cite.get("label") or "")
            citation = sanitize_text(cite.get("citation") or "")
            fact = sanitize_text(cite.get("fact") or "")
            if looks_private_note(source) or looks_private_note(citation):
                continue
            if not citation and not source and not url:
                continue
            if not url and re.search(
                r"ancestry",
                (cite.get("source") or "") + (cite.get("citation") or ""),
                re.I,
            ):
                blob = (citation + " " + source).lower()
                if not any(
                    w in blob
                    for w in (
                        "census", "find a grave", "familysearch",
                        "obituar", "marriage", "cemetery", "news",
                    )
                ):
                    continue
            key = (url or "", re.sub(r"\s+", " ", (citation or source).lower())[:180])
            if key in seen[pid]:
                continue
            seen[pid].add(key)
            by_person[pid].append(
                {"fact": fact, "source": source, "citation": citation, "url": url}
            )
    return by_person


def collect_conflicts(data, included):
    by_person = defaultdict(list)
    seen = defaultdict(set)
    for _key, pid, item in iter_overlay_items(data):
        if pid not in included:
            continue
        for conf in item.get("conflicts") or []:
            if isinstance(conf, dict):
                text = conf.get("text") or conf.get("note") or conf.get("conflict") or ""
            else:
                text = str(conf)
            text = sanitize_text(text)
            if not text or looks_private_note(text):
                continue
            low = text.lower()
            if low in seen[pid]:
                continue
            seen[pid].add(low)
            by_person[pid].append(text)

    notes = (data.get("tree_notes") or {}).get("notes") or {}
    if isinstance(notes, dict):
        for pid, entries in notes.items():
            if pid not in included:
                continue
            if not isinstance(entries, list):
                entries = [entries]
            for entry in entries:
                raw = entry if isinstance(entry, str) else str(entry)
                if not re.search(r"conflict", raw, re.I):
                    continue
                if looks_private_note(raw):
                    continue
                text = sanitize_text(raw)
                if not text:
                    continue
                low = text.lower()
                if low in seen[pid]:
                    continue
                seen[pid].add(low)
                by_person[pid].append(text)
    return by_person


def collect_akas(people, data, included):
    akas = {}
    for pid in included:
        values = []
        person = people[pid]
        raw = person.get("aka") or []
        if isinstance(raw, str):
            raw = [raw]
        values.extend(raw)
        for _key, item_pid, item in iter_overlay_items(data):
            if item_pid != pid:
                continue
            extra = item.get("aka") or []
            if isinstance(extra, str):
                extra = [extra]
            values.extend(extra)
        clean = []
        seen = set()
        official = (person.get("name") or "").strip().lower()
        for val in values:
            val = sanitize_text(val)
            if not val:
                continue
            key = val.lower()
            if key == official or key in seen:
                continue
            seen.add(key)
            clean.append(val)
        if clean:
            akas[pid] = clean
    return akas


def collect_marriages(people, families, data, included):
    info = {}
    date_re = re.compile(
        r"(?:marr(?:ied|iage)|solemnized|license)\s*"
        r"(?:on\s+)?"
        r"(\d{1,2}\s+[A-Za-z]+\.?\s+\d{4}|[A-Za-z]+\.?\s+\d{1,2},?\s+\d{4}|\d{4})",
        re.I,
    )
    date_re2 = re.compile(
        r"(\d{1,2}\s+[A-Za-z]+\.?\s+\d{4}|[A-Za-z]+\.?\s+\d{1,2},?\s+\d{4})"
        r".{0,40}(?:marr(?:ied|iage)|solemnized)",
        re.I,
    )
    year_only = re.compile(r"\bmarriage\s+(?:in\s+)?(\d{4})\b", re.I)

    def consider(pid, blob):
        if pid not in included:
            return
        person = people.get(pid)
        if not person:
            return
        for fid in person.get("family_as_partner") or []:
            if fid not in families:
                continue
            text = sanitize_text(blob)
            if not text or looks_private_note(text):
                continue
            m = date_re.search(text) or date_re2.search(text) or year_only.search(text)
            if not m:
                continue
            shown = format_date(m.group(1))
            if not shown:
                continue
            prev = info.get(fid)
            if prev and len(prev.get("date") or "") >= len(shown):
                continue
            info[fid] = {"date": shown, "raw": text[:240]}

    for _key, pid, item in iter_overlay_items(data):
        for cite in item.get("citations") or []:
            if not isinstance(cite, dict):
                continue
            fact = str(cite.get("fact") or "")
            blob = " ".join(str(cite.get(k) or "") for k in ("fact", "source", "citation"))
            if re.search(r"marr", fact + blob, re.I):
                consider(pid, blob)
        for fact in item.get("facts") or []:
            if isinstance(fact, str) and re.search(r"marr", fact, re.I):
                consider(pid, fact)
    return info


def slugify(name, year=None):
    s = name.lower()
    s = s.replace("'", "").replace("\u2019", "")
    s = re.sub(r"[^a-z0-9]+", "-", s)
    s = s.strip("-")
    if year:
        s = f"{s}-{year}"
    return s or "person"


def build_records(people, families, gen, included, sides, citations, conflicts, akas, marriages):
    records = {}
    used_slugs = set()
    for pid in included:
        person = people[pid]
        birth_year = parse_year(person.get("birth_date"))
        death_year = parse_year(person.get("death_date"))
        slug = slugify(person.get("name") or pid, birth_year)
        if slug in used_slugs:
            slug = slugify(person.get("name") or pid, death_year or "x")
        base = slug
        n = 2
        while slug in used_slugs:
            slug = f"{base}-{n}"
            n += 1
        used_slugs.add(slug)
        records[pid] = {
            "id": pid,
            "slug": slug,
            "name": person.get("name") or "Unknown",
            "aka": akas.get(pid) or [],
            "birth_display": format_date(person.get("birth_date"), death=False),
            "death_display": format_date(person.get("death_date"), death=True),
            "birth_place": clean_place(person.get("birth_place")),
            "death_place": clean_place(person.get("death_place")),
            "burial": cemetery_name(person.get("burial_place")),
            "birth_year": birth_year,
            "death_year": death_year,
            "generation": included[pid]["generation"],
            "sides": sorted(sides.get(pid) or []),
            "citations": citations.get(pid) or [],
            "conflicts": conflicts.get(pid) or [],
        }
    return records


def years_label(rec):
    b = str(rec["birth_year"]) if rec["birth_year"] else ""
    d = str(rec["death_year"]) if rec["death_year"] else ""
    if b and d:
        return f"{b}\u2013{d}"
    if b:
        return f"b. {b}"
    if d:
        return f"d. {d}"
    return ""


def person_href(rec, from_dir="root"):
    if from_dir == "people":
        return f"{rec['slug']}.html"
    if from_dir == "charts":
        return f"../people/{rec['slug']}.html"
    return f"people/{rec['slug']}.html"


SITE_TITLE = "Chaney and O'Shea family tree"
FOOTER_PRIVACY = (
    "Living people and recent generations are omitted for privacy. "
    "Maintained by the Chaney family."
)

CSS = r"""
:root {
  --bg: #f3eee4;
  --paper: #fffaf1;
  --ink: #231c15;
  --muted: #5e564c;
  --rule: #d7ccb8;
  --accent: #7a3e2b;
  --link: #7a3e2b;
  --link-h: #4e2418;
  --chip: #efe6d6;
  --shadow: 0 1px 2px rgba(35, 28, 21, 0.06), 0 8px 24px rgba(35, 28, 21, 0.05);
}
* { box-sizing: border-box; }
html { font-size: 17px; }
body {
  margin: 0;
  background: var(--bg);
  color: var(--ink);
  font-family: "Iowan Old Style", "Palatino Linotype", Palatino, Georgia, "Times New Roman", serif;
  line-height: 1.55;
  min-height: 100vh;
  display: flex;
  flex-direction: column;
}
a { color: var(--link); text-decoration-thickness: 1px; text-underline-offset: 3px; }
a:hover { color: var(--link-h); }
.wrap { width: min(1080px, calc(100% - 2rem)); margin: 0 auto; }
header.site {
  background: #2b2119;
  color: #f6efe3;
  padding: 1rem 0;
}
header.site a { color: #f6efe3; text-decoration: none; }
header.site a:hover { color: #fff; }
header.site .wrap {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 1rem;
  flex-wrap: wrap;
}
header.site .brand { font-size: 1.05rem; letter-spacing: 0.02em; }
header.site nav { display: flex; gap: 1.1rem; font-family: system-ui, sans-serif; font-size: 0.88rem; }
main { flex: 1; padding: 2rem 0 3rem; }
h1, h2, h3 { font-weight: 600; letter-spacing: -0.01em; line-height: 1.2; }
h1 { font-size: clamp(1.8rem, 3vw, 2.4rem); margin: 0 0 0.6rem; }
h2 { font-size: 1.35rem; margin: 2rem 0 0.8rem; }
h3 { font-size: 1.05rem; margin: 1.2rem 0 0.4rem; }
.lede { font-size: 1.12rem; max-width: 42em; color: var(--ink); }
.muted { color: var(--muted); }
.note {
  background: var(--chip);
  border-left: 3px solid var(--accent);
  padding: 0.7rem 1rem;
  margin: 1.4rem 0;
}
footer.site {
  border-top: 1px solid var(--rule);
  padding: 1.4rem 0 2rem;
  color: var(--muted);
  font-family: system-ui, sans-serif;
  font-size: 0.86rem;
}
.sides { display: grid; grid-template-columns: 1fr 1fr; gap: 1.25rem; margin-top: 2rem; }
@media (max-width: 740px) { .sides { grid-template-columns: 1fr; } }
.card {
  background: var(--paper);
  border: 1px solid var(--rule);
  border-radius: 10px;
  padding: 1.2rem 1.25rem 1.3rem;
  box-shadow: var(--shadow);
}
.card h2 { margin-top: 0; }
.plist { list-style: none; padding: 0; margin: 0.4rem 0 1rem; }
.plist li { padding: 0.35rem 0; border-top: 1px solid var(--rule); }
.plist li:first-child { border-top: 0; }
.years { color: var(--muted); font-variant-numeric: tabular-nums; padding-left: 0.35rem; }
.person-head .years-lg {
  color: var(--muted);
  font-size: 1.15rem;
  margin: 0 0 0.8rem;
  font-variant-numeric: tabular-nums;
}
.aka { margin: 0 0 1rem; color: var(--muted); font-style: italic; }
dl.facts { margin: 0; }
dl.facts div {
  display: grid;
  grid-template-columns: 7rem 1fr;
  gap: 0.4rem 1rem;
  padding: 0.4rem 0;
  border-top: 1px solid var(--rule);
}
dl.facts div:first-child { border-top: 0; }
dl.facts dt {
  color: var(--muted);
  font-family: system-ui, sans-serif;
  font-size: 0.82rem;
  text-transform: uppercase;
  letter-spacing: 0.06em;
  padding-top: 0.2rem;
}
dl.facts dd { margin: 0; }
.section { margin-top: 1.8rem; }
.sources { padding-left: 1.2rem; }
.sources li, .conflicts li { margin: 0.4rem 0; }
.search {
  width: 100%;
  font: inherit;
  font-family: system-ui, sans-serif;
  padding: 0.7rem 0.85rem;
  border: 1px solid var(--rule);
  border-radius: 8px;
  background: var(--paper);
  margin: 0.6rem 0 1.2rem;
}
.filters { display: flex; gap: 0.6rem; flex-wrap: wrap; margin-bottom: 0.8rem; font-family: system-ui, sans-serif; font-size: 0.88rem; }
.filters button {
  background: var(--paper);
  border: 1px solid var(--rule);
  border-radius: 999px;
  padding: 0.25rem 0.75rem;
  cursor: pointer;
  font: inherit;
  color: var(--ink);
}
.filters button[aria-pressed="true"] { background: #2b2119; color: #f6efe3; border-color: #2b2119; }
.letter { margin-top: 1.4rem; color: var(--accent); }
.index-list { list-style: none; padding: 0; margin: 0; }
.index-list li {
  border-top: 1px solid var(--rule);
  padding: 0.35rem 0;
  display: flex;
  justify-content: space-between;
  gap: 1rem;
  flex-wrap: wrap;
}
.side-tag {
  font-family: system-ui, sans-serif;
  font-size: 0.75rem;
  color: var(--muted);
  letter-spacing: 0.04em;
  text-transform: uppercase;
}
.pedigree-wrap { overflow-x: auto; padding: 0.5rem 0 1rem; }
.node { display: flex; align-items: center; gap: 1.15rem; }
.node + .node { margin-top: 0.7rem; }
.who {
  background: var(--paper);
  border: 1px solid var(--rule);
  border-radius: 8px;
  padding: 0.55rem 0.75rem;
  min-width: 12.5rem;
  max-width: 16rem;
  box-shadow: var(--shadow);
  flex: 0 0 auto;
}
.who a { text-decoration: none; color: var(--ink); }
.who a:hover { color: var(--accent); }
.who .n { display: block; font-weight: 600; }
.who .y { display: block; color: var(--muted); font-size: 0.88rem; font-variant-numeric: tabular-nums; }
.parents {
  display: flex;
  flex-direction: column;
  justify-content: center;
  gap: 0.7rem;
  border-left: 1px solid var(--rule);
  padding-left: 1.15rem;
}
.couple-block { margin: 2rem 0 2.5rem; }
.couple-block h2 { margin-bottom: 0.3rem; }
.desc-note { font-size: 0.92rem; color: var(--muted); margin: 0.8rem 0 0; }
.crumb { font-family: system-ui, sans-serif; font-size: 0.85rem; color: var(--muted); margin-bottom: 1rem; }
.crumb a { color: var(--muted); }
.empty { color: var(--muted); font-style: italic; }
@media (max-width: 600px) {
  dl.facts div { grid-template-columns: 1fr; gap: 0.15rem; }
  .who { min-width: 10.5rem; }
}
"""

JS_SEARCH = r"""
(function () {
  const input = document.getElementById("q");
  const buttons = document.querySelectorAll("[data-side]");
  const items = Array.from(document.querySelectorAll("[data-name]"));
  const empty = document.getElementById("no-results");
  let side = "all";
  function norm(s) { return (s || "").toLowerCase(); }
  function apply() {
    const q = norm(input && input.value);
    let shown = 0;
    items.forEach(function (li) {
      const nameOk = !q || norm(li.getAttribute("data-name")).indexOf(q) !== -1
        || norm(li.getAttribute("data-aka")).indexOf(q) !== -1;
      const sides = (li.getAttribute("data-sides") || "");
      const sideOk = side === "all" || sides.indexOf(side) !== -1;
      const on = nameOk && sideOk;
      li.hidden = !on;
      if (on) shown += 1;
    });
    document.querySelectorAll("[data-letter-group]").forEach(function (group) {
      const any = Array.from(group.querySelectorAll("[data-name]")).some(function (li) { return !li.hidden; });
      group.hidden = !any;
    });
    if (empty) empty.hidden = shown !== 0;
  }
  if (input) input.addEventListener("input", apply);
  buttons.forEach(function (btn) {
    btn.addEventListener("click", function () {
      side = btn.getAttribute("data-side");
      buttons.forEach(function (b) { b.setAttribute("aria-pressed", b === btn ? "true" : "false"); });
      apply();
    });
  });
})();
"""


def page_shell(title, body, *, rel_prefix, active=None):
    nav = [
        ("Home", f"{rel_prefix}index.html", "home"),
        ("People", f"{rel_prefix}people/index.html", "people"),
        ("Chaney side", f"{rel_prefix}charts/chaney.html", "chaney"),
        ("O'Shea side", f"{rel_prefix}charts/oshea.html", "oshea"),
    ]
    links = []
    for label, href, key in nav:
        cur = ' aria-current="page"' if key == active else ""
        links.append(f'<a href="{e(href)}"{cur}>{e(label)}</a>')
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="robots" content="noindex">
  <title>{e(title)}</title>
  <link rel="stylesheet" href="{e(rel_prefix)}css/site.css">
</head>
<body>
  <header class="site">
    <div class="wrap">
      <a class="brand" href="{e(rel_prefix)}index.html">{e(SITE_TITLE)}</a>
      <nav>{"".join(links)}</nav>
    </div>
  </header>
  <main>
    <div class="wrap">
{body}
    </div>
  </main>
  <footer class="site">
    <div class="wrap">
      <p>{e(FOOTER_PRIVACY)}</p>
    </div>
  </footer>
</body>
</html>
"""


def render_home(records, included):
    def cards(pairs):
        items = []
        for pid, _name in pairs:
            rec = records[pid]
            y = years_label(rec)
            items.append(
                f'<li><a href="{e(person_href(rec))}">{e(rec["name"])}</a>'
                f'{f"<span class=years>{e(y)}</span>" if y else ""}</li>'
            )
        return "\n".join(items)

    n = len(records)
    body = f"""
      <h1>Earlier generations of a Chaney family and an O'Shea family</h1>
      <p class="lede">This site starts at the grandparents' generation and works backward. It covers a Chaney family with roots in Bell County, Texas, and an O'Shea family from Toledo and Cleveland, Ohio. Living people and more recent generations are not shown.</p>
      <p class="muted">{n} people are included here. Each person page has parents, spouses, children who also appear on this site, the facts that can be shared, and public source links when we have them.</p>
      <div class="sides">
        <section class="card">
          <h2>Chaney side</h2>
          <p class="muted">Four grandparents, Bell County, Texas.</p>
          <ul class="plist">
            {cards(CHANEY_GRANDPARENTS)}
          </ul>
          <p><a href="charts/chaney.html">View the Chaney ancestor charts</a></p>
        </section>
        <section class="card">
          <h2>O'Shea side</h2>
          <p class="muted">Four grandparents, Toledo and Cleveland, Ohio.</p>
          <ul class="plist">
            {cards(OSHEA_GRANDPARENTS)}
          </ul>
          <p><a href="charts/oshea.html">View the O'Shea ancestor charts</a></p>
        </section>
      </div>
      <p class="note">Descendants of these grandparents are not shown. So are any people who may still be living.</p>
      <p><a href="people/index.html">Browse or search everyone on this site</a></p>
"""
    return page_shell(SITE_TITLE, body, rel_prefix="", active="home")


def fact_line(date_s, place_s):
    parts = [p for p in (date_s, place_s) if p]
    return ", ".join(parts)


def render_person(rec, records, people, families, included, marriages, from_prefix="../"):
    pid = rec["id"]
    rows = []
    born = fact_line(rec["birth_display"], rec["birth_place"])
    if born:
        rows.append(("Born", born))
    died = fact_line(rec["death_display"], rec["death_place"])
    if died:
        rows.append(("Died", died))
    if rec["burial"]:
        rows.append(("Buried", rec["burial"]))

    person = people[pid]
    marriage_lines = []
    has_excluded_children = False
    included_children = []
    spouses = []
    for fid in person.get("family_as_partner") or []:
        fam = families.get(fid)
        if not fam:
            continue
        partners = [
            p for p in (fam.get("husbands") or []) + (fam.get("wives") or []) if p != pid
        ]
        for sp in partners:
            if sp in records:
                spouses.append(sp)
                date_s = (marriages.get(fid) or {}).get("date") or ""
                if date_s:
                    marriage_lines.append((sp, date_s))
        for ch in fam.get("children") or []:
            if ch in records:
                included_children.append(ch)
            else:
                has_excluded_children = True

    for sp, date_s in marriage_lines:
        rows.append(("Married", f"{date_s}, to {records[sp]['name']}"))

    facts = "\n".join(f"<div><dt>{e(k)}</dt><dd>{e(v)}</dd></div>" for k, v in rows)
    if not facts:
        facts = '<div><dt></dt><dd class="empty">No public facts recorded yet.</dd></div>'

    def plist(pids, empty=""):
        if not pids:
            return f'<p class="empty">{e(empty)}</p>' if empty else ""
        uniq = []
        seen = set()
        for p in pids:
            if p in seen or p not in records:
                continue
            seen.add(p)
            uniq.append(p)
        uniq.sort(key=lambda p: (records[p]["birth_year"] or 9999, records[p]["name"]))
        bits = []
        for p in uniq:
            r = records[p]
            y = years_label(r)
            bits.append(
                f'<li><a href="{e(r["slug"])}.html">{e(r["name"])}</a>'
                f'{f"<span class=years>{e(y)}</span>" if y else ""}</li>'
            )
        return "<ul class='plist'>" + "".join(bits) + "</ul>"

    parents = parents_of(pid, people, families)
    sibs = siblings_of(pid, people, families)
    family_blocks = [
        "<h2>Family</h2>",
        "<h3>Parents</h3>",
        plist(parents, "Parents are not recorded on this site."),
        "<h3>Siblings</h3>",
        plist(sibs, "No siblings are listed on this site."),
        "<h3>Spouse</h3>" if len(spouses) <= 1 else "<h3>Spouses</h3>",
        plist(spouses, "No spouse is listed on this site."),
        "<h3>Children</h3>",
    ]
    if included_children:
        family_blocks.append(plist(included_children))
        if has_excluded_children:
            family_blocks.append('<p class="desc-note">Some descendants are not shown.</p>')
    elif has_excluded_children:
        family_blocks.append('<p class="desc-note">Descendants not shown.</p>')
    else:
        family_blocks.append('<p class="empty">No children are listed on this site.</p>')

    conflict_html = ""
    if rec["conflicts"]:
        items = "".join(f"<li>{e(c)}</li>" for c in rec["conflicts"])
        conflict_html = (
            f'<div class="section"><h2>Conflicts noted</h2>'
            f'<ul class="conflicts">{items}</ul></div>'
        )

    sources_html = ""
    if rec["citations"]:
        items = []
        for c in rec["citations"]:
            label = c["citation"] or c["source"]
            prefix = f"{c['fact']}: " if c["fact"] and c["fact"].lower() not in label.lower() else ""
            if c["url"]:
                items.append(
                    f'<li>{e(prefix)}{e(label)} '
                    f'<a href="{e(c["url"])}" rel="noopener noreferrer">{e(c["url"])}</a></li>'
                )
            else:
                items.append(f"<li>{e(prefix)}{e(label)}</li>")
        sources_html = f'<div class="section"><h2>Sources</h2><ol class="sources">{"".join(items)}</ol></div>'

    aka = ""
    if rec["aka"]:
        aka = f'<p class="aka">Also known as {e(", ".join(rec["aka"]))}</p>'

    y = years_label(rec)
    labels = []
    if "chaney" in rec["sides"]:
        labels.append("Chaney side")
    if "oshea" in rec["sides"]:
        labels.append("O'Shea side")
    side = f'<p class="side-tag">{e(" · ".join(labels))}</p>' if labels else ""

    body = f"""
      <p class="crumb"><a href="../index.html">Home</a> · <a href="index.html">People</a></p>
      <article class="person-head">
        {side}
        <h1>{e(rec["name"])}</h1>
        <p class="years-lg">{e(y) if y else ""}</p>
        {aka}
      </article>
      <div class="card">
        <h2>Facts</h2>
        <dl class="facts">{facts}</dl>
      </div>
      <div class="section card">
        {"".join(family_blocks)}
      </div>
      {conflict_html}
      {sources_html}
"""
    title = rec["name"] + (f" ({y})" if y else "")
    return page_shell(f"{title} — {SITE_TITLE}", body, rel_prefix=from_prefix, active="people")


def render_people_index(records):
    items = sorted(
        records.values(),
        key=lambda r: (r["name"].split()[-1].lower(), r["name"].lower(), r["birth_year"] or 0),
    )
    groups = defaultdict(list)
    for rec in items:
        surname = rec["name"].split()[-1]
        letter = re.sub(r"[^A-Za-z]", "", surname)[:1].upper() or "#"
        groups[letter].append(rec)

    chunks = []
    for letter in sorted(groups, key=lambda x: (x == "#", x)):
        rows = []
        for rec in groups[letter]:
            y = years_label(rec)
            aka = " ".join(rec["aka"])
            sides = " ".join(rec["sides"])
            side_label = []
            if "chaney" in rec["sides"]:
                side_label.append("Chaney")
            if "oshea" in rec["sides"]:
                side_label.append("O'Shea")
            rows.append(
                f'<li data-name="{e(rec["name"])}" data-aka="{e(aka)}" data-sides="{e(sides)}">'
                f'<a href="{e(rec["slug"])}.html">{e(rec["name"])}</a>'
                f'{f"<span class=years>{e(y)}</span>" if y else ""}'
                f'<span class="side-tag">{e(" · ".join(side_label))}</span>'
                f"</li>"
            )
        chunks.append(
            f'<div data-letter-group="{e(letter)}"><h2 class="letter">{e(letter)}</h2>'
            f'<ul class="index-list">{"".join(rows)}</ul></div>'
        )

    body = f"""
      <h1>People</h1>
      <p class="muted">{len(records)} people, grandparents' generation and earlier.</p>
      <label for="q" class="muted">Search by name</label>
      <input class="search" id="q" type="search" placeholder="Start typing a name" autocomplete="off">
      <div class="filters">
        <button type="button" data-side="all" aria-pressed="true">All</button>
        <button type="button" data-side="chaney" aria-pressed="false">Chaney side</button>
        <button type="button" data-side="oshea" aria-pressed="false">O'Shea side</button>
      </div>
      <p id="no-results" hidden class="empty">No names match that search.</p>
      {"".join(chunks)}
      <script src="../js/search.js"></script>
"""
    return page_shell(f"People — {SITE_TITLE}", body, rel_prefix="../", active="people")


def render_pedigree_node(pid, records, people, families, included, depth, max_depth=5):
    if pid not in records:
        return ""
    rec = records[pid]
    y = years_label(rec)
    card = (
        f'<div class="who"><a href="{e(person_href(rec, "charts"))}">'
        f'<span class="n">{e(rec["name"])}</span>'
        f'<span class="y">{e(y)}</span></a></div>'
    )
    if depth >= max_depth:
        return f'<div class="node">{card}</div>'
    pars = [p for p in parents_of(pid, people, families) if p in records]
    if not pars:
        return f'<div class="node">{card}</div>'
    person_fams = people[pid].get("family_as_child") or []
    ordered = []
    if person_fams and person_fams[0] in families:
        fam = families[person_fams[0]]
        ordered = [p for p in (fam.get("husbands") or []) + (fam.get("wives") or []) if p in records]
    if not ordered:
        ordered = pars
    inner = "".join(
        render_pedigree_node(p, records, people, families, included, depth + 1, max_depth)
        for p in ordered
    )
    return f'<div class="node">{card}<div class="parents">{inner}</div></div>'


def render_chart_page(side, title, couples, records, people, families, included):
    blocks = []
    for hus, wife in couples:
        recs = [records[p] for p in (hus, wife) if p in records]
        heading = " and ".join(r["name"] for r in recs)
        years = " · ".join(years_label(r) for r in recs if years_label(r))
        trees = []
        for pid in (hus, wife):
            if pid not in records:
                continue
            trees.append(
                "<h3>" + e(records[pid]["name"]) + "</h3>"
                + '<div class="pedigree-wrap">'
                + render_pedigree_node(pid, records, people, families, included, 0)
                + "</div>"
            )
        blocks.append(
            f'<section class="couple-block card"><h2>{e(heading)}</h2>'
            f'<p class="muted">{e(years)}</p>'
            f'<p class="desc-note">Descendants not shown. Ancestors fan out to the right; scroll sideways on a small screen.</p>'
            + "".join(trees)
            + "</section>"
        )

    intro = {
        "chaney": "Ancestor charts for the four Chaney-side grandparents. The charts begin with John Bishop Chaney, Rebecca Quine, Floyd Ellis Willis, and Edna Garrett.",
        "oshea": "Ancestor charts for the four O'Shea-side grandparents. The charts begin with Edward Aloysius O'Shea, Gertrude Louise Phelan, John Vincent McKeown, and Mildred Cecilia Blaine.",
    }[side]
    body = f"""
      <p class="crumb"><a href="../index.html">Home</a></p>
      <h1>{e(title)}</h1>
      <p class="lede">{e(intro)}</p>
      {"".join(blocks)}
"""
    return page_shell(f"{title} — {SITE_TITLE}", body, rel_prefix="../", active=side)


README = """# Family tree site

This is a static site for earlier generations of a Chaney family and an O'Shea family. It is meant to be served from the `family-tree` repository on GitHub Pages at:

https://rmctx.github.io/family-tree

The published pages start at the grandparents' generation and go backward. Living people and later generations are left out on purpose. Search engines are asked not to index the site (`noindex` on every page, and a `robots.txt` that disallows all).

## What's in this folder

- `index.html` — home page, with both family sides
- `people/` — an index and one page for each person
- `charts/` — ancestor charts for each side
- `css/` and `js/` — stylesheet and the people-page search
- `robots.txt`
- `build.py` — rebuilds the pages from a local tree export

## How to rebuild after the tree is updated

The raw family-tree export is not kept in this repository. It has later generations and private research notes, so it should stay off GitHub.

1. Copy the latest `family-tree.html` to a local folder outside this repo. The usual working copy lives next to this folder as `family-tree-site-src/family-tree.html`.
2. From this folder, run:

       python3 build.py

   Or point the script at another copy:

       python3 build.py --source /path/to/family-tree.html

3. Look over the home page, a few person pages, and the charts. The script prints how many people were included and excluded.
4. Commit the changed pages and push to the `family-tree` repo when you are ready to publish.

The script does not create the GitHub repository or push anything. Pages are written so that relative links work under `/family-tree/`.

## Privacy rules the build applies

- Only the grandparents' generation and older are included.
- Anyone who may still be living (born after 1926 with no death record, or no usable dates in a recent generation) is left out.
- Social Security numbers, causes of death, street addresses, cemetery plot numbers, vital-record certificate numbers, and private Ancestry or FamilySearch person links are stripped.
- For deaths in 2001 or later, only the year is shown.
- The footer states that living people and recent generations are omitted, and that the site is maintained by the Chaney family. There is no email or phone number on the site.
"""

ROBOTS = """User-agent: *
Disallow: /
"""

GITIGNORE = """__pycache__/
*.pyc
.DS_Store
"""


def write_site(out_dir: Path, records, people, families, included, excluded, gen, marriages, report_path: Path):
    if out_dir.exists():
        for rel in (
            "index.html", "robots.txt", "README.md", ".nojekyll", ".gitignore",
            "people", "charts", "css", "js", "data",
        ):
            path = out_dir / rel
            if path.is_file():
                path.unlink()
            elif path.is_dir():
                shutil.rmtree(path)

    (out_dir / "css").mkdir(parents=True, exist_ok=True)
    (out_dir / "js").mkdir(parents=True, exist_ok=True)
    (out_dir / "people").mkdir(parents=True, exist_ok=True)
    (out_dir / "charts").mkdir(parents=True, exist_ok=True)
    (out_dir / "data").mkdir(parents=True, exist_ok=True)

    (out_dir / "css" / "site.css").write_text(CSS, encoding="utf-8")
    (out_dir / "js" / "search.js").write_text(JS_SEARCH, encoding="utf-8")
    (out_dir / "robots.txt").write_text(ROBOTS, encoding="utf-8")
    (out_dir / ".nojekyll").write_text("", encoding="utf-8")
    (out_dir / ".gitignore").write_text(GITIGNORE, encoding="utf-8")
    (out_dir / "README.md").write_text(README, encoding="utf-8")
    (out_dir / "index.html").write_text(render_home(records, included), encoding="utf-8")
    (out_dir / "people" / "index.html").write_text(render_people_index(records), encoding="utf-8")
    (out_dir / "charts" / "chaney.html").write_text(
        render_chart_page(
            "chaney", "Chaney side", CHANEY_COUPLES,
            records, people, families, included,
        ),
        encoding="utf-8",
    )
    (out_dir / "charts" / "oshea.html").write_text(
        render_chart_page(
            "oshea", "O'Shea side", OSHEA_COUPLES,
            records, people, families, included,
        ),
        encoding="utf-8",
    )

    for pid, rec in records.items():
        path = out_dir / "people" / f"{rec['slug']}.html"
        path.write_text(
            render_person(rec, records, people, families, included, marriages),
            encoding="utf-8",
        )

    public = []
    for rec in sorted(records.values(), key=lambda r: r["name"].lower()):
        public.append(
            {
                "name": rec["name"],
                "slug": rec["slug"],
                "years": years_label(rec),
                "sides": rec["sides"],
                "aka": rec["aka"],
            }
        )
    (out_dir / "data" / "people.json").write_text(
        json.dumps(public, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    write_report(report_path, people, families, records, included, excluded, gen)


def write_report(report_path, people, families, records, included, excluded, gen):
    chaney = [pid for pid, rec in records.items() if "chaney" in rec["sides"]]
    oshea = [pid for pid, rec in records.items() if "oshea" in rec["sides"]]
    both = [pid for pid in chaney if pid in oshea]
    reason_groups = defaultdict(list)
    for pid, info in excluded.items():
        primary = info["reasons"][0]
        reason_groups[primary].append(info)

    unknown = []
    for pid, rec in records.items():
        if rec["birth_year"] is None:
            unknown.append((rec["generation"], rec["name"], rec["death_display"] or "no death date"))

    lines = []
    lines.append("Family tree public site — build report")
    lines.append(
        f"Source snapshot used: family-tree.html with {len(people)} people, {len(families)} families."
    )
    lines.append(f"Included: {len(records)}")
    lines.append(f"  Chaney side: {len(chaney)}")
    lines.append(f"  O'Shea side: {len(oshea)}")
    lines.append(f"  Both sides: {len(both)}")
    lines.append(f"Excluded: {len(excluded)}")
    for reason, items in sorted(reason_groups.items()):
        lines.append(f"  {reason}: {len(items)}")
        for info in sorted(items, key=lambda x: x["name"])[:80]:
            g = info["generation"]
            if g is None:
                gshow = "unassigned"
            elif g == 0:
                gshow = "gen 0"
            else:
                gshow = f"gen {g:+d}"
            lines.append(
                f"    - {info['name']} ({gshow}; b={info['birth'] or '?'}; "
                f"d={info['death'] or '?'}; reasons={','.join(info['reasons'])})"
            )
        if len(items) > 80:
            lines.append(f"    ... and {len(items) - 80} more")
    lines.append("")
    lines.append("Included people with no parsed birth year (judgment calls):")
    if not unknown:
        lines.append("  none")
    for g, name, death in sorted(unknown, key=lambda x: (x[0], x[1])):
        lines.append(f"  gen {g}: {name} (death: {death})")
    lines.append("")
    lines.append("Root grandparents included:")
    for pid, name in CHANEY_GRANDPARENTS + OSHEA_GRANDPARENTS:
        rec = records.get(pid)
        lines.append(f"  {name}: {'YES ' + years_label(rec) if rec else 'MISSING'}")
    report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(report_path.read_text(encoding="utf-8"))


def main(argv=None):
    parser = argparse.ArgumentParser(description="Build the public family-tree site.")
    parser.add_argument("--source", type=Path, default=None, help="Path to family-tree.html")
    parser.add_argument("--out", type=Path, default=None, help="Output folder")
    parser.add_argument(
        "--report",
        type=Path,
        default=Path("/workspace/family-tree-site-build-report.txt"),
        help="Where to write the inclusion report (kept outside the site folder).",
    )
    args = parser.parse_args(argv)

    source = args.source or Path(os.environ.get("FAMILY_TREE_SOURCE") or default_source_path())
    out_dir = (args.out or Path(__file__).resolve().parent).resolve()
    if not source.exists():
        raise SystemExit(f"Source not found: {source}")

    print(f"Reading {source}")
    data, people, families = load_tree(source)
    check_roots(people)
    gen = assign_generations(people, families)
    included, excluded = classify_people(people, families, gen)
    sides = {pid: sides_for(pid, people, families, included) for pid in included}
    citations = collect_citations(data)
    citations = {pid: citations.get(pid, []) for pid in included}
    conflicts = collect_conflicts(data, included)
    akas = collect_akas(people, data, included)
    marriages = collect_marriages(people, families, data, included)
    records = build_records(
        people, families, gen, included, sides, citations, conflicts, akas, marriages
    )
    records = scrub_records_of_unpublished_names(
        records, people, families, included, excluded
    )
    write_site(out_dir, records, people, families, included, excluded, gen, marriages, args.report)
    print(f"Wrote {len(records)} person pages to {out_dir}")


if __name__ == "__main__":
    main()
