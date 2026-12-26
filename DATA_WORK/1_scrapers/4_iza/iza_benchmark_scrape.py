#!/usr/bin/env python3
"""
IZA benchmark scraper (RePEc Genealogy + EDIRC + IDEAS)

Collects three datasets in one pass.
A  Department benchmark (H4). For every IZA Research Affiliate it finds the PhD
   department in RePEc, lists all RePEc-registered alumni of that department who
   graduated within +/- WINDOW years of an affiliate, and records each alum's PhD
   advisors and NEP fields (to identify labour economists).
B  Within-advisor layer. For every advisor matched to the IZA directory it reads
   the advisor's Genealogy student list.
C  Quality at entry (H5). OpenAlex author records (works and citations by year)
   for every affiliate.

Matching against the IZA member list and the estimation are done afterwards,
so this script only collects and parses.

Install   pip install requests pandas openpyxl
Run       python iza_benchmark_scrape.py   (from its own folder, reads and writes in 3_data/4_iza)
Optional  --affiliates FILE  --out FOLDER  --window 1  --delay 1.0  --min-student-year 1998
          --skip-ideas  --skip-openalex  --openalex-key KEY

Raw HTML is cached in OUT/cache, so the script can be stopped and restarted
at any time without refetching. Send back the OUT folder zipped (cache included
if the parse diagnostics at the end look poor).
"""
import argparse
import hashlib
import json
import re
import sys
import time
from urllib.parse import quote
from difflib import SequenceMatcher
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

import pandas as pd
import requests

GEN = "https://genealogy.repec.org"
EDIRC = "https://edirc.repec.org/data/{}.html"
IDEAS = "https://ideas.repec.org/{}/{}.html"
UA = "Mozilla/5.0 (compatible; academic-research-scraper; IZA benchmark)"
RID = r"p[a-z]{2}\d+"  # RePEc short-id pattern, e.g. pbh204

# ---------------------------------------------------------------- utilities
class Fetcher:
    def __init__(self, cache_dir, delay, offline=False):
        self.offline = offline
        self.last_status = None
        self.cache = Path(cache_dir)
        self.cache.mkdir(parents=True, exist_ok=True)
        self.delay = delay
        self.s = requests.Session()
        self.s.headers["User-Agent"] = UA
        self.n_net = 0

    def get(self, url, keep=True, tries=4):
        f = self.cache / (hashlib.sha1(url.encode()).hexdigest() + ".html")
        if f.exists():
            t = f.read_text(encoding="utf-8", errors="replace")
            return None if t == "__404__" else t
        if self.offline:
            return None
        for attempt in range(tries):
            try:
                r = self.s.get(url, timeout=30)
                self.n_net += 1
                self.last_status = r.status_code
                time.sleep(self.delay)
                if r.status_code == 404:
                    f.write_text("__404__")
                    return None
                if r.status_code == 200:
                    r.encoding = r.apparent_encoding or "utf-8"
                    if keep:
                        f.write_text(r.text, encoding="utf-8")
                    return r.text
                time.sleep(5 * (attempt + 1))
            except requests.RequestException as e:
                self.last_status = type(e).__name__
                time.sleep(5 * (attempt + 1))
        print(f"  ! failed ({self.last_status}) {url.split('&api_key=')[0]}", file=sys.stderr)
        return None


def norm(s):
    if not isinstance(s, str):
        return ""
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = re.sub(r"[^a-zA-Z\s,]", " ", s).lower()
    return re.sub(r"\s+", " ", s).strip()


PARTICLES = {"van", "von", "de", "der", "den", "di", "da", "del", "della",
             "la", "le", "du", "dos", "das", "ten", "ter", "zu", "y"}


def split_name(name):
    """Return (surname, [given names]) from 'Last, First' or 'First Last'."""
    n = norm(name)
    if "," in n:
        last, first = n.split(",", 1)
        return last.strip(), first.split()
    toks = n.replace(",", " ").split()
    if not toks:
        return "", []
    i = len(toks) - 1
    while i > 0 and toks[i - 1] in PARTICLES:
        i -= 1
    return " ".join(toks[i:]), toks[:i]


def name_key(name):
    last, first = split_name(name)
    return (last, first[0] if first else "")


# ---------------------------------------------------------------- parsers
# RePEc pages use upper-case tags (<A HREF=...>, <LI>, <H2>), so every pattern is case-insensitive.
TAG = re.compile(r"<[^>]+>")


def strip_tags(x):
    return re.sub(r"\s+", " ", TAG.sub(" ", x)).strip()


def parse_list(html):
    """genealogy list.html -> DataFrame(gen_id, name, year)."""
    pat = re.compile(r'<a\s+href="[^"]*pages/(' + RID + r')\.html"[^>]*>([^<]+)</a>\s*(?:\((\d{4})\))?', re.I)
    rows = [(m.group(1), re.sub(r"\s+", " ", m.group(2)).strip(), m.group(3)) for m in pat.finditer(html)]
    df = pd.DataFrame(rows, columns=["gen_id", "name", "year"]).drop_duplicates("gen_id")
    df["year"] = pd.to_numeric(df["year"], errors="coerce")
    return df


def _section(html, start_pat, end_pat):
    m = re.search(start_pat, html, re.I | re.S)
    if not m:
        return None
    rest = html[m.end():]
    e = re.search(end_pat, rest, re.I | re.S)
    return rest[: e.start()] if e else rest


def _entries(sec):
    """Split an <OL> section on <LI> and return (text, gen_id, edirc_code) per item."""
    out = []
    for li in re.split(r"<li\b[^>]*>", sec, flags=re.I)[1:]:
        gid = re.search(r'pages/(' + RID + r')\.html', li, re.I)
        dep = re.search(r"edirc\.repec\.org/data/([a-z0-9]+)\.html", li, re.I)
        out.append((strip_tags(li.split("(<", 1)[0] if "(<" in li else li), gid.group(1) if gid else None,
                    dep.group(1).lower() if dep else None, li))
    return out


def parse_person(html, own_id):
    """Genealogy person page -> dict(dept, depts, year, advisors[list of (name,id)], ideas_url)."""
    out = {"dept": None, "depts": [], "year": None, "advisors": [], "ideas_url": None,
           "adv_section_found": False}
    if not html:
        return out
    grad = _section(html, r"<h2>\s*Graduate studies\s*</h2>", r"<h2>") or ""
    d = re.findall(r"edirc\.repec\.org/data/([a-z0-9]+)\.html", grad, re.I)
    out["depts"] = list(dict.fromkeys(x.lower() for x in d))
    out["dept"] = out["depts"][0] if out["depts"] else None
    y = re.search(r"\bin\s+((?:19|20)\d{2})\b", grad)
    if y:
        out["year"] = int(y.group(1))
    m = re.search(r"ideas\.repec\.org/([a-z])/" + re.escape(own_id) + r"\.html", html, re.I)
    if m:
        out["ideas_url"] = IDEAS.format(m.group(1).lower(), own_id)
    sec = _section(html, r"<h2>\s*Advisors?\s*</h2>", r"<h2>\s*Students?\s*</h2>|</div>")
    if sec is not None:
        out["adv_section_found"] = True
        advs, seen = [], set()
        for txt, gid, _, _ in _entries(sec):
            if not txt or re.search(r"no advisor listed|help complete", txt, re.I) or gid == own_id:
                continue
            k = gid or norm(txt)
            if k not in seen:
                seen.add(k)
                advs.append((txt, gid))
        out["advisors"] = advs
    return out


def parse_students(html, own_id):
    """Genealogy person page -> list of (gen_id, name, year, dept) from the Students section."""
    if not html:
        return []
    sec = _section(html, r"<h2>\s*Students?\s*</h2>", r"</div>")
    if not sec:
        return []
    rows, dept, seen = [], None, set()
    for txt, gid, dep, raw in _entries(sec):
        if dep and not gid:
            dept = dep          # department heading line
            continue
        if re.search(r"no student listed", txt, re.I):
            continue
        m = re.match(r"((?:19|20)\d{2})\s+(.*)", txt)
        yr, nm = (int(m.group(1)), m.group(2).strip()) if m else (None, txt)
        k = gid or norm(nm)
        if nm and gid != own_id and k not in seen:
            seen.add(k)
            rows.append((gid, nm, yr, dept))
    return rows


def parse_alumni(html):
    """EDIRC department page -> list of (gen_id, name, year) from the 'Registered alumni' tab."""
    if not html:
        return []
    sec = _section(html, r'id="alumni"\s+role="tabpanel"|Registered alumni from this institution', r"</ol>")
    if not sec:
        return []
    pat = re.compile(r'<a\s+href="[^"]*?/([a-z])/(' + RID + r')\.html"[^>]*>([^<]+)</a>\s*(?:\((\d{4})\))?', re.I)
    rows = [(m.group(2), re.sub(r"\s+", " ", m.group(3)).strip(), int(m.group(4)) if m.group(4) else None)
            for m in pat.finditer(sec)]
    return list(dict.fromkeys(rows))


def parse_nep(html):
    """IDEAS profile -> {field: number of announcements} from the 'NEP Fields' section."""
    if not html:
        return {}
    sec = _section(html, r"<h3>\s*NEP Fields\s*</h3>", r"</ol>") or ""
    return {f.lower(): int(n) for f, n in
            re.findall(r"NEP-([A-Z]{3})</a>\s*:\s*<b>[^<]*</b>\s*\((\d+)\)", sec, re.I)}


def inst_sim(a, b):
    a, b = norm(a), norm(b)
    if not a or not b:
        return 0.0
    return SequenceMatcher(None, a, b).ratio()


def openalex_pick(js, name, insts):
    """Choose the OpenAlex author that best matches name and institutions."""
    best, best_sc = None, -1
    last, first = split_name(name)
    for c in (js or {}).get("results", []):
        cl, cf = split_name(c.get("display_name", ""))
        if cl != last:
            continue
        sc = 1.0
        if first and cf and cf[0] == first[0]:
            sc += 1.0
        if first and cf and cf[0][:1] != first[0][:1]:
            continue
        names = [x.get("display_name", "") for x in c.get("last_known_institutions") or []]
        names += [(x.get("institution") or {}).get("display_name", "") for x in c.get("affiliations") or []]
        sim = max([inst_sim(n, i) for n in names for i in insts if i] or [0])
        sc += 2.0 * sim
        if sc > best_sc:
            best, best_sc = c, sc
    return best, best_sc

# ---------------------------------------------------------------- institution -> EDIRC department
RANK_PAGES = ["https://ideas.repec.org/top/top.inst.students.html",
              "https://ideas.repec.org/top/top.inst.students10.html"]
GENERIC = {"university", "of", "the", "at", "in", "and", "universitat", "universite", "universita",
           "universidad", "universiteit", "uni"}
ALIASES = {
    "mit": "massachusetts institute of technology", "lse": "london school of economics",
    "ucl": "university college london", "uc berkeley": "university of california berkeley",
    "ucla": "university of california los angeles", "nyu": "new york university",
    "upf": "pompeu fabra", "lmu munich": "ludwig maximilians munchen", "university of munich lmu": "ludwig maximilians munchen",
    "ludwig maximilians universitat munchen": "ludwig maximilians munchen", "eui": "european university institute",
    "free university of berlin": "freie berlin", "freie universitat berlin": "freie berlin",
    "goethe university frankfurt": "goethe frankfurt", "kiel university": "kiel", "ruhr university bochum": "ruhr bochum",
    "university of cologne": "koln", "universitat hamburg": "hamburg", "university of hamburg": "hamburg",
    "eth zurich": "eidgenossische technische hochschule zurich",
}


def build_dept_entries(F):
    """Ranking pages list departments with their EDIRC links -> list of (code, row text)."""
    entries = []
    for u in RANK_PAGES:
        html = F.get(u) or ""
        for seg in re.split(r"<tr\b|<li\b|<br\s*/?>|</p>", html, flags=re.I):
            codes = re.findall(r"edirc\.repec\.org/data/([a-z0-9]+)\.html", seg, re.I)
            if codes:
                entries.append((codes[-1].lower(), norm(strip_tags("<" + seg))))
    return list(dict.fromkeys(entries))


def inst_tokens(inst):
    x = re.sub(r"\(.*?\)", " ", str(inst)).split("/")[0].split(";")[0]
    x = norm(x).replace(",", " ")
    x = re.sub(r"\s+", " ", x).strip()
    x = ALIASES.get(x, x)
    return [t for t in x.split() if t not in GENERIC and len(t) > 1]


def map_inst(inst, entries):
    toks = inst_tokens(inst)
    if not toks:
        return None
    best, best_key = None, None
    for code, text in entries:
        words = set(text.replace(",", " ").split())
        if not all(t in words for t in toks):
            continue
        key = (("department of economics" in text) * 2 + ("economics" in text), -len(text))
        if best_key is None or key > best_key:
            best, best_key = code, key
    return best

# ---------------------------------------------------------------- main
def load_affiliates(path):
    raw = pd.read_excel(path, sheet_name="Researchers", header=None)
    hdr = raw.index[raw.iloc[:, 0].astype(str).str.strip() == "Researcher IZA ID"][0]
    df = pd.read_excel(path, sheet_name="Researchers", header=hdr)
    df = df[df["Researcher IZA ID"].notna()].copy()
    df["PhD year"] = pd.to_numeric(df["PhD year"], errors="coerce")
    return df


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--affiliates", default="../../3_data/4_iza/IZA_advisor_membership_check.xlsx")
    ap.add_argument("--out", default="../../3_data/4_iza/iza_benchmark")
    ap.add_argument("--window", type=int, default=1)
    ap.add_argument("--delay", type=float, default=1.0)
    ap.add_argument("--min-student-year", type=int, default=1998)
    ap.add_argument("--skip-ideas", action="store_true")
    ap.add_argument("--skip-openalex", action="store_true")
    ap.add_argument("--openalex-key", default=None)
    ap.add_argument("--offline", action="store_true", help="use cached pages only")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(exist_ok=True)
    F = Fetcher(out / "cache", a.delay, a.offline)

    # 1. genealogy master list
    print("1/8  RePEc Genealogy master list")
    gl = parse_list(F.get(f"{GEN}/list.html") or "")
    print(f"     {len(gl):,} people listed")
    gl["key"] = gl["name"].map(name_key)
    by_key = defaultdict(list)
    for r in gl.itertuples():
        by_key[r.key].append(r)

    # 2. locate affiliates in genealogy
    print("2/8  Matching affiliates to genealogy pages")
    aff = load_affiliates(a.affiliates)
    ids, how = [], []
    for r in aff.itertuples():
        ev = str(aff.loc[r.Index, "Advisor evidence URL"]) if "Advisor evidence URL" in aff else ""
        m = re.search(r"genealogy\.repec\.org/pages/(" + RID + r")\.html", ev)
        if m:
            ids.append(m.group(1)); how.append("evidence URL"); continue
        cands = by_key.get(name_key(aff.loc[r.Index, "Researcher"]), [])
        y = aff.loc[r.Index, "PhD year"]
        if len(cands) > 1 and pd.notna(y):
            cands = [c for c in cands if pd.isna(c.year) or abs(c.year - y) <= 2]
        if len(cands) == 1:
            ids.append(cands[0].gen_id); how.append("name match")
        else:
            ids.append(None); how.append("ambiguous" if cands else "not in genealogy")
    aff["gen_id"], aff["gen_match"] = ids, how
    print("     " + ", ".join(f"{k} {v}" for k, v in Counter(how).items()))

    # 3. affiliate pages -> PhD department
    print("3/8  Affiliate genealogy pages")
    recs = {}
    for gid in aff["gen_id"].dropna().unique():
        recs[gid] = parse_person(F.get(f"{GEN}/pages/{gid}.html"), gid)
    aff["dept"] = aff["gen_id"].map(lambda g: recs.get(g, {}).get("dept") if g else None)
    aff["gen_advisors"] = aff["gen_id"].map(
        lambda g: "; ".join(n for n, _ in recs.get(g, {}).get("advisors", [])) if g else None)
    # extend department to unmatched affiliates via PhD-institution name
    inst2dept = (aff.dropna(subset=["dept"]).groupby("PhD institution")["dept"]
                 .agg(lambda s: s.value_counts().index[0]).to_dict())
    miss = aff["dept"].isna()
    aff.loc[miss, "dept"] = aff.loc[miss, "PhD institution"].map(inst2dept)
    aff["dept_source"] = ["genealogy" if not m else ("institution map" if pd.notna(d) else None)
                          for m, d in zip(miss, aff["dept"])]
    # remaining institutions: look them up in the IDEAS department rankings
    entries = build_dept_entries(F)
    known = aff[aff["dept_source"].eq("genealogy")]
    hit = sum(map_inst(i, entries) == d for i, d in zip(known["PhD institution"], known["dept"]))
    still = aff["dept"].isna() & aff["PhD institution"].notna()
    rmap = {i: map_inst(i, entries) for i in aff.loc[still, "PhD institution"].unique()}
    aff.loc[still, "dept"] = aff.loc[still, "PhD institution"].map(rmap)
    aff.loc[still & aff["dept"].notna(), "dept_source"] = "ranking map"
    pd.DataFrame([{"PhD institution": k, "dept": v} for k, v in rmap.items()]).to_csv(out / "inst_dept_map.csv", index=False)
    print(f"     ranking pages gave {len(entries)} departments; mapped {sum(v is not None for v in rmap.values())} "
          f"of {len(rmap)} remaining institutions (check: same code as Genealogy for {hit} of {len(known)})")
    print(f"     department found for {aff['dept'].notna().sum()} of {len(aff)} affiliates, "
          f"{aff['dept'].nunique()} departments")

    # 4. alumni of those departments within the window
    print("4/8  EDIRC alumni lists")
    cells = aff.dropna(subset=["dept", "PhD year"]).groupby("dept")["PhD year"].apply(lambda s: sorted(set(int(x) for x in s)))
    aff_ids = set(aff["gen_id"].dropna())
    alumni = []
    for dept, years in cells.items():
        for gid, nm, yr in parse_alumni(F.get(EDIRC.format(dept))):
            if yr is None or gid in aff_ids:
                continue
            near = [y for y in years if abs(yr - y) <= a.window]
            if near:
                alumni.append({"gen_id": gid, "name": nm, "phd_year": yr, "dept": dept,
                               "cell_years": ";".join(map(str, near))})
    al = pd.DataFrame(alumni).drop_duplicates(["gen_id", "dept"])
    print(f"     {len(al):,} comparison alumni in window +/-{a.window}")

    # 5. alumni genealogy pages -> advisors
    print(f"5/8  Alumni genealogy pages (about {len(al) * a.delay / 60:.0f} min uncached)")
    adv_n, adv_i, depts_seen, found = [], [], [], []
    for i, r in enumerate(al.itertuples(), 1):
        p = parse_person(F.get(f"{GEN}/pages/{r.gen_id}.html"), r.gen_id)
        recs[r.gen_id] = p
        adv_n.append("; ".join(n for n, _ in p["advisors"]))
        adv_i.append("; ".join(g or "" for _, g in p["advisors"]))
        depts_seen.append(";".join(p["depts"]))
        found.append(p["adv_section_found"])
        if i % 100 == 0:
            print(f"     {i}/{len(al)}")
    if len(al):
        al["advisors"], al["advisor_ids"], al["page_depts"], al["adv_section_found"] = adv_n, adv_i, depts_seen, found


    # 6. matched advisors -> their Genealogy student lists
    print("6/8  Student lists of advisors matched to IZA")
    am = pd.read_excel(a.affiliates, sheet_name="Advisor matches")
    am = am[am["Membership match"].astype(str).eq("Matched")].copy()
    rid2gid = dict(zip(aff["Researcher IZA ID"].astype(str), aff["gen_id"]))
    adv_gid = []
    for _, r in am.iterrows():
        g = None
        rec_name, iza_name = str(r["Advisor as recorded"]), str(r["Member name in IZA list"])
        aff_g = rid2gid.get(str(r["Researcher IZA ID"]))
        if aff_g and aff_g in recs:
            sur = split_name(rec_name)[0]
            for nm, gid in recs[aff_g]["advisors"]:
                if gid and split_name(nm)[0] == sur:
                    g = gid; break
        if g is None:
            c = by_key.get(name_key(iza_name), []) or by_key.get(name_key(rec_name), [])
            if len(c) == 1:
                g = c[0].gen_id
        adv_gid.append(g)
    am["advisor_gen_id"] = adv_gid
    am["Member IZA ID"] = pd.to_numeric(am["Member IZA ID"], errors="coerce").astype("Int64")
    adv_tab = am.drop_duplicates("Member IZA ID")[["Member IZA ID", "Member name in IZA list", "Member institution", "advisor_gen_id"]]
    print(f"     {adv_tab['advisor_gen_id'].notna().sum()} of {len(adv_tab)} matched advisors located in Genealogy")
    st_rows = []
    for _, r in adv_tab.dropna(subset=["advisor_gen_id"]).iterrows():
        html = F.get(f"{GEN}/pages/{r['advisor_gen_id']}.html")
        for gid, nm, yr, sdept in parse_students(html, r["advisor_gen_id"]):
            if yr is not None and yr < a.min_student_year:
                continue
            st_rows.append({"advisor_iza_id": r["Member IZA ID"], "advisor_name": r["Member name in IZA list"],
                            "advisor_gen_id": r["advisor_gen_id"],
                            "student_gen_id": gid, "student_name": nm, "student_year": yr, "student_dept": sdept,
                            "student_is_listed_affiliate": bool(gid) and gid in aff_ids})
    st = pd.DataFrame(st_rows, columns=["advisor_iza_id", "advisor_name", "advisor_gen_id", "student_gen_id",
                                        "student_name", "student_year", "student_dept", "student_is_listed_affiliate"])
    print(f"     {len(st):,} advisor-student links from {a.min_student_year} on")

    # 7. IDEAS profiles -> NEP fields
    if not a.skip_ideas:
        targets = list(aff["gen_id"].dropna().unique())
        targets += list(al["gen_id"]) if len(al) else []
        targets += list(st["student_gen_id"].dropna()) if len(st) else []
        targets = list(dict.fromkeys(targets))
        print(f"7/8  IDEAS profiles for NEP fields ({len(targets)}, about {len(targets) * a.delay / 60:.0f} min uncached)")
        nep = {}
        for i, gid in enumerate(targets, 1):
            u = recs.get(gid, {}).get("ideas_url")
            html = F.get(u, keep=True) if u else (F.get(IDEAS.format("f", gid)) or F.get(IDEAS.format("e", gid)))
            nep[gid] = parse_nep(html)
            if i % 100 == 0:
                print(f"     {i}/{len(targets)}")
        aff["nep"] = aff["gen_id"].map(lambda g: json.dumps(nep.get(g, {})) if g else None)
        if len(al):
            al["nep"] = al["gen_id"].map(lambda g: json.dumps(nep.get(g, {})))
        if len(st):
            st["student_nep"] = st["student_gen_id"].map(lambda g: json.dumps(nep.get(g, {})) if isinstance(g, str) else None)
    else:
        print("7/8  skipped IDEAS")

    # 8. OpenAlex author records for affiliates
    oa = pd.DataFrame()
    if not a.skip_openalex:
        print(f"8/8  OpenAlex author records ({len(aff)})")
        rows, fails = [], 0
        for r in aff.itertuples():
            if fails >= 5:
                print("     OpenAlex keeps refusing requests, stopping this step. Rerun with --openalex-key KEY.")
                break
            nm = aff.loc[r.Index, "Researcher"]
            last, first = split_name(nm)
            q = (" ".join(first) + " " + last).strip()
            u = f"https://api.openalex.org/authors?search={quote(q)}&per-page=25"
            if a.openalex_key:
                u += f"&api_key={a.openalex_key}"
            txt = F.get(u, tries=2)
            fails = 0 if txt else fails + 1
            try:
                js = json.loads(txt) if txt else {}
            except ValueError:
                js = {}
            insts = [aff.loc[r.Index, "Researcher institution"], aff.loc[r.Index, "PhD institution"]]
            c, sc = openalex_pick(js, nm, [i for i in insts if isinstance(i, str)])
            rows.append({
                "Researcher IZA ID": aff.loc[r.Index, "Researcher IZA ID"], "Researcher": nm,
                "oa_candidates": len(js.get("results", [])) if js else 0,
                "oa_id": c.get("id") if c else None, "oa_name": c.get("display_name") if c else None,
                "oa_score": round(sc, 2) if c else None,
                "oa_works": c.get("works_count") if c else None,
                "oa_cited": c.get("cited_by_count") if c else None,
                "oa_h": (c.get("summary_stats") or {}).get("h_index") if c else None,
                "oa_insts": "; ".join(x.get("display_name", "") for x in (c.get("last_known_institutions") or [])) if c else None,
                "oa_counts_by_year": json.dumps(c.get("counts_by_year", [])) if c else None,
            })
        oa = pd.DataFrame(rows)
        print(f"     matched {oa['oa_id'].notna().sum()} of {len(oa)}")
    else:
        print("8/8  skipped OpenAlex")

    aff.to_csv(out / "affiliates_genealogy.csv", index=False)
    al.to_csv(out / "comparison_alumni.csv", index=False)
    st.to_csv(out / "advisor_students.csv", index=False)
    adv_tab.to_csv(out / "matched_advisors_genealogy.csv", index=False)
    if len(oa):
        oa.to_csv(out / "openalex_affiliates.csv", index=False)

    # diagnostics
    g = aff[aff["Advisor source"].astype(str).eq("RePEc Genealogy") & aff["gen_id"].notna()]
    ok = sum(
        bool(set(split_name(x)[0] for x in str(s).split(";") if x.strip())
             & set(split_name(x)[0] for x in str(t).split(";") if x.strip()))
        for s, t in zip(g["PhD advisors as recorded"], g["gen_advisors"]))
    diag = {
        "genealogy_list_size": len(gl),
        "affiliate_match": dict(Counter(how)),
        "affiliates_with_dept": int(aff["dept"].notna().sum()),
        "departments": int(aff["dept"].nunique()),
        "dept_source": {str(k): int(v) for k, v in aff["dept_source"].value_counts(dropna=False).items()},
        "comparison_alumni": len(al),
        "alumni_with_advisor_section": int(al["adv_section_found"].sum()) if len(al) else 0,
        "alumni_with_any_advisor": int((al["advisors"].str.len() > 0).sum()) if len(al) else 0,
        "validation_genealogy_sourced_affiliates": len(g),
        "validation_advisor_surname_agrees": ok,
        "matched_advisors_in_genealogy": int(adv_tab["advisor_gen_id"].notna().sum()),
        "advisor_student_links": len(st),
        "openalex_matched": int(oa["oa_id"].notna().sum()) if len(oa) else 0,
        "network_requests": F.n_net,
    }
    (out / "diagnostics.json").write_text(json.dumps(diag, indent=2))
    print(json.dumps(diag, indent=2))
    print(f"\nDone. Zip the folder '{out}' and send it back with the full IZA member list.")


if __name__ == "__main__":
    main()
