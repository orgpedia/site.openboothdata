#!/usr/bin/env python3
"""Build the Open Booth Data site (openboothdata.orgpedia.in) from the state repositories in ~/orgpedia/ec-form20.

One mark per election covers both datasets, Form 20 (votes by polling station) and the list of polling stations, on
one ladder: not collected, some Form 20s, every Form 20, every Form 20 and the polling-station list, being read,
ready to use. Each state's page has the details: constituencies covered, files, how hard they are to read, the
lists, and what has been read.

It reads, for each <code>-form20 repository beside this one (the --root folder):
    import/infos/<code>/form20/<election>/downloadinfos.jsonl    each Form 20: on disk or not, its size
    import/infos/<code>/pslists/<list>/{url,download}infos.jsonl  each polling-station list, its title and files
    import/<kind>/<code>/...                                      the files, to see how hard they are to read
    flow/form20/build_doc_/output/*.status.json                   what has been read, and whether it checks
and writes the site into --out (docs/, which GitHub Pages serves). What it learns from the files themselves (text or
scanned, stations in a list) is kept in src/cache.json, by record key, so a later build needs only the infos.

    make            # or: python3 src/build.py --root .. --out docs

Only the Python standard library is needed, and poppler's pdffonts and pdftotext for new files.
"""
import argparse
import html
import json
import os
import re
import shutil
import sys
import time
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")
SRC = Path(__file__).resolve().parent
ASSETS = SRC / "assets"
CACHE_FILE = SRC / "cache.json"
FILE_EXT = {".pdf", ".xls", ".xlsx", ".zip"}
ROOT = SRC.parent.parent       # set by --root
OUT = SRC.parent / "docs"      # set by --out
OLD_DATA = None                # set by --old-data: data_ec_form20, while it is still around

STATES = {
    "ap": ("Andhra Pradesh", "state"), "ar": ("Arunachal Pradesh", "state"), "as": ("Assam", "state"),
    "br": ("Bihar", "state"), "cg": ("Chhattisgarh", "state"), "ga": ("Goa", "state"),
    "guj": ("Gujarat", "state"), "hr": ("Haryana", "state"), "hp": ("Himachal Pradesh", "state"),
    "jh": ("Jharkhand", "state"), "kar": ("Karnataka", "state"), "kl": ("Kerala", "state"),
    "mp": ("Madhya Pradesh", "state"), "mah": ("Maharashtra", "state"), "mn": ("Manipur", "state"),
    "ml": ("Meghalaya", "state"), "mz": ("Mizoram", "state"), "nl": ("Nagaland", "state"),
    "od": ("Odisha", "state"), "pb": ("Punjab", "state"), "rj": ("Rajasthan", "state"),
    "sk": ("Sikkim", "state"), "tn": ("Tamil Nadu", "state"), "tel": ("Telangana", "state"),
    "tr": ("Tripura", "state"), "up": ("Uttar Pradesh", "state"), "uk": ("Uttarakhand", "state"),
    "wb": ("West Bengal", "state"),
    "an": ("Andaman & Nicobar Islands", "ut"), "ch": ("Chandigarh", "ut"),
    "dd": ("Dadra & Nagar Haveli and Daman & Diu", "ut"), "dl": ("Delhi", "ut"),
    "jk": ("Jammu & Kashmir", "ut"), "la": ("Ladakh", "ut"), "ld": ("Lakshadweep", "ut"), "py": ("Puducherry", "ut"),
}
# Union territories without an assembly: Lok Sabha only.
NO_ASSEMBLY = {"an", "ch", "dd", "ld", "la"}

# What we know about gaps, shown beside the state. Edit freely.
NOTES = {
    "ap": "Lok Sabha 2004 and 2009 failed because ceoandhra.nic.in was not answering; re-run to retry.",
    "kl": "Assembly 2016 failed because the Kerala CEO file server was not answering; re-run to retry.",
    "od": "Most 2004 links on the CEO site are dead (404).",
    "tn": "Lok Sabha 2004 links on the CEO site are dead (404).",
    "as": "A few links on the CEO site are dead (404).",
    "ar": "Assembly 2024 files all return 404: to be checked.",
    "nl": "The download found no files this time, though an earlier trial listed 252: to be checked.",
    "hp": "The CEO site could not be reached.",
    "mah": "Counted from mah-form20's import/ (its downloads moved there).",
    "up": "Only Lok Sabha 2024 is on disk so far.",
}


# Polling stations: what each state's download_polling_stations.py gets ("csv": CSV + PDFs,
# "pdf": PDFs only), or why there is no script.
PS_SOURCE = {
    "od": ("csv", "GIS map service, with latitude and longitude"), "tn": ("csv", "dated lists 2021–2026, Lok Sabha 2024, 2019 and assembly 2016"),
    "kl": ("csv", "web pages per constituency"), "pb": ("csv", "PDF per constituency"),
    "as": ("csv", "assembly election 2026 (Excel file)"), "dl": ("csv", "web form by district"),
    "tel": ("csv", "web form by district and constituency"), "nl": ("csv", "PDF per district"),
    "cg": ("csv", "2026 state-wide PDF and the Lok Sabha 2024 list"), "ga": ("csv", "one web table per roll publication"),
    "sk": ("csv", "one list per roll, 2019–2026, and the 2024 general election"), "ch": ("csv", "2027 web table and draft, and the 2024 PDF"), "ld": ("csv", "web table and the 2024 PDF"),
    "guj": ("csv", "web form by constituency"),
    "up": ("pdf", "district websites; Hindi in a legacy font or scanned"),
    "uk": ("pdf", "2026, Lok Sabha 2024 and yearly lists 2015–2024; Hindi in a legacy font"),
    "mp": ("pdf", "list 2025-26, PDF per constituency; Hindi in a legacy font"),
    "mn": ("pdf", "PDF per constituency; scanned"), "dd": ("pdf", "2015 list only; scanned"),
    "rj": ("none", "the list is behind a CAPTCHA"),
    "br": ("none", "the list's link on the CEO site is broken (404)"),
    "wb": ("none", "the CEO search page does not load"), "ap": ("none", "the CEO map service is down (503)"),
    "hp": ("none", "the CEO site cannot be reached"), "kar": ("none", "only Legislative Council lists are published"),
    "jh": ("none", "only the 2003 list is published"), "ar": ("none", "only the 2006 roll is published"),
    "hr": ("none", "no list published"), "jk": ("none", "no list published"), "ml": ("none", "no list published"),
    "mz": ("none", "no list published"), "tr": ("none", "no list published"), "py": ("none", "no list published"),
    "an": ("none", "no list published"), "la": ("none", "not looked at yet"), "mah": ("xlsx", "the CEO's list page, an Excel list per constituency (download_ps)"),
}



def fmt(n):
    return f"{n:,}"


def gb(b):
    return f"{b / 1e9:.1f} GB" if b >= 1e9 else f"{b / 1e6:.0f} MB"


def year_key(y):
    return (0, int(y)) if y.isdigit() else (1, y)


# ----------------------------------------------------------------- what each state is (December 20)
# The CEO's site and its Form 20 page, from each state's download_pdfs.py (the page the downloads were read from)
CEO = {
    "la": ("https://ceo.ladakh.gov.in", ""),
    "an": ("https://old.eci.gov.in/statistical-report/link-to-form-20/", "ECI (no CEO site of its own)"),
    "ap": ("https://ceoandhra.nic.in", "https://ceoandhra.nic.in/ceoap_new/ceo/form20_ac.html"),
    "ar": ("https://ceoarunachal.nic.in", "https://ceoarunachal.nic.in/"),
    "as": ("https://ceoassam.nic.in", "https://ceoassam.nic.in/form-20-ps-wise-final-result.html"),
    "br": ("https://ceoelection.bihar.gov.in", "https://ceoelection.bihar.gov.in/form_20.html"),
    "cg": ("https://ceochhattisgarh.nic.in", "https://ceochhattisgarh.nic.in/hi/Election_hi.html"),
    "ch": ("https://ceochandigarh.gov.in", "https://ceochandigarh.gov.in/"),
    "dd": ("https://ceodaman.nic.in", "https://ceodaman.nic.in/Form20.aspx"),
    "dl": ("https://ceodelhi.gov.in", "https://ceodelhi.gov.in/"),
    "ga": ("https://ceo.goa.gov.in", "https://ceo.goa.gov.in/form-20/"),
    "guj": ("https://ceo.gujarat.gov.in", "https://ceo.gujarat.gov.in/Home/ElectionResult"),
    "hp": ("https://himachal.nic.in", ""),
    "hr": ("https://ceoharyana.gov.in", "https://ceoharyana.gov.in/WebCMS/Start/1449"),
    "jh": ("https://ceojh.jharkhand.gov.in", "https://ceojh.jharkhand.gov.in/linkinfo/Past_election.aspx"),
    "jk": ("https://ceojk.nic.in", "https://ceojk.nic.in/Form-20.htm"),
    "kar": ("https://ceo.karnataka.gov.in", "https://ceo.karnataka.gov.in/285/form-20/en"),
    "kl": ("https://www.ceo.kerala.gov.in", "https://www.ceo.kerala.gov.in/elections"),
    "ld": ("https://ceolakshadweep.gov.in", "https://ceolakshadweep.gov.in/Users/lok_sabha_election_24"),
    "mah": ("https://ceoelection.maharashtra.gov.in", "https://ceoelection.maharashtra.gov.in/SearchInfo/Form20.aspx"),
    "ml": ("https://ceomeghalaya.nic.in", "https://ceomeghalaya.nic.in/electionhistory.html"),
    "mn": ("https://ceomanipur.nic.in", "https://ceomanipur.nic.in/result_sheet_form20.aspx"),
    "mp": ("https://ceoelection.mp.gov.in", "https://ceoelection.mp.gov.in/"),
    "mz": ("https://ceo.mizoram.gov.in", "https://ceo.mizoram.gov.in/page/results"),
    "nl": ("https://ceo.nagaland.gov.in", "https://ceo.nagaland.gov.in/election-archive"),
    "od": ("https://ceoodisha.nic.in", "https://ceoodisha.nic.in/en/election-planning/past-elections/"),
    "pb": ("https://ceopunjab.gov.in", "https://ceopunjab.gov.in/election"),
    "py": ("https://ceopuducherry.py.gov.in", "https://ceopuducherry.py.gov.in/stationwise_votes_polled.php"),
    "rj": ("https://election.rajasthan.gov.in", "https://election.rajasthan.gov.in/form2020.aspx"),
    "sk": ("https://ceo.sikkim.gov.in", "https://ceo.sikkim.gov.in/Election/ElectionDetails?EleID=4&Election=Form%2020"),
    "tel": ("https://ceotelangana.nic.in", "https://ceotelangana.nic.in/Form20.html"),
    "tn": ("https://elections.tn.gov.in", "https://elections.tn.gov.in/Form20.aspx"),
    "tr": ("https://ceotripura.nic.in", "https://ceotripura.nic.in/result-in-20"),
    "uk": ("https://ceo.uk.gov.in", "https://ceo.uk.gov.in/dummy-page-8/"),
    "up": ("https://ceouttarpradesh.nic.in", ""),
    "wb": ("https://ceowestbengal.wb.gov.in", "https://ceowestbengal.wb.gov.in/Election"),
}
# Elected seats now (Wikipedia, December 2026: the assemblies' members less the nominated ones; the Lok Sabha's
# constituencies). The union territories without an assembly: 0. Jammu and Kashmir had 87 before 2022's delimitation;
# Andhra Pradesh 294 before Telangana (2014).
ACS = {"la": 0, "an": 0, "ap": 175, "ar": 60, "as": 126, "br": 243, "cg": 90, "ch": 0, "dd": 0, "dl": 70, "ga": 40,
       "guj": 182, "hp": 68, "hr": 90, "jh": 81, "jk": 90, "kar": 224, "kl": 140, "ld": 0, "mah": 288, "ml": 60,
       "mn": 60, "mp": 230, "mz": 40, "nl": 60, "od": 147, "pb": 117, "py": 30, "rj": 200, "sk": 32, "tel": 119,
       "tn": 234, "tr": 60, "uk": 70, "up": 403, "wb": 294}
PCS = {"la": 1, "an": 1, "ap": 25, "ar": 2, "as": 14, "br": 40, "cg": 11, "ch": 1, "dd": 2, "dl": 7, "ga": 2, "guj": 26,
       "hp": 4, "hr": 10, "jh": 14, "jk": 5, "kar": 28, "kl": 20, "ld": 1, "mah": 48, "ml": 2, "mn": 2, "mp": 29,
       "mz": 1, "nl": 1, "od": 21, "pb": 13, "py": 1, "rj": 25, "sk": 1, "tel": 17, "tn": 39, "tr": 2, "uk": 5,
       "up": 80, "wb": 42}
GENERAL = ("parliament", "parliament_bye")
ASSEMBLY = ("assembly", "assembly_bye")


# ----------------------------------------------------------------- what the state repositories hold
HOUSE_OF = {"ge": "parliament", "ae": "assembly", "ab": "assembly_bye", "be": "assembly_bye", "gb": "parliament_bye"}
LIST_OF = {"ge": "parliament", "ae": "assembly", "rev": "revision", "counts": "counts"}


def _jsonl(p):
    try:
        return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]
    except (OSError, ValueError):
        return []


def _part_key(part, table):
    """'ge-2024' -> ('parliament', '2024'); 'rev-2026-11-12' -> ('revision', '2026-11-12')."""
    code, _, rest = part.partition("-")
    rest = "year_unknown" if rest in ("", "unknown") else rest
    return table.get(code, code), rest


def _unit(record_key):
    """('ac', 12), ('pc', 3) or ('', 0) for a combined or serial-numbered file."""
    m = re.fullmatch(r"(ac|pc)(\d+)(?:-\d+)?", record_key.split(".")[2])
    return (m[1], int(m[2])) if m else ("", 0)


def collect():
    states = []
    for code, (name, kind) in STATES.items():
        repo = ROOT / f"{code}-form20"
        st = {"code": code, "name": name, "kind": kind, "repo": repo, "cells": {}, "units": {}, "files": {},
              "ps": None}
        for p in sorted((repo / "import" / "infos" / code / "form20").glob("*/downloadinfos.jsonl")):
            key = _part_key(p.parent.name, HOUSE_OF)
            rows = _jsonl(p)
            ok = [r for r in rows if r.get("status") == "success"]
            st["cells"][key] = {"files": len(ok), "bytes": sum(r.get("size") or 0 for r in ok),
                                "failed": len(rows) - len(ok)}
            acs, pcs = set(), set()
            for r in ok:
                u, n = _unit(r["record_key"])
                (acs if u == "ac" else pcs if u == "pc" else set()).add(n)
            st["units"][key] = [acs, pcs]
            st["files"][key] = [(p.parent.name, r) for r in ok]
        lists = {}
        for p in sorted((repo / "import" / "infos" / code / "pslists").glob("*/downloadinfos.jsonl")):
            part = p.parent.name
            rows = [r for r in _jsonl(p) if r.get("status") == "success"]
            urls = _jsonl(p.parent / "urlinfos.jsonl")
            files = [f for r in rows for f in (r.get("files") or [])]
            v = {"csvs": sum(f.get("kind") == "csv" for f in files), "pdfs": sum(f.get("kind") == "pdfs" for f in files),
                 "xlsx": sum("xls" in (r.get("format") or "") for r in rows if not r.get("files")),
                 "stations": 0, "bytes": sum(r.get("size") or 0 for r in rows),
                 "label": next((u.get("list_title") or u.get("link_text") or "" for u in urls), ""),
                 "part": part, "rows": rows}
            lists[_part_key(part, LIST_OF)] = v
        if lists:
            st["ps"] = {"lists": lists}
        states.append(st)
    return sorted(states, key=lambda s: (s["kind"] != "state", s["name"]))


def _local(repo, code, form, part, name):
    """A file of the repository's import/, by its name, in whichever kind folder it is."""
    for d in (repo / "import").glob(f"*/{code}/{form}/{part}"):
        f = d / name
        if f.exists():
            return f
    return None


def _old(from_folder):
    """The same file in the old download folder (data_ec_form20), while it is still around."""
    if OLD_DATA and from_folder:
        f = OLD_DATA / from_folder
        if f.exists():
            return f
    return None


def _count_lines(f):
    try:
        with open(f, encoding="utf-8-sig", errors="replace") as fh:
            return max(0, sum(1 for _ in fh) - 1)
    except OSError:
        return 0


def count_stations(states, cache):
    """Stations in each list: the count the downloader wrote (Maharashtra), or the rows of its tables (cached)."""
    sc = cache.setdefault("stations", {})
    for st in states:
        for v in ((st.get("ps") or {}).get("lists") or {}).values():
            n = 0
            for r in v["rows"]:
                if r.get("stations"):
                    n += r["stations"]
                    continue
                for f in r.get("files") or []:
                    if f.get("kind") != "csv":
                        continue
                    tag, hit = f.get("size"), sc.get(f["name"])
                    if hit and hit[0] == tag:
                        n += hit[1]
                        continue
                    p = _local(st["repo"], st["code"], "pslists", v["part"], f["name"]) or _old(f.get("from_folder"))
                    if p:
                        c = _count_lines(p)
                        sc[f["name"]] = [tag, c]
                        n += c
            v["stations"] = n
        ls = ((st.get("ps") or {}).get("lists") or {})
        if ls:  # the newest list that has a count
            counted = [v for k, v in sorted(ls.items(), key=lambda kv: list_sort(kv[0])) if v["stations"]]
            st["ps"]["stations"] = counted[0]["stations"] if counted else 0
            st["ps"]["bytes"] = sum(v["bytes"] for v in ls.values())


# ----------------------------------------------------------------- how far each election has got (December 21)
# One mark per election, for both datasets together. The steps, lowest first:
AVAIL = [  # is it there? the box's colour
    # code, mark, short name, what it means
    ("none", "", "Not collected yet", "We have not collected this election's Form 20s yet."),
    ("nofile", "×", "Site gave no files", "The CEO's site lists Form 20s for it, but the links are dead or the site is down."),
    ("some", "½", "Some Form 20s", "Form 20s for some constituencies, not all."),
    ("full", "✓", "Every Form 20", "A Form 20 for every constituency (or every file the site lists)."),
]
AV = {c: i for i, (c, *_ ) in enumerate(AVAIL)}
AV_NAME = {c: n for c, _, n, _ in AVAIL}
AV_MARK = {c: m for c, m, _, _ in AVAIL}
PROC = [  # what has been done with it: a small square on the box
    ("read", "Read into tables", "The Form 20s have been read into tables; some still fail their own arithmetic."),
    ("checked", "Read, and the numbers add up", "Read into tables whose rows and columns add up to the Form's own totals."),
]
PROC_NAME = {c: n for c, n, _ in PROC}
LS_YEARS = ["2024", "2019", "2014", "2009", "2004"]
AE_SHOWN = 4  # the last four assembly elections of each state
HOUSE_NAME = {"parliament": "Lok Sabha", "assembly": "Assembly", "parliament_bye": "Lok Sabha by-election",
              "assembly_bye": "Assembly by-elections"}
FLOW_CODE = {"parliament": "ge", "assembly": "ae"}
STATE_DIR = "states"

# ------------------------------------------------- how hard the files are to read: a few files of each election
LEGACY_FONTS = re.compile(r"kruti|devlys|walkman|chanakya|shusha|akruti|shivaji|aps-dv|dv-ttyogesh|krishna", re.I)
EASE = {  # kind -> (label, how hard)
    "table": ("Spreadsheet or web table", "easy"),
    "text": ("PDF with text", "medium"),
    "legacy": ("PDF, Hindi in an old font", "hard"),
    "scan": ("Scanned PDF", "hard"),
}


def _probe_file(p):
    ext = p.suffix.lower()
    if ext in (".xls", ".xlsx", ".csv", ".html", ".htm"):
        return "table"
    if ext != ".pdf":
        return ""
    import subprocess
    try:
        fonts = subprocess.run(["pdffonts", "-l", "2", str(p)], capture_output=True, text=True, timeout=20).stdout
        names = [l.split()[0] for l in fonts.splitlines()[2:] if l.strip()]
        if names and any(LEGACY_FONTS.search(n) for n in names):
            return "legacy"
        text = subprocess.run(["pdftotext", "-l", "1", str(p), "-"], capture_output=True, text=True,
                              timeout=20).stdout if names else ""
    except (OSError, subprocess.SubprocessError):
        return ""
    return "text" if len(re.sub(r"\s", "", text)) >= 200 else "scan"



def probe(states, cache, budget=150.0):
    """{(code, election, year): {kind: files}} for every Form 20 file, from cache.json (by record key and size), and
    by looking at new files for up to `budget` seconds (run again to finish)."""
    from concurrent.futures import ThreadPoolExecutor
    pc = cache.setdefault("probe", {})
    plan, todo = {}, []
    for st in states:
        for key, files in st["files"].items():
            if key[1] == "year_unknown":
                continue
            got = []
            for part, r in files:
                rk, size = r["record_key"], r.get("size")
                got.append(rk)
                hit = pc.get(rk)
                if hit and hit[0] == size:
                    continue
                ext = "." + (r.get("format") or "pdf")
                p = _local(st["repo"], st["code"], "form20", part, rk + ext) or _old(r.get("from_folder"))
                if p:
                    todo.append((rk, size, p))
            plan[(st["code"],) + key] = got
    start, done = time.time(), 0

    def one(item):
        return item, _probe_file(item[2])

    with ThreadPoolExecutor(max_workers=int(os.environ.get("PROBE_JOBS", "8"))) as pool:
        for k in range(0, len(todo), 64):
            if time.time() - start > budget:
                break
            for (rk, size, _), kind in pool.map(one, todo[k:k + 64]):
                pc[rk] = [size, kind]
                done += 1
    if len(todo) - done:
        print(f"probe: looked at {done:,} files; {len(todo) - done:,} left, run make probe to finish", file=sys.stderr)
    out = {}
    for key, rks in plan.items():
        kinds = defaultdict(int)
        for rk in rks:
            hit = pc.get(rk)
            if hit and hit[1]:
                kinds[hit[1]] += 1
            else:
                kinds["_left"] += 1
        if any(v for k, v in kinds.items() if k != "_left"):
            out[key] = dict(kinds)
    return out


KIND_WORD = {"text": "with text", "scan": "scanned", "legacy": "old Hindi font", "table": "spreadsheet or table"}


def ease_of(kinds):
    """(label, how hard, counts) for an election's files, from what most of them are; None if none looked at."""
    k = {x: n for x, n in (kinds or {}).items() if not x.startswith("_") and n}
    if not k:
        return None
    main = max(k, key=lambda x: (k[x], ("table", "text", "legacy", "scan").index(x)))
    label, how = EASE[main]
    counts = " · ".join(f"{k[x]:,} {KIND_WORD[x]}" for x in ("text", "table", "scan", "legacy") if k.get(x))
    if (kinds or {}).get("_left"):
        counts += f" · {kinds['_left']:,} not looked at yet"
    return label, how, counts


def scanned_share(kinds):
    """Share of the looked-at files that need OCR (scanned, or Hindi in an old font)."""
    k = {x: n for x, n in (kinds or {}).items() if not x.startswith("_")}
    tot = sum(k.values())
    return (k.get("scan", 0) + k.get("legacy", 0)) / tot if tot else None


# What a visitor reads beside a state (NOTES above are for us).
PUBLIC_NOTES = {
    "ap": "The Lok Sabha 2004 and 2009 files could not be downloaded because the CEO's site was not responding. "
          "We will try again.",
    "kl": "The Assembly 2016 files could not be downloaded because the CEO's file server was not responding. "
          "We will try again.",
    "od": "Most of the 2004 links on the CEO's site are broken.",
    "tn": "The Lok Sabha 2004 links on the CEO's site are broken.",
    "as": "A few links on the CEO's site are broken.",
    "ar": "The CEO's site lists the Assembly 2024 files, but none of them open.",
    "nl": "We could not find Form 20s on the CEO's site this time, and are checking.",
    "hp": "The CEO's site could not be reached.",
    "up": "Only Lok Sabha 2024 has been collected so far.",
}


# ------------------------------------------------- what has been read (each repository's flow)
CACHE = {}


def _unzstd(path):
    """A .zst file's bytes: with Python's own zstd (3.14+), the zstandard package, or the zstd command."""
    try:
        from compression import zstd
        return zstd.decompress(path.read_bytes())
    except ImportError:
        pass
    try:
        import zstandard
        return zstandard.ZstdDecompressor().decompressobj().decompress(path.read_bytes())
    except ImportError:
        pass
    import subprocess
    return subprocess.run(["zstd", "-dc", str(path)], capture_output=True, check=True).stdout


def _station_rows(status_path):
    """(station rows, rows that add up) from a GovDoc file's f20:rows_checked; cached by the file's size and time."""
    doc = status_path.with_name(status_path.name.replace(".status.json", ".govdoc.json.zst"))
    try:
        s_ = doc.stat()
    except OSError:
        return 0, 0
    rc, tag = CACHE.setdefault("rows", {}), f"{s_.st_size}:{int(s_.st_mtime)}"
    hit = rc.get(doc.name)
    if hit and hit[0] == tag:
        return hit[1], hit[2]
    try:
        d = json.loads(_unzstd(doc))
    except Exception:  # no zstd here: leave it for a machine that has one
        return 0, 0
    got = next((i.get("details") or {} for i in d.get("issues", []) if i.get("code") == "f20:rows_checked"), {})
    rc[doc.name] = [tag, got.get("station_rows", 0), got.get("station_ok", 0)]
    return rc[doc.name][1], rc[doc.name][2]


def read_acs(st):
    """{(election, year): {ac number: figures}} from the flow's review/f20_acs.tsv (python -m ecform20.acs), with each
    constituency's name from the import's records, and its stations in the CEO's list where there is one."""
    tsv = st["repo"] / "flow" / "form20" / "build_doc_" / "review" / "f20_acs.tsv"
    out = {}
    try:
        lines = tsv.read_text(encoding="utf-8").splitlines()
    except OSError:
        return out
    head = lines[0].split("\t") if lines else []
    names, listed = {}, {}
    for p in (st["repo"] / "import" / "infos" / st["code"] / "form20").glob("*/urlinfos.jsonl"):
        for r in _jsonl(p):
            if r.get("ac_name"):
                names[(p.parent.name, r["record_key"].split(".")[2])] = r["ac_name"]
    for v in ((st.get("ps") or {}).get("lists") or {}).values():
        for r in v["rows"]:
            if r.get("stations"):
                listed[(v["part"], r["record_key"].split(".")[2])] = r["stations"]
    for line in lines[1:]:
        f = dict(zip(head, line.split("\t")))
        u, n = _unit(f["file"])
        if u != "ac":
            continue
        unit = f["file"].split(".")[2]
        key = _part_key(f["election"], HOUSE_OF)
        num_ = lambda x: int(x) if x.isdigit() else 0
        base = re.sub(r"-\d+$", "", unit)  # a constituency's second file (ac12-2) adds to its first
        a = out.setdefault(key, {}).setdefault(n, {
            "name": names.get((f["election"], base), ""), "stations": 0, "stations_ok": 0, "candidates": 0,
            "valid_votes": 0, "listed": listed.get((f["election"], base), 0)})
        a["stations"] += num_(f["stations"])
        a["stations_ok"] += num_(f["stations_ok"])
        a["valid_votes"] += num_(f["valid_votes"])
        a["candidates"] = a["candidates"] or num_(f.get("candidates", ""))
    return out


def read_summary(st):
    """{(election, year): {"n", "read", "clean", "rows", "rows_ok"}} from the flow's status records: Forms read, those
    with no failed check, and their polling-station rows (and those that add up)."""
    out = {}
    for f in (st["repo"] / "flow" / "form20" / "build_doc_" / "output").glob("*.status.json"):
        try:
            d = json.loads(f.read_text())
        except (OSError, ValueError):
            continue
        key = _part_key(d["name"].split(".")[1], HOUSE_OF)
        r = out.setdefault(key, {"n": 0, "read": 0, "clean": 0, "rows": 0, "rows_ok": 0})
        r["n"] += 1
        if d.get("status") == "done":
            r["read"] += 1
            if not any(v.get("severity") == "error" for v in (d.get("issues") or {}).get("by_code", {}).values()):
                r["clean"] += 1
            n, ok = _station_rows(f)
            r["rows"] += n
            r["rows_ok"] += ok
    for key, acs in st.get("acs", {}).items():  # the constituency table's own counts, so the page agrees with itself
        if key in out:
            out[key]["rows"] = sum(a["stations"] for a in acs.values())
            out[key]["rows_ok"] = sum(a["stations_ok"] for a in acs.values())
    return out


# ------------------------------------------------- polling-station lists for an election
def lists_for(st, key):
    """The polling-station lists that go with an election: one published for it, or a roll revision of the
    election's year or the year before. Newest first."""
    ps = (st.get("ps") or {}).get("lists") or {}
    el, year = key
    out = []
    for (lel, lyr), v in ps.items():
        if not (v.get("csvs") or v.get("pdfs") or v.get("xlsx") or v.get("stations")):
            continue
        if lel == el and lyr == year:
            out.append(((0, lyr), (lel, lyr), v))
        elif lel == "revision" and year.isdigit() and lyr[:4].isdigit() and int(lyr[:4]) in (int(year), int(year) - 1):
            out.append(((1, lyr), (lel, lyr), v))
    return [(k, v) for _, k, v in sorted(out, key=lambda x: (x[0][0], [-ord(c) for c in x[0][1]]))]


def list_title(k, v):
    el, yr = k
    if el in ("assembly", "parliament"):
        return f"for the {HOUSE_NAME[el]} election, {yr}"
    if el == "counts":
        return "counts by year"
    if yr == "current":
        return "as on the site now"
    m = re.match(r"(\d{4})(?:-(\d\d)-(\d\d))?(?:[_-]([a-z]\w*))?$", yr)
    if m:
        when = (f"{int(m[3])} {datetime(2000, int(m[2]), 1):%b} {m[1]}" if m[2] else m[1])
        return f"roll revision, {when}" + (f" ({m[4]})" if m[4] else "")
    return f"roll revision, {yr}"


# ------------------------------------------------- one election's level
def form20_cover(st, key):
    """(constituencies with a Form 20, of how many, 'ACs'/'PCs'/'files')."""
    c = st["cells"].get(key) or {"files": 0, "failed": 0}
    acs, pcs = st["units"].get(key, [set(), set()])
    if acs and ACS.get(st["code"]):
        return len(acs), ACS[st["code"]], "assembly constituencies"
    if pcs and PCS.get(st["code"]):
        return len(pcs), PCS[st["code"]], "Lok Sabha constituencies"
    return c["files"], 0, "combined files"


def avail(st, key):
    """Is it there: 'none', 'nofile', 'some' or 'full'."""
    c = st["cells"].get(key)
    if not c or (not c["files"] and not c["failed"]):
        return "none"
    if not c["files"]:
        return "nofile"
    n, of, _ = form20_cover(st, key)
    # combined files (by district, or one for the state) can't be counted by constituency until they are read:
    # complete when every file the site lists is on disk
    return "full" if ((n / of >= 0.95) if of else not c["failed"]) else "some"


def proc(st, key):
    """What has been done with it: '', 'read' (at least half read) or 'checked' (95% add up)."""
    r = st["read"].get(key)
    n, of, _ = form20_cover(st, key)
    if not (r and r["read"] and (not of or r["read"] / of >= 0.5)):
        return ""
    return "checked" if of and r["clean"] / of >= 0.95 else "read"


def explain(st, key):
    """One line for a mark's tooltip, in plain words."""
    av, pr = avail(st, key), proc(st, key)
    c = st["cells"].get(key) or {"files": 0, "failed": 0}
    house = HOUSE_NAME.get(key[0], key[0])
    parts = [f"{house} {key[1]}: {AV_NAME[av]}" + (f"; {PROC_NAME[pr].lower()}." if pr else ".")]
    if c["files"]:
        n, of, what = form20_cover(st, key)
        parts.append(f"Form 20: {n:,} of {of:,} {what}." if of else
                     f"Form 20: {c['files']:,} combined file{'s' if c['files'] != 1 else ''} (by district or for the state).")
    if c["failed"]:
        parts.append(f"{c['failed']:,} files listed but not given.")
    ez = ease_of(st["probe"].get((st["code"],) + key)) if st.get("probe") else None
    if ez:
        parts.append(f"Files: {ez[2]}.")
    ls = lists_for(st, key)
    if ls:
        parts.append(f"Polling stations: list {list_title(*ls[0])}.")
    r = st["read"].get(key)
    if r and r["read"]:
        parts.append(f"Read: {r['read']:,} Forms, {r['clean']:,} adding up"
                     + (f"; {r['rows']:,} polling-station results." if r.get("rows") else "."))
    return " ".join(parts)


# ----------------------------------------------------------------- the page
def e(s):
    return html.escape(str(s), quote=True)


def cap(s):
    return s[:1].upper() + s[1:]


def mark(av, title="", year="", ocr=None, pr=""):
    """An election's box: its colour says whether the Form 20s are there; a dot (top right) whether they are
    scanned; a square (bottom right) whether they have been read, and whether the numbers add up."""
    y = f'<span class="yr">{e(year)}</span>' if year else ""
    dot = ""
    if ocr is not None and ocr > 0:
        dot = f'<span class="ocr {"most" if ocr >= 0.5 else "some"}" aria-hidden="true"></span>'
    sq = f'<span class="pr {pr}" aria-hidden="true">{"✓" if pr == "checked" else ""}</span>' if pr else ""
    return (f'<span class="m {av}" title="{e(title)}" aria-label="{e(title or AV_NAME[av])}">'
            f'<span class="g" aria-hidden="true">{AV_MARK[av]}</span>{y}{dot}{sq}</span>')


def emark(st, key, year=""):
    """An election's mark, with its tooltip and OCR dot."""
    return mark(avail(st, key), explain(st, key), year, scanned_share(st["probe"].get((st["code"],) + key)),
                proc(st, key))


def ae_years(st):
    ys = {y for (el, y) in st["cells"] if el == "assembly" and y.isdigit()}
    return sorted(ys, key=int, reverse=True)


def legend():
    li = lambda m, name, what: f'<li>{m}<span><b>{e(name)}</b><span class="faint"> · {e(what)}</span></span></li>'
    there = "".join(li(mark(c), n, d) for c, _, n, d in AVAIL)
    done = (li(mark("full", ocr=0.6), "Mostly scanned", "a dot: most files are images, or Hindi in an old font, and "
                "have to be read by OCR; a hollow dot: some are; no dot: every file has text, or is a spreadsheet")
            + "".join(li(mark("full", pr=c), n, d) for c, n, d in PROC))
    lists = (li('<span class="ps table">table</span>', "Polling-station list, as a table", "stations we can count")
             + li('<span class="ps pdf">PDF</span>', "Polling-station list, as PDFs", "still to be read")
             + li('<span class="dash">—</span>', "No list", "none published, or none found yet"))
    return (f'<h3>Is it there? The colour of the box</h3><ul class="legend">{there}</ul>'
            f'<h3>What is in it, and what has been done: the marks on the box</h3><ul class="legend">{done}</ul>'
            f'<h3>The polling-station list: the last column</h3><ul class="legend">{lists}</ul>')


def ceo_links(st, short=False):
    root, f20 = CEO.get(st["code"], ("", ""))
    host = re.sub(r"^https?://(www\.)?", "", root).rstrip("/")
    out = f'<a href="{e(root)}" target="_blank" rel="noopener">{e(host)}</a>' if root.startswith("http") else ""
    if not short and f20.startswith("http") and f20.rstrip("/") != root.rstrip("/"):
        out += f' · <a href="{e(f20)}" target="_blank" rel="noopener">Form 20 page</a>'
    return out


def grid(states):
    head = "".join(f'<th class="c">{y}</th>' for y in LS_YEARS)
    rows = []
    for st in states:
        ls = "".join(f'<td class="c">{emark(st, ("parliament", y))}</td>' for y in LS_YEARS)
        if st["code"] in NO_ASSEMBLY:
            ae = f'<td class="c faint" colspan="{AE_SHOWN}">no assembly</td>'
        else:
            ys = ae_years(st)[:AE_SHOWN]
            ae = "".join(f'<td class="c">{emark(st, ("assembly", y), y)}</td>'
                         for y in ys) + '<td class="c"><span class="dash">—</span></td>' * (AE_SHOWN - len(ys))
        ut = ' <span class="ut">UT</span>' if st["kind"] == "ut" else ""
        rows.append(f'<tr><th scope="row"><a class="snm" href="{STATE_DIR}/{st["code"]}.html">{e(st["name"])}</a>{ut}'
                    f'<div class="sub">{units_line(st)}</div></th>'
                    f'{ls}<td class="gap"></td>{ae}<td class="gap"></td><td class="c">{ps_cell(st)}</td></tr>')
    tot = []
    for y in LS_YEARS:
        n = sum(avail(s, ("parliament", y)) == "full" for s in states)
        tot.append(f'<td class="c"><b>{n}</b></td>')
    return (f'<table class="grid"><thead><tr><th rowspan="2" scope="col">State</th>'
            f'<th colspan="{len(LS_YEARS)}" class="grp">Lok Sabha</th><th class="gap"></th>'
            f'<th colspan="{AE_SHOWN}" class="grp">Assembly · the last {AE_SHOWN}</th><th class="gap"></th>'
            f'<th rowspan="2" class="c">Polling-<br>station list</th></tr>'
            f'<tr>{head}<th class="gap"></th>' + '<th class="c faint">latest</th>' + '<th class="c faint"></th>' * (AE_SHOWN - 1)
            + f'<th class="gap"></th></tr></thead><tbody>{"".join(rows)}</tbody>'
            f'<tfoot><tr><th scope="row">States with every Form 20</th>{"".join(tot)}<td class="gap"></td>'
            f'<td colspan="{AE_SHOWN}"></td><td class="gap"></td>'
            f'<td class="c"><b>{sum(1 for s in states if ps_latest(s))}</b></td></tr></tfoot></table>')


def units_line(st):
    acs, pcs = ACS.get(st["code"]) or 0, PCS.get(st["code"]) or 0
    pc = f"{pcs} PC{'s' if pcs != 1 else ''}"
    return f"{acs} ACs · {pc}" if acs else f"Lok Sabha only · {pc}"


def ps_latest(st):
    """The newest polling-station list with any file: (key, list), or None."""
    ls = [(k, v) for k, v in ((st.get("ps") or {}).get("lists") or {}).items()
          if v.get("csvs") or v.get("pdfs") or v.get("xlsx") or v.get("stations")]
    return sorted(ls, key=lambda kv: list_sort(kv[0]))[0] if ls else None


def ps_cell(st):
    got = ps_latest(st)
    if not got:
        return '<span class="dash" title="No polling-station list yet">—</span>'
    k, v = got
    table = bool(v.get("stations"))
    when = re.sub(r"\D.*", "", k[1]) if k[1][:4].isdigit() else ("now" if k[1] == "current" else k[1])
    title = cap(list_title(k, v)) + (f": {v['stations']:,} stations" if table else ": PDFs, not yet counted")
    return (f'<span class="ps {"table" if table else "pdf"}" title="{e(title)}">{"table" if table else "PDF"}</span>'
            f'<div class="sub">{e(when)}</div>')


def bars(states):
    """One bar per Lok Sabha election and one for the latest assembly elections: are the Form 20s there?"""
    def bar(label, items):
        n = len(items)
        avs = [avail(s, k) if k else "none" for s, k in items]
        read = sum(bool(k) and proc(s, k) != "" for s, k in items)
        segs = "".join(f'<span class="seg {c}" style="width:{100 * avs.count(c) / n:.2f}%" '
                       f'title="{e(AV_NAME[c])}: {avs.count(c)}"></span>'
                       for c, *_ in reversed(AVAIL) if avs.count(c))
        return (f'<div class="bar"><div class="bl"><b>{e(label)}</b><span class="faint">{avs.count("full")} of {n} '
                f'states have every Form 20 · {read} read into tables</span></div><div class="bt">{segs}</div></div>')
    out = [bar(f"Lok Sabha {y}", [(s, ("parliament", y)) for s in states]) for y in LS_YEARS[:3]]
    ae = [s for s in states if s["code"] not in NO_ASSEMBLY]
    out.append(bar("Each state's latest assembly election",
                   [(s, ("assembly", ae_years(s)[0]) if ae_years(s) else None) for s in ae]))
    return "".join(out)


CSS = """
:root{color-scheme:light;--t:#333;--h:#111827;--s:#4b5563;--f:#6b7280;--b:#e5e7eb;--a:#2563eb;--blue:#3b82f6;--bg:#f3f4f6;--th:#f9fafb}
*{box-sizing:border-box}body{margin:0;font:15px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,"Noto Sans",
"Helvetica Neue",Arial,sans-serif;color:var(--t);background:var(--bg)}
a{color:var(--a);text-decoration:none}a:hover{text-decoration:underline}
header{background:#000;border-bottom:9px solid var(--blue);padding:10px 16px}
.hbar{max-width:1100px;margin:0 auto;display:flex;align-items:center;gap:16px;flex-wrap:wrap}
.brand{display:flex;align-items:center;gap:12px}.brand:hover{text-decoration:none}
.op{flex:none;width:53px;height:53px;border-radius:50%;background:#fff;color:#000;font-size:30px;line-height:50px;text-align:center}
.op b{font-weight:400;color:var(--blue)}
.wm{display:flex;flex-direction:column;align-items:flex-start}.wm img{display:block;height:45px;width:auto}
.wm span{color:#fff;font-size:14px;line-height:20px}
header nav{margin-left:auto;display:flex;gap:20px;flex-wrap:wrap}
header nav a{color:#d1d5db;font-size:14px;font-weight:500}header nav a:hover{color:#fff;text-decoration:none}
@media (max-width:640px){.op{width:40px;height:40px;font-size:22px;line-height:38px}.wm img{height:34px}header nav{margin-left:0}}
main{max-width:1100px;margin:0 auto;padding:28px 20px 60px}
h1{font-size:34px;line-height:1.2;margin:8px 0 12px;letter-spacing:-.01em;color:var(--h);font-weight:700}
h2,h3{color:var(--h)}
h2{font-size:20px;margin:40px 0 8px}h3{font-size:16px;margin:24px 0 6px}
.lede{font-size:17px;color:var(--s);max-width:760px;margin:0 0 6px}
.faint{color:var(--f)}.sub{font-size:12px;color:var(--f);font-weight:400}
.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px;margin:22px 0}
.stat{background:#fff;border:1px solid var(--b);border-radius:8px;padding:12px 14px;box-shadow:0 1px 2px rgba(0,0,0,.05)}.stat b{display:block;font-size:24px}
.stat span{font-size:13px;color:var(--s)}
.goal{font-size:15px;margin:22px 0 8px}
.wip{background:#fef3c7;border-bottom:1px solid #fde68a;color:#78350f;text-align:center;padding:9px 16px;font-size:15px}
.wip b{font-weight:800;letter-spacing:.02em}
.purpose{background:#fff;border:1px solid var(--b);border-left:4px solid var(--blue);border-radius:0;padding:14px 18px;margin:16px 0 18px;max-width:860px}
.purpose p{margin:0;font-size:15.5px;color:var(--t)}.purpose a{font-weight:600}
main ol{padding-left:22px}main li{margin:6px 0}main p{max-width:760px}
.legend{list-style:none;padding:0;margin:8px 0 18px;display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:6px 18px;font-size:13px}
.legend li{display:flex;gap:8px;align-items:flex-start}.legend .m{flex:none}
.m{display:inline-flex;align-items:center;justify-content:center;gap:5px;min-width:34px;height:26px;padding:0 6px;
border-radius:5px;border:1px solid #cbd5e1;background:#fff;font-size:13px;font-weight:600;line-height:1;cursor:default}
.m .yr{font-weight:500;font-size:12px}.m{position:relative}
.ocr{position:absolute;top:-4px;right:-4px;width:9px;height:9px;border-radius:50%;border:1.5px solid #7c3aed;background:#fff}
.ocr.most{background:#7c3aed}
.m.none{border-style:dashed;color:#94a3b8}
.m.nofile{border-color:#fecaca;color:#b91c1c}
.m.some{background:#fef3c7;border-color:#fde68a;color:#92400e}
.m.full{background:#bbf7d0;border-color:#4ade80;color:#14532d}
.pr{position:absolute;bottom:-5px;right:-5px;width:12px;height:12px;border-radius:2px;border:1.5px solid #fff;font-size:8px;line-height:9px;color:#fff;text-align:center}
.pr.read{background:#2563eb}.pr.checked{background:#15803d}
.ps{display:inline-block;font-size:12px;font-weight:600;border-radius:4px;padding:1px 7px}
.ps.table{background:#bbf7d0;color:#14532d}.ps.pdf{background:#fef3c7;color:#92400e}
.wrapx{overflow-x:auto;background:#fff;border:1px solid var(--b);border-radius:8px;box-shadow:0 1px 2px rgba(0,0,0,.05)}
table{border-collapse:collapse;width:100%;font-size:14px}
th,td{padding:8px 10px;border-bottom:1px solid var(--b);text-align:left;vertical-align:middle}
thead th{background:var(--th);font-size:12px;font-weight:600;color:var(--s);white-space:nowrap}
th.grp{text-align:center;border-bottom:1px solid var(--b)}
tbody th{font-weight:500;white-space:nowrap}
.c{text-align:center}.gap{width:10px;padding:0;border-bottom:none}
.grid tbody tr:hover{background:#f8fafc}.snm{color:var(--t);font-weight:600}
tfoot th,tfoot td{background:var(--th);font-size:13px}
.ut{font-size:10px;border:1px solid var(--b);border-radius:4px;padding:0 4px;color:var(--f);vertical-align:2px}
.dash{color:#cbd5e1}
.bar{margin:10px 0}.bl{display:flex;justify-content:space-between;gap:12px;font-size:13px;margin-bottom:4px}
.bt{display:flex;height:14px;border-radius:4px;overflow:hidden;background:#e5e7eb}
.seg.none{background:#f1f5f9}.seg.nofile{background:#fecaca}.seg.some{background:#fde68a}.seg.full{background:#4ade80}

.ease{font-size:12px;border-radius:4px;padding:1px 6px;white-space:nowrap}
.ease.easy{background:#f0fdf4;color:#15803d}.ease.medium{background:#fffbeb;color:#92400e}.ease.hard{background:#fef2f2;color:#b91c1c}
.note{border-left:3px solid #fde68a;background:#fffbeb;padding:8px 12px;margin:14px 0;font-size:14px;border-radius:0}
details{margin:10px 0}summary{cursor:pointer;color:var(--s);font-size:14px}
.crumb{font-size:14px}.meta{font-size:14px;color:var(--s)}
table.acs td,table.acs th{padding:5px 10px}table.acs tr.off td{background:#fef3c7}table.acs tbody tr:nth-child(even){background:#f9fafb}
details>summary{padding:6px 0}
.num{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
footer{margin-top:48px;border-top:1px solid var(--b);padding-top:14px;font-size:13px;color:var(--f)}
@media (max-width:640px){h1{font-size:24px}main{padding:20px 12px}}
"""


# Where the site will live, for canonical links and the sitemap (no trailing slash), and the Cloudflare Web
# Analytics token (dash.cloudflare.com > Analytics & Logs > Web Analytics > Add a site). Both optional: unset, the
# pages have relative links only and no analytics beacon.
SITE_URL = os.environ.get("SITE_URL", "").rstrip("/")
# Both are public, page-side ids (they appear in every page's source), not secrets. Set either to "" to leave it out.
CF_BEACON = os.environ.get("CF_BEACON_TOKEN", "b85edc4572c043af92b015af368219ba")
CLARITY_ID = os.environ.get("CLARITY_ID", "zwhn7znpzy")
TWITTER = os.environ.get("TWITTER_HANDLE", "")  # e.g. @orgpedia, for twitter:site
SHARE_IMAGE = "assets/share.jpg"  # 1200 x 630; used for link previews when the file is there
ORGPEDIA = {"@type": "Organization", "name": "Orgpedia Foundation", "url": "https://www.orgpedia.in/"}
LICENSE = "https://creativecommons.org/licenses/by/4.0/"
SITE_NAME = "Open Booth Data"
PUBLISHER = "Orgpedia Foundation"


def page(title, body, up="", desc="", path="index.html", ld=None):
    """A whole HTML page. `path` is the page's place in the site (index.html, about.html, states/mah.html)."""
    url = f"{SITE_URL}/{'' if path == 'index.html' else path}" if SITE_URL else ""
    tags = [f'<meta name="description" content="{e(desc)}">',
            f'<meta property="og:type" content="website"><meta property="og:site_name" content="{e(SITE_NAME)}">',
            f'<meta property="og:title" content="{e(title)}"><meta property="og:description" content="{e(desc)}">',
            '<meta name="robots" content="index,follow">', '<meta property="og:locale" content="en_IN">',
            f'<meta name="twitter:title" content="{e(title)}"><meta name="twitter:description" content="{e(desc)}">']
    if TWITTER:
        tags.append(f'<meta name="twitter:site" content="{e(TWITTER)}">')
    if url:
        tags += [f'<link rel="canonical" href="{e(url)}">', f'<meta property="og:url" content="{e(url)}">']
    if SITE_URL and (ASSETS / SHARE_IMAGE.split("/")[-1]).exists():
        img = f"{SITE_URL}/{SHARE_IMAGE}"
        tags += ['<meta name="twitter:card" content="summary_large_image">',
                 f'<meta property="og:image" content="{e(img)}"><meta name="twitter:image" content="{e(img)}">',
                 '<meta property="og:image:width" content="1200"><meta property="og:image:height" content="630">',
                 f'<meta property="og:image:alt" content="{e(SITE_NAME)}: votes by polling station">']
    else:
        tags.append('<meta name="twitter:card" content="summary">')
    if ld:
        tags.append('<script type="application/ld+json">' + json.dumps(ld, ensure_ascii=False).replace("</", "<\\/")
                    + "</script>")
    beacon = (f'<script type="module" src="https://static.cloudflareinsights.com/beacon.min.js" '
              f'data-cf-beacon=\'{{"token": "{e(CF_BEACON)}"}}\'></script>' if CF_BEACON else "")
    if CLARITY_ID:
        beacon += ('<script type="text/javascript">(function(c,l,a,r,i,t,y){c[a]=c[a]||function(){(c[a].q=c[a].q||[])'
                   '.push(arguments)};t=l.createElement(r);t.async=1;t.src="https://www.clarity.ms/tag/"+i;'
                   'y=l.getElementsByTagName(r)[0];y.parentNode.insertBefore(t,y);})(window,document,"clarity",'
                   f'"script","{e(CLARITY_ID)}");</script>')
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{e(title)}</title>
<meta name="claude:search" content="Status of India's election data, state by state: Form 20 results by polling station
and the lists of polling stations, for Lok Sabha and assembly elections. A grid of coloured marks, one per election,
shows how far each has got, with a page per state giving constituencies covered, files, and how hard they are to read.">
<meta name="color-scheme" content="light">
<link rel="icon" href="{up}assets/favicon.svg" type="image/svg+xml"><link rel="apple-touch-icon" href="{up}assets/apple-touch-icon.png">
{chr(10).join(tags)}
<style>{CSS}</style></head><body>
<header><div class="hbar"><a class="brand" href="{up}index.html" aria-label="Open Booth Data, by Orgpedia: home">
<span class="op" aria-hidden="true"><b>o</b>p</span><span class="wm"><img src="{up}assets/orgpedia-logo.svg"
alt="Orgpedia" width="201" height="45"><span>Open Booth Data · votes by polling station</span></span></a>
<nav><a href="{up}index.html#grid">States</a><a href="{up}index.html#marks">The marks</a><a href="{up}about.html">About</a>
<a href="https://www.orgpedia.in/">Orgpedia</a></nav></div></header>
<div class="wip" role="note"><b>WORK IN PROGRESS.</b> We are still collecting and reading the files, so these numbers change as we go and nothing here is final yet.</div>
<main>{body}
<footer>A project of <a href="https://www.orgpedia.in/">{PUBLISHER}</a> · from each state's Chief Electoral Officer (CEO) site · <a href="{up}about.html">About this
project</a> · <a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a> · updated {datetime.now(IST):%d %b %Y, %H:%M} IST · constituency counts: Wikipedia, December 2026 (assembly
seats without nominated members; Lok Sabha constituencies)</footer></main>{beacon}</body></html>"""


PURPOSE = """<section class="purpose" aria-label="Why this exists">
<p><b>Why this exists.</b> Election results in India are usually reported one constituency at a time. Form 20 goes
much further: it gives every candidate's votes at every polling station, and the 2024 Lok Sabha election had
10,52,664 of them. But each state publishes its Form 20s as hundreds of separate files, many of them scans, each
state in its own way. We are gathering them in one place and turning them into open tables, so that anyone can see
how each neighbourhood voted. <a href="about.html">More about the project →</a></p></section>"""


ABOUT = """<h1>About Open Booth Data</h1>
<p class="lede">An open project to collect India's polling-station results, the Form 20s, for every Lok Sabha and
assembly election, with the list of polling stations, and to publish them as tables anyone can use.</p>

<p>A note on words: in India a polling station is often called a <i>booth</i>, and results by polling
station "booth-wise results". On this site the two mean the same thing.</p>

<h2>What Form 20 is</h2>
<p>After the votes are counted, the returning officer of each constituency fills in Form 20, the final result
sheet under the Conduct of Election Rules, 1961. It has one row for each polling station and one column for each
candidate, so it shows how every candidate did in every locality, not just who won the seat. The state's Chief
Electoral Officer (CEO) puts these on their website, usually as one PDF per constituency.</p>

<h2>What the polling-station list is</h2>
<p>Each state also publishes the list of its polling stations: each station's number, the building it is in, and
the area or villages it serves. The list is what connects a row of Form 20 to a place on the map. The list changes
from one roll revision to the next, so we keep each one we find, with its date.</p>

<h2>Why it matters</h2>
<p>Polling-station results are the finest detail of how India votes that is made public. With them, researchers
can study turnout and party support in small areas, journalists can check claims about how a community voted, and
anyone can compare one election with the next in the same place. Today that means finding each state's site,
downloading thousands of files, and reading tables printed in many layouts, some of them scanned or in old Hindi
fonts. We want to do that work once, carefully, and share the result.</p>

<h2>How we do it</h2>
<ol>
<li><b>Collect.</b> We download every Form 20 and polling-station list from each state's CEO website, and keep a
record of each file's address, size and checksum.</li>
<li><b>Check what is there.</b> We count the constituencies covered against the number the state has, and note
the files a site lists but does not give.</li>
<li><b>Read.</b> We read the tables out of each file: directly from PDFs that have text, and with OCR for scanned
ones.</li>
<li><b>Verify.</b> Each Form 20 carries its own totals. A table counts as ready only when its rows and columns add
up to them.</li>
<li><b>Publish.</b> Ready tables are published as open data, with a link back to the original file.</li>
</ol>
<p>The <a href="index.html">status page</a> shows where each election has got to. Each state has its own page with
the details.</p>

<h2>What this is not</h2>
<p>These are not official figures. They are our reading of documents the Election Commission and the states
publish. Where our reading and the original differ, the original is right; please tell us. The polling-station
lists contain no voter names: they describe places, not people.</p>

<h2>Licence</h2>
<p>The tables we make, and the text and data of this site, are under the
<a href="https://creativecommons.org/licenses/by/4.0/">Creative Commons Attribution 4.0 licence (CC BY 4.0)</a>:
you may use, share and adapt them, for any purpose, if you credit "Open Booth Data, Orgpedia Foundation" and link
here. The original Form 20s and lists are documents of the Election Commission of India and the states' Chief
Electoral Officers.</p>

<h2>Feedback</h2>
<p>Found a mistake, or know where a missing file is? Open an issue on
<a href="https://github.com/orgpedia">Orgpedia's GitHub</a>.</p>

<h2>Analytics</h2>
<p>To see which pages are used, we use Cloudflare Web Analytics, which sets no cookies, and Microsoft Clarity,
which records how pages are used (clicks and scrolling, with text masked) and may set cookies.</p>

<h2>Who we are</h2>
<p>Open Booth Data is a project of the Orgpedia Foundation, which turns Indian government documents into open
data.</p>"""
def render_index(states):
    files = sum(c["files"] for s in states for c in s["cells"].values())
    stations = sum((s.get("ps") or {}).get("stations", 0) for s in states)
    with_ps = sum(1 for s in states if (s.get("ps") or {}).get("lists"))
    elections = [(s, k) for s in states for k in s["cells"] if k[0] in ("parliament", "assembly")]
    full = sum(avail(s, k) == "full" for s, k in elections)
    parsed = [(s, k) for s, k in elections if proc(s, k)]
    rows = sum((s["read"].get(k) or {}).get("rows", 0) for s, k in parsed)
    rows_ok = sum((s["read"].get(k) or {}).get("rows_ok", 0) for s, k in parsed)
    body = f"""
<h1>Votes by polling station, for every election in India</h1>
{PURPOSE}
<p class="lede">This page tracks two datasets for every state: <b>Form 20</b>, the votes each candidate got at each
polling station, and the <b>list of polling stations</b>, which says where each one is and the area it serves.</p>
<div class="stats">
<div class="stat"><b>{len(states)}</b><span>states and union territories</span></div>
<div class="stat"><b>{files:,}</b><span>Form 20 files collected</span></div>
<div class="stat"><b>{full:,}</b><span>elections with every Form 20</span></div>
<div class="stat"><b>{len(parsed)}</b><span>elections read into tables</span></div>
<div class="stat"><b>{rows:,}</b><span>polling-station results read from Form 20s{f", {rows_ok / rows:.0%} add up" if rows else ""}</span></div>
<div class="stat"><b>{stations:,}</b><span>polling stations in the latest lists, in {with_ps} states</span></div>
</div>
<h2>Progress</h2>
{bars(states)}
<h2 id="grid">Every state, election by election</h2>
<p class="goal">Each box is one election. <b>Its colour says only whether the Form 20s are there</b>: green, every
one; yellow, some; empty, none yet. The small marks on a box say what is in the files and what has been done with
them. The last column is each state's latest polling-station list. Click a state for the details.</p>
<div class="wrapx">{grid(states)}</div>
<h2 id="marks">What the marks mean</h2>
<p class="faint" style="font-size:14px;margin:0">Hover over a box for its numbers.</p>
{legend()}
<p class="faint" style="font-size:14px">A Form 20 is counted for a constituency when its file is on disk; "every"
means 95% of the constituencies or more. Where a state publishes combined files (one per district, or one for the
state), "every" means every file its site lists. "Read" means at least half of an election's Form 20s are in
tables; "the numbers add up" means 95% of them pass their own arithmetic. Only Lok Sabha elections from 2004 and each
state's last {AE_SHOWN} assembly elections are shown here; the state pages have the rest, and the by-elections.</p>
"""
    desc = ("Booth-wise election results (Form 20) and polling-station lists for every Lok Sabha and assembly "
            "election in India, state by state: what has been collected, what is complete, and what is ready to use.")
    ld = {"@context": "https://schema.org", "@type": "Dataset", "name": "Open Booth Data: booth-wise election results (Form 20) and polling-station lists",
          "description": desc, "creator": ORGPEDIA, "publisher": ORGPEDIA,
          "measurementTechnique": "Form 20 final result sheets published by each state's Chief Electoral Officer",
          "variableMeasured": ["votes by candidate and polling station", "polling station locations"],
          "spatialCoverage": {"@type": "Place", "name": "India"}, "temporalCoverage": "2004/2026",
          "keywords": ["Form 20", "booth-wise results", "booth level data", "polling station results", "India elections", "Lok Sabha", "assembly elections",
                       "polling station list", "booth-level results"],
          "isAccessibleForFree": True, "license": LICENSE}
    if SITE_URL:
        ld["url"] = SITE_URL + "/"
    ld = [ld, {"@context": "https://schema.org", "@type": "WebSite", "name": SITE_NAME, "publisher": ORGPEDIA,
               **({"url": SITE_URL + "/"} if SITE_URL else {})}]
    return page("Open Booth Data: booth-wise election results (Form 20) for every election in India", body,
                desc=desc, path="index.html", ld=ld)


def ps_rows(st):
    lists = sorted(((st.get("ps") or {}).get("lists") or {}).items(), key=lambda kv: list_sort(kv[0]))
    src = PS_SOURCE.get(st["code"], ("", ""))
    rows = []
    for k, v in lists:
        files = ", ".join(f"{v.get(x, 0):,} {n}" for x, n in (("csvs", "tables"), ("xlsx", "Excel"), ("pdfs", "PDF"))
                          if v.get(x))
        how = ("easy" if src[0] in ("csv", "xlsx") and (v.get("csvs") or v.get("xlsx")) else "hard" if v.get("pdfs") else "")
        lab = {"easy": "a table", "hard": "PDF only"}.get(how, "")
        count = f'{v["stations"]:,}' if v.get("stations") else '<span class="faint">not counted</span>'
        form = f'<span class="ease {how}">{lab}</span>' if how else ""
        rows.append(f'<tr><td>{e(cap(list_title(k, v)))}<div class="sub">{e(v.get("label", ""))}</div></td>'
                    f'<td class="num">{count}</td><td>{e(files) or "—"}</td><td>{form}</td></tr>')
    return rows


def list_sort(k):
    el, yr = k
    digits = re.sub(r"\D", "", yr) or ("99999999" if yr == "current" else "0")
    return (-int(digits.ljust(8, "0")[:8]), el)


def election_rows(st, houses):
    keys = sorted((k for k in st["cells"] if k[0] in houses),
                  key=lambda k: (houses.index(k[0]), -int(k[1]) if k[1].isdigit() else 0))
    rows = []
    for k in keys:
        c = st["cells"][k]
        av, pr = avail(st, k), proc(st, k)
        n, of, what = form20_cover(st, k)
        if c["files"]:
            cover = (f"{n:,} of {of:,}<div class='sub'>{what}</div>" if of else
                     f"{c['files']:,}<div class='sub'>combined file{'s' if c['files'] != 1 else ''}</div>")
        else:
            cover = "—"
        size = f"{c['files']:,} files · {gb(c['bytes'])}" if c["files"] else ""
        if c["failed"]:
            size += (" · " if size else "") + f"{c['failed']:,} not given"
        ez = ease_of(st["probe"].get((st["code"],) + k))
        ez = (f'<span class="ease {ez[1]}">{e(ez[0])}</span><div class="sub">{e(ez[2])}</div>' if ez
              else '<span class="faint">—</span>')
        ls = lists_for(st, k)
        if ls:
            (lk, lv_), more = ls[0], len(ls) - 1
            cnt = f"{lv_['stations']:,} stations" if lv_.get("stations") else "PDF, not counted"
            psl = f"{e(cap(list_title(lk, lv_)))}<div class='sub'>{cnt}" + (f" · {more} more" if more else "") + "</div>"
        else:
            psl = '<span class="faint">—</span>'
        r = st["read"].get(k)
        rd = (f"{r['read']:,} read<div class='sub'>{r['clean']:,} pass every check"
              + (f"<br>{r['rows']:,} polling-station results, {r['rows_ok'] / r['rows']:.0%} add up" if r.get("rows") else "")
              + "</div>" if r and r["read"] else '<span class="faint">not yet</span>')
        rows.append(f'<tr><td>{emark(st, k)}</td><th scope="row">{e(HOUSE_NAME.get(k[0], k[0]))} '
                    f'{e(k[1].replace("year_unknown", "(year not known)"))}<div class="sub">{e(AV_NAME[av])}{(" · " + e(PROC_NAME[pr].lower())) if pr else ""}</div></th>'
                    f'<td class="num">{cover}</td><td class="sub">{e(size)}</td><td>{ez}</td><td>{psl}</td><td>{rd}</td></tr>')
    return rows


def election_table(rows):
    return ('<div class="wrapx"><table><thead><tr><th></th><th>Election</th><th class="num">Form 20</th><th>Files</th>'
            '<th>How hard to read</th><th>Polling-station list</th><th>Read into tables</th></tr></thead><tbody>'
            + "".join(rows) + "</tbody></table></div>")


def summary(st):
    """Two or three plain sentences about the state."""
    out = []
    for house, word in (("parliament", "Lok Sabha"), ("assembly", "assembly")):
        keys = [k for k in st["cells"] if k[0] == house and k[1].isdigit()]
        if house == "assembly" and st["code"] in NO_ASSEMBLY:
            continue
        if not keys:
            out.append(f"We have no {word} Form 20s yet.")
            continue
        full = sorted((k[1] for k in keys if avail(st, k) == "full"), reverse=True)
        some = sorted((k[1] for k in keys if avail(st, k) == "some"), reverse=True)
        s = f"Every Form 20 for {len(full)} {word} election{'s' if len(full) != 1 else ''}"
        s += f" ({', '.join(full)})" if full else ""
        s += f", and some for {len(some)} more ({', '.join(some)})." if some else "."
        out.append(s)
    lists = (st.get("ps") or {}).get("lists") or {}
    if lists:
        n = (st.get("ps") or {}).get("stations") or 0  # the newest list with a count
        out.append(f"{len(lists)} polling-station list{'s' if len(lists) != 1 else ''}"
                   + (f", {n:,} stations in the latest one." if n else ", as PDFs not yet counted."))
    else:
        why = PS_SOURCE.get(st["code"], ("", ""))[1]
        out.append("No polling-station list yet" + (f": {why}." if why else "."))
    return " ".join(out)


def ac_section(st):
    """For each election read into tables: its constituencies, as the Form 20s give them."""
    if not st.get("acs"):
        return ""
    keys = sorted(st["acs"], key=lambda k: (k[0] != "assembly", -int(k[1]) if k[1].isdigit() else 0))
    parts = []
    for i, k in enumerate(keys):
        acs = st["acs"][k]
        if len(acs) < 10:  # a by-election or a few Forms read: not yet a table
            continue
        nota = k[1].isdigit() and int(k[1]) >= 2014  # NOTA is a column from the 2013 elections on
        has_list = any(a["listed"] for a in acs.values())
        st_tot = sum(a["stations"] for a in acs.values())
        ok_tot = sum(a["stations_ok"] for a in acs.values())
        votes = sum(a["valid_votes"] for a in acs.values())
        rows = []
        for n in sorted(acs):
            a = acs[n]
            cand = a["candidates"] - (1 if nota else 0) if a["candidates"] else 0
            share = f"{a['stations_ok'] / a['stations']:.0%}" if a["stations"] else "—"
            lst = (f'<td class="num">{a["listed"]:,}</td>' if a["listed"] else '<td class="num faint">—</td>') if has_list else ""
            off = a["listed"] and a["stations"] and abs(a["stations"] - a["listed"]) > 0.1 * a["listed"]
            if not a["stations"]:  # the Form is in, its table not yet read (a scan waiting for OCR)
                rows.append(f'<tr><td class="num">{n}</td><td>{e(a["name"]) or "—"}</td>'
                            f'<td class="num faint">not read yet</td>{lst}<td></td><td></td><td></td></tr>')
                continue
            rows.append(f'<tr{" class=off" if off else ""}><td class="num">{n}</td><td>{e(a["name"]) or "—"}</td>'
                        f'<td class="num">{a["stations"]:,}</td>'
                        f'{lst}<td class="num">{share}</td><td class="num">{cand or "—"}</td>'
                        f'<td class="num">{a["valid_votes"]:,}</td></tr>')
        head = ('<tr><th class="num">AC</th><th>Constituency</th><th class="num">Polling stations<div class="sub">'
                'in the Form 20</div></th>' + ('<th class="num">Polling stations<div class="sub">in the CEO\'s list'
                '</div></th>' if has_list else "") + '<th class="num">Rows that<div class="sub">add up</div></th>'
                '<th class="num">Candidates</th><th class="num">Valid votes<div class="sub">at stations that add up'
                '</div></th></tr>')
        title = f"{HOUSE_NAME.get(k[0], k[0])} {k[1]}"
        parts.append(f'<details{" open" if not parts else ""}><summary><b>{e(title)}</b> · {len(acs)} constituencies · '
                     f'{st_tot:,} polling stations, {ok_tot / st_tot:.0%} adding up · {votes:,} valid votes</summary>'
                     f'<div class="wrapx"><table class="acs"><thead>{head}</thead><tbody>{"".join(rows)}</tbody>'
                     f'</table></div></details>')
    if not parts:
        return ""
    return ('<h2 id="constituencies">Constituencies</h2><p class="faint" style="font-size:14px">From the Form 20s read '
            'so far, one row an assembly constituency (for a Lok Sabha election, the constituency\'s part of it). '
            'Polling stations are the Form\'s station rows; candidates are the columns that add up to the valid votes, '
            'less NOTA from 2014; valid votes are those of the stations whose numbers add up, so they are short where '
            'rows do not, and postal votes are not counted. These are our readings, not official results. A row in yellow '
            'has more than 10% more or fewer stations than the CEO\'s list: most likely a page read twice or missed, '
            'so its votes are not to be trusted yet.</p>'
            + "".join(parts))


def render_state(st):
    ae = st["code"] not in NO_ASSEMBLY
    pn = PUBLIC_NOTES.get(st["code"], "")
    note = f'<div class="note">{e(pn)}</div>' if pn else ""
    byes = election_rows(st, ["parliament_bye", "assembly_bye"])
    ps = ps_rows(st)
    src = PS_SOURCE.get(st["code"], ("", ""))
    src = (src[0], re.sub(r"\s*\((download_ps)\)", "", src[1]))
    body = f"""<p class="crumb"><a href="../index.html#grid">← All states</a></p>
<h1>{e(st["name"])}</h1>
<p class="meta">{ceo_links(st)} · {ACS.get(st["code"]) or "no"} assembly constituencies · {PCS.get(st["code"])} Lok Sabha
constituenc{"ies" if PCS.get(st["code"]) != 1 else "y"}</p>
<p class="lede">{e(summary(st))}</p>{note}
<h2>Lok Sabha elections</h2>{election_table(election_rows(st, ["parliament"]))}
""" + (f"<h2>Assembly elections</h2>{election_table(election_rows(st, ['assembly']))}" if ae else "") + (
        f"<details><summary>By-elections ({len(byes)})</summary>{election_table(byes)}</details>" if byes else "") + f"""
""" + ac_section(st) + f"""
<h2>Polling-station lists</h2>
<p class="faint" style="font-size:14px">{e(cap(src[1])) + "." if src[1] else ""} Newest first.</p>
""" + ('<div class="wrapx"><table><thead><tr><th>List</th><th class="num">Stations</th><th>Files</th><th>Form</th></tr>'
       '</thead><tbody>' + "".join(ps) + '</tbody></table></div>' if ps else '<p>None yet.</p>') + f"""
<h2>What the marks mean</h2>{legend()}
<p class="faint" style="font-size:14px">"How hard to read" comes from looking at every file of each election (the
first page of each PDF): a spreadsheet or web table is easy, a PDF with a text layer takes some work, and a scanned
PDF or Hindi in an old font has to be read by OCR. The label is what most of the files are; the line under it counts
them.</p>"""
    desc = (f"Booth-wise election results (Form 20) and polling-station lists for {st['name']}'s Lok Sabha and "
            f"assembly elections: what has been collected, and what is ready to use.")
    ld = {"@context": "https://schema.org", "@type": "WebPage", "name": f"{st['name']}: Form 20 and polling stations",
          "description": desc, "about": {"@type": "Place", "name": st["name"]},
          "isPartOf": {"@type": "WebSite", "name": SITE_NAME}, "publisher": ORGPEDIA}
    if SITE_URL:
        ld = [ld, {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": SITE_NAME, "item": SITE_URL + "/"},
            {"@type": "ListItem", "position": 2, "name": st["name"],
             "item": f"{SITE_URL}/{STATE_DIR}/{st['code']}.html"}]}]
    return page(f"{st['name']}: booth-wise election results (Form 20) and polling-station lists", body, up="../",
                desc=desc, path=f"{STATE_DIR}/{st['code']}.html", ld=ld)


def write(path, text):
    p = OUT / path
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def main():
    global ROOT, OUT, OLD_DATA
    ap = argparse.ArgumentParser(description="Build the Open Booth Data site.")
    ap.add_argument("--root", default=str(SRC.parent.parent), help="the folder with the <code>-form20 repositories")
    ap.add_argument("--out", default=str(SRC.parent / "docs"), help="where to write the site")
    ap.add_argument("--old-data", default="", help="data_ec_form20, to look at files not yet in the repositories")
    a = ap.parse_args()
    ROOT, OUT = Path(a.root).expanduser().resolve(), Path(a.out).expanduser().resolve()
    OLD_DATA = Path(a.old_data).expanduser().resolve() if a.old_data else None
    try:
        cache = json.loads(CACHE_FILE.read_text())
    except (OSError, ValueError):
        cache = {}
    states = collect()
    count_stations(states, cache)
    pr = probe(states, cache, budget=float(os.environ.get("PROBE_SECONDS", "150")))
    global CACHE
    CACHE = cache
    for s in states:
        s["acs"] = read_acs(s)
        s["read"] = read_summary(s)
        s["probe"] = pr
    CACHE_FILE.write_text(json.dumps(cache, indent=0, sort_keys=True) + "\n")
    write("index.html", render_index(states))
    for s in states:
        write(f"{STATE_DIR}/{s['code']}.html", render_state(s))
    write("about.html", page(
        "About Open Booth Data: why we collect booth-wise election results", ABOUT, desc=(
            "Why and how we collect India's Form 20 polling-station results and polling-station lists from every "
            "state's Chief Electoral Officer, and turn them into open, checked tables."), path="about.html",
        ld={"@context": "https://schema.org", "@type": "AboutPage", "name": f"About {SITE_NAME}",
            "publisher": ORGPEDIA}))
    write("404.html", page(
        "Page not found · Open Booth Data", '<h1>Page not found</h1><p class="lede">That page is not here. '
        '<a href="/index.html">See every state</a> or <a href="/about.html">read about the project</a>.</p>',
        desc="Page not found.", path="404.html").replace('<meta name="robots" content="index,follow">',
                                                       '<meta name="robots" content="noindex">'))
    (OUT / "assets").mkdir(parents=True, exist_ok=True)
    for f in ASSETS.iterdir():
        if f.is_file():
            shutil.copy2(f, OUT / "assets" / f.name)
    pages = ["index.html", "about.html"] + [f"{STATE_DIR}/{s['code']}.html" for s in states]
    if SITE_URL:
        today = datetime.now(IST).date().isoformat()
        write("sitemap.xml", '<?xml version="1.0" encoding="UTF-8"?>\n'
              '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
              + "".join(f"<url><loc>{SITE_URL}/{'' if p == 'index.html' else p}</loc><lastmod>{today}</lastmod></url>\n"
                        for p in pages) + "</urlset>\n")
        write("robots.txt", f"User-agent: *\nAllow: /\nSitemap: {SITE_URL}/sitemap.xml\n")
        write("CNAME", re.sub(r"^https?://", "", SITE_URL) + "\n")
    write(".nojekyll", "")
    write("status.json", json.dumps({
        "updated": datetime.now(IST).isoformat(timespec="seconds"),
        "availability": [{"code": c, "name": n, "means": d} for c, _, n, d in AVAIL],
        "processing": [{"code": c, "name": n, "means": d} for c, n, d in PROC],
        "states": [{"code": s["code"], "name": s["name"], "acs": ACS.get(s["code"]), "pcs": PCS.get(s["code"]),
                    "ceo": CEO.get(s["code"], ("", ""))[0],
                    "elections": [{"election": el, "year": y, "availability": avail(s, (el, y)), "processing": proc(s, (el, y)), **c,
                                   "ease": (ease_of(pr.get((s["code"], el, y))) or ("", ""))[1],
                                   "files_by_kind": dict(pr.get((s["code"], el, y)) or {})}
                                  for (el, y), c in sorted(s["cells"].items())]}
                   for s in states]}, indent=1))
    files = sum(c["files"] for s in states for c in s["cells"].values())
    print(f"wrote {OUT}: {len(states)} state pages, {files:,} Form 20 files"
          + ("" if SITE_URL else " (no SITE_URL: no sitemap, robots.txt, CNAME or canonical links)"))


if __name__ == "__main__":
    main()
