"""
NACID audit desk
================
A local review tool for the scraper output (sheets `events` and `jury_long`).

    pip install streamlit pandas openpyxl
    streamlit run nacid_audit_app.py

What it does
  1. You upload the Excel file. Nothing leaves your computer.
  2. Every entry is checked automatically and gets a verdict, "pass" or "review".
  3. You work through the review queue. Each decision is appended to a log on disk the moment
     you click, with time, reviewer, the item, the decision and your note. Nothing is overwritten,
     so a changed mind shows up as a second line.
  4. Export gives an audited workbook with the same two sheets plus `Person_Key_Audited`,
     which the R Markdown analysis uses directly, and the full item list and decision log.

The log lives in ./audit_store/<file name>_<hash>/decisions.csv, so closing the browser loses nothing.
"""
import hashlib
import io
import json
import re
from datetime import datetime, timezone
from difflib import SequenceMatcher
from pathlib import Path

import pandas as pd

APP_VERSION = "1.1"
STORE = Path("audit_store")
SESSION_EXT = ".nacidaudit"          # the progress file written next to the workbook
HAB = ("Доцент", "Професор")
L = r"[^\W\d_]"                      # any letter, Cyrillic or Latin

# ============================================================================
# 1. NAME CLEANING (same rules as the R Markdown file)
# ============================================================================
TITLE_WORDS = {"д-р", "дн", "дикн", "дфзн", "дмн", "дин", "дсн", "дпн", "дисн", "дтн", "phd", "dr", "prof", "assoc", "assist",
               "гл", "ас", "проф", "доц", "акад", "чл", "кор", "чл-кор", "инж", "арх",
               "професор", "доцент", "доктор", "асистент", "главен", "академик", "науки", "науките"}
NOT_A_PERSON = re.compile(r"не\s+се\s+изисква|неприложимо|^\s*няма\s*$|^\s*n/?a\s*$|^\s*-+\s*$", re.I)
DATE_RE = re.compile(r"(?<!\d)(\d{1,2})\.(\d{1,2})\.(\d{4})(?!\d)")


def norm(s):
    return re.sub(r"\s+", " ", str(s if s is not None else "").replace(" ", " ")).strip()


def to_date(s):
    m = DATE_RE.search(str(s or ""))
    try:
        return pd.Timestamp(int(m.group(3)), int(m.group(2)), int(m.group(1))) if m else pd.NaT
    except ValueError:
        return pd.NaT


def field(all_fields, label):
    """Value of "Label: value" inside the All_Fields column."""
    if all_fields is None or (isinstance(all_fields, float) and pd.isna(all_fields)):
        return None
    for part in str(all_fields).split(" | "):
        if part.startswith(label + ":"):
            return norm(part[len(label) + 1:])
    return None


def is_initial(t):
    return t.endswith(".") or len(t) == 1


def strip_titles(s):
    s = re.sub("[–—]", "-", str(s))
    s = re.sub(rf"(?i)(?<!{L})ст\.?\s*н\.?\s*с\.?(\s*[IVX]+\s*ст\.?)?(?!{L})", " ", s)
    s = re.sub(rf"(?i)(?<!{L})гл\.?\s*ас(истент)?\.?(?!{L})", " ", s)
    s = re.sub(rf"(?i)(доктор\s+)?на\s+{L}+\s+науки", " ", s)
    s = re.sub(rf"(?i)(?<!{L})ph\.?\s*d\.?(?!{L})", " ", s)
    return s


def std_name(s):
    s = norm(re.sub("[–—]", "-", str(s)))
    s = re.sub(r"\.(?=\S)", ". ", s)
    s = re.sub(r"\s*-\s*[A-ZА-Я]{2,}(?![a-zа-я]).*$", "", s)        # "... - ИИИ при БАН"
    s = re.sub(r"\s+при\s+.*$", "", s)
    s = re.sub(r"\s+-\s+[a-zа-я].*$", "", s)                          # "... - декан"
    s = re.sub(rf"\s*-\s*(?={L}{{2}})", "-", s)                       # "Хубенова - Делисивкова"
    keep = []
    for w in s.split():
        b = w.strip(",;:()[]\"„“”")
        if not b or not re.search(L, b):
            continue
        if b[0].islower() and (b.endswith(".") or len(b) <= 2):
            continue
        if b.rstrip(".").lower() in TITLE_WORDS or re.fullmatch(r"I{1,3}|IV|V", b):
            continue
        keep.append("-".join(p[:1].upper() + p[1:].lower() for p in b.split("-") if p))
    return " ".join(keep)


def split_people(raw):
    if raw is None or (isinstance(raw, float) and pd.isna(raw)) or NOT_A_PERSON.search(str(raw)):
        return []
    out = [std_name(c) for c in re.split(r"[;,\n]", strip_titles(raw))]
    return [o for o in out if len(o.split()) >= 2]


def name_key(std):
    w = str(std).split()
    return f"{w[0]} {w[-1]}" if len(w) >= 2 else " ".join(w)


def middle(std):
    w = str(std).split()
    return " ".join(w[1:-1]) if len(w) > 2 else ""


def sim(a, b):
    return SequenceMatcher(None, a, b).ratio()


def same_middle(a, b):
    if re.fullmatch(r"[A-ZА-Я]\.?", a) or re.fullmatch(r"[A-ZА-Я]\.?", b):
        return a[:1] == b[:1]
    return sim(a, b) >= 0.6


TRANSLIT = {"а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ж": "zh", "з": "z", "и": "i", "й": "y", "к": "k",
            "л": "l", "м": "m", "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u", "ф": "f", "х": "h",
            "ц": "ts", "ч": "ch", "ш": "sh", "щ": "sht", "ъ": "a", "ь": "y", "ю": "yu", "я": "ya"}


def latin(s):
    return "".join(TRANSLIT.get(c, c) for c in s.lower())


def is_latin(s):
    return bool(re.search("[A-Za-z]", s)) and not re.search("[А-Яа-я]", s)


def item_id(*parts):
    return hashlib.sha1("|".join(str(p) for p in parts).encode("utf-8")).hexdigest()[:12]


# ============================================================================
# 2. LOADING AND AUTOMATIC CHECKS
# ============================================================================
def load_workbook(data: bytes):
    ev = pd.read_excel(io.BytesIO(data), sheet_name="events", dtype=str)
    lg = pd.read_excel(io.BytesIO(data), sheet_name="jury_long", dtype=str)
    ev = ev[ev["Section"].notna() & (ev["Section"] != "")].copy() if "Section" in ev else ev
    ev_all = pd.read_excel(io.BytesIO(data), sheet_name="events", dtype=str)
    for col in ("Defense_Date", "All_Fields", "ERROR", "Institution", "Rank_or_Degree"):
        if col not in ev:
            ev[col] = None
    # An event is identified by what it is, not by its row number, so decisions survive a re-scrape of the same register.
    ev["ek_legacy"] = ev["NACID_URL"].astype(str) + "#" + ev["Event_Order"].astype(str)
    base = [item_id(u, sct, rk, ins, dt)[:10] for u, sct, rk, ins, dt in
            zip(ev["NACID_URL"], ev["Section"], ev["Rank_or_Degree"], ev["Institution"], ev["Event_Date"])]
    dup = pd.Series(base, index=ev.index).groupby(base).cumcount()
    ev["ek"] = [b if n == 0 else f"{b}.{n}" for b, n in zip(base, dup)]
    ev["person"] = ev["Name"].map(lambda n: std_name(strip_titles(n)))
    ev["i"] = ev["person"].map(name_key)
    ev["date"] = ev["Event_Date"].map(to_date)
    miss = ev["date"].isna() & (ev["Section"] == "Degree")
    ev.loc[miss, "date"] = ev.loc[miss, "Defense_Date"].map(to_date)
    ev["date_from_defense"] = miss & ev["date"].notna()
    miss = ev["date"].isna() & (ev["Section"] == "Degree")
    ev.loc[miss, "date"] = ev.loc[miss, "All_Fields"].map(lambda t: to_date(field(t, "Дата на протокол")))
    ev["date_from_defense"] = ev["date_from_defense"] | (miss & ev["date"].notna())

    lg = lg.reset_index(drop=True)
    lg["ek"] = (lg["NACID_URL"].astype(str) + "#" + lg["Event_Order"].astype(str)).map(dict(zip(ev["ek_legacy"], ev["ek"])))
    info = ev.set_index("ek")
    rows, unparsed, seen = [], [], {}
    for r, row in lg.iterrows():
        if pd.isna(row["ek"]) or row["ek"] not in info.index:
            continue
        e = info.loc[row["ek"]]
        ppl = split_people(row["Person"])
        cell = (row["ek"], row["Role"], row["Person"])
        occ = seen[cell] = seen.get(cell, -1) + 1                 # the same cell twice in one event
        base = dict(row=r, cell=item_id(*cell, occ), ek=row["ek"], url=row["NACID_URL"], event=row["Event_Order"], i=e["i"],
                    focal=e["Name"], section=e["Section"], rank=e["Rank_or_Degree"], institution=e["Institution"], date=e["date"],
                    role=row["Role"], raw=row["Person"])
        if not ppl:
            unparsed.append(base)
        for k, p in enumerate(ppl):
            rows.append(dict(base, seat=f"{base['cell']}.{k}", seat_legacy=f"{r}:{k}", std=p, key=name_key(p), mid=middle(p), n_in_cell=len(ppl)))
    seats = pd.DataFrame(rows)
    seats = seats[seats["i"] != seats["key"]].reset_index(drop=True)
    return ev, ev_all, lg, seats, pd.DataFrame(unparsed)


def auto_disambiguate(seats, phd_date):
    """Automatic identity for every seat. Returns the seats with `identity` and a dict of ambiguous keys."""
    seats = seats.copy()
    seats["identity"] = seats["key"]
    ambiguous = {}
    for k, g in seats.groupby("key"):
        clusters = []
        for m in sorted(set(g["mid"]) - {""}):
            for c in clusters:
                if same_middle(m, c[0]):
                    c.append(m)
                    break
            else:
                clusters.append([m])
        phd = phd_date.get(k)
        fits = lambda d: phd is None or pd.isna(phd) or pd.isna(d) or d >= phd - pd.Timedelta(days=365)
        first, last = k.split()[0], k.split()[-1]
        label = lambda c: max(c, key=len)
        others, reasons = [], []
        if len(clusters) > 1:
            size = [int(g["mid"].isin(c).sum()) for c in clusters]
            ok = [all(fits(d) for d in g.loc[g["mid"].isin(c), "date"]) for c in clusters]
            home = [n for n in range(len(clusters)) if ok[n] and size[n] >= 3 and size[n] / sum(size) >= 0.6]
            home = max(home, key=lambda n: size[n]) if home else None
            for n, c in enumerate(clusters):
                if n != home:
                    seats.loc[g.index[g["mid"].isin(c)], "identity"] = f"{first} {label(c)} {last}"
                    others.append(c)
            reasons.append("different middle names: " + ", ".join(label(c) for c in clusters))
        early = g.index[[(seats.at[x, "identity"] == k) and not fits(seats.at[x, "date"]) for x in g.index]]
        if len(early):
            for x in early:
                m = seats.at[x, "mid"]
                seats.at[x, "identity"] = f"{first} {m} {last}" if m else (f"{first} {label(others[0])} {last}" if len(others) == 1 else f"{k} (2)")
            reasons.append("seated on a jury more than a year before their own PhD")
        if reasons:
            ambiguous[k] = "; ".join(reasons)
    return seats, ambiguous


def similarity_links(variants, threshold=0.90):
    """Links between name variants that may be one person. `variants` maps a standardised name to its
    automatic identity. Returns (a, b, reason, score, automatic) where automatic links share an identity already."""
    fem = lambda x: bool(re.search(r"(ва|ска|цка|шка|на)$", x))
    names = sorted(variants)
    links = []
    for n, a in enumerate(names):
        ta = a.split(); fa, la = ta[0], ta[-1]
        for b in names[n + 1:]:
            tb = b.split(); fb, lb = tb[0], tb[-1]
            ka, kb = f"{fa} {la}", f"{fb} {lb}"
            if variants[a] == variants[b] or ka == kb:
                links.append((a, b, "same first and last name", 1.0, True))
                continue
            why, score = None, 0.0
            if is_latin(a) != is_latin(b):
                score = sim(latin(ka), latin(kb))
                if score >= 0.85:
                    why = "same name in Latin and Cyrillic script"
            elif sorted(x.lower() for x in ta) == sorted(x.lower() for x in tb):
                why, score = "same words in a different order", 1.0
            elif (len(ta) == 2 and len(tb) >= 3 and tb[-2:] == ta) or (len(tb) == 2 and len(ta) >= 3 and ta[-2:] == tb):
                why, score = "one record has no first name, middle and last name agree", 0.95
            elif la == lb and fa != fb:
                ia, ib = fa.endswith("."), fb.endswith(".")
                if (ia and fb.startswith(fa[:-1])) or (ib and fa.startswith(fb[:-1])):
                    why, score = "initial matches the first name", 0.9
                elif not ia and not ib and sim(fa, fb) >= 0.8:
                    why, score = "first names differ by a letter or two", sim(fa, fb)
            elif fa == fb and la != lb:
                pa, pb = set(la.split("-")), set(lb.split("-"))
                if (pa < pb) or (pb < pa):
                    why, score = "one surname is part of the other, hyphenated, surname", 0.9
                elif fem(la) == fem(lb) and sim(la, lb) >= 0.85:
                    why, score = "surnames differ by a letter or two", sim(la, lb)
            if why is None and fem(la) == fem(lb) and is_latin(a) == is_latin(b) and (fa[0] == fb[0] or la[0] == lb[0]):
                score = sim(ka.lower(), kb.lower())
                if score >= threshold:
                    why = "names are almost identical"
            if why:
                links.append((a, b, why, round(score, 3), False))
    return links


def name_clusters(seats, ev, threshold=0.90):
    """Groups of name variants that are, or may be, one person."""
    variants = seats.groupby("std")["identity"].agg(lambda x: x.mode().iloc[0]).to_dict()
    for _, r in ev.drop_duplicates("i").iterrows():
        variants.setdefault(r["person"], r["i"])
    parent = {v: v for v in variants}
    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    links = similarity_links(variants, threshold)
    for a, b, *_ in links:
        parent[find(a)] = find(b)
    groups = {}
    for v in variants:
        groups.setdefault(find(v), []).append(v)
    out = []
    for g in groups.values():
        if len(g) < 2:
            continue
        gl = [l for l in links if l[0] in g and l[1] in g]
        open_links = [l for l in gl if not l[4]]
        out.append(dict(variants=sorted(g), identities={v: variants[v] for v in g},
                        reasons=sorted({f"{l[2]} ({l[3]:.2f})" for l in open_links}), needs_review=bool(open_links)))
    return out


def build_items(ev, lg, seats, unparsed, ambiguous, home_pattern, threshold=0.90):
    """Automatic checks. Every item gets auto = 'pass' or 'review' and a reason."""
    items = []
    add = lambda **kw: items.append(kw)
    listed = set(ev["i"])
    deg = ev[ev["Section"] == "Degree"].sort_values(["i", "date"])
    first_deg = deg.drop_duplicates("i")

    # --- cells with no readable person
    for _, u in unparsed.iterrows():
        junk = bool(NOT_A_PERSON.search(str(u["raw"]))) or not std_name(strip_titles(u["raw"]))
        add(id=item_id("unparsed", u["cell"]), legacy=item_id("unparsed", u["row"]), check="unparsed_cell", subject=u["i"],
            title=f'No person could be read from "{u["raw"]}"', auto="pass" if junk else "review",
            reason="title or placeholder only, dropped" if junk else "text present but not readable as a name",
            data=dict(row=int(u["row"]), ek=u["ek"], role=u["role"], raw=u["raw"], focal=u["focal"]))

    # --- names that parsed but look odd (one item per distinct name)
    for std, g in seats.groupby("std"):
        toks = std.split()
        flags = []
        if len(toks) >= 5:
            flags.append("five or more name parts, the cell may hold several people or a title that was not removed")
        if any(re.search("[A-Za-z]", t) and re.search("[А-Яа-я]", t) for t in toks):
            flags.append("Latin and Cyrillic letters mixed inside one word")
        if re.search(r"\d|[\[\]{}]", std):
            flags.append("digits or brackets in the name")
        if all(is_initial(t) for t in toks[:-1]):
            flags.append("initials only, cannot be matched to a full name")
        if flags:
            s0 = g.iloc[0]
            add(id=item_id("odd", std), check="suspicious_name", subject=std,
                title=f'Check the name "{std}" ({len(g)} seat{"s" if len(g) > 1 else ""})', auto="review", reason="; ".join(flags),
                data=dict(std=std, raw=s0["raw"], identity=s0["identity"], role=", ".join(sorted(set(g["role"]))),
                          focal=", ".join(sorted(set(g["focal"]))[:4])))

    # --- one name, possibly several people
    for k, why in ambiguous.items():
        add(id=item_id("split", k), check="same_name_split", subject=k, title=f'"{k}" may be more than one person',
            auto="review", reason=why, data=dict(key=k))

    # --- conflicting or near-identical names across the document
    for c in name_clusters(seats, ev, threshold):
        idents = sorted(set(c["identities"].values()))
        staff = [x for x in idents if x in listed]
        counts = seats[seats["std"].isin(c["variants"])].groupby("identity").size()
        suggest = staff[0] if staff else (counts.idxmax() if len(counts) else idents[0])
        add(id=item_id("names", *c["variants"]), check="name_harmonization", subject=suggest,
            title=(f'{len(c["variants"])} spellings that may be one person: ' if c["needs_review"] else f'{len(c["variants"])} spellings harmonised to ') + " / ".join(idents),
            auto="review" if c["needs_review"] else "pass",
            reason="; ".join(c["reasons"]) if c["needs_review"] else "same first and last name, written with and without middle name or with a spelling variant",
            data=dict(variants=c["variants"], identities=c["identities"], suggest=suggest))

    # --- advisor ties
    adv = seats[seats["role"] == "Advisor"]
    for _, s in adv.iterrows():
        flags = []
        if all(is_initial(t) for t in s["std"].split()[:-1]):
            flags.append("advisor given with initials only")
        if s["n_in_cell"] > 1:
            flags.append("several advisors in one cell")
        if s["identity"] != s["key"]:
            flags.append("identity was changed by the same-name rule")
        add(id=item_id("adv", s["seat"]), legacy=item_id("adv", s["seat_legacy"]), check="advisor_tie", subject=s["i"], title=f'{s["i"]} was supervised by {s["identity"]}',
            auto="review" if flags else "pass", reason="; ".join(flags) or "advisor name read cleanly from the register",
            data=dict(seat=s["seat"], raw=s["raw"], identity=s["identity"], ek=s["ek"], focal=s["focal"]))
    with_adv = set(adv["ek"])
    for _, d in first_deg.iterrows():
        if d["ek"] not in with_adv:
            add(id=item_id("noadv", d["ek"]), legacy=item_id("noadv", d["ek_legacy"]), check="advisor_missing", subject=d["i"], title=f'No advisor on record for {d["i"]}',
                auto="review", reason="the register shows no advisor for this degree, or the cell was not a name",
                data=dict(ek=d["ek"], focal=d["Name"], degree=d["Rank_or_Degree"], date=str(d["Event_Date"])))

    # --- awarding institution of the first degree
    for _, d in first_deg.iterrows():
        inst = d["Institution"]
        if pd.isna(inst) or norm(inst) in ("", "ВАК"):
            foreign = field(d["All_Fields"], "Чуждестранно учебно заведение") or (d.get("Abroad_Institution") if "Abroad_Institution" in d and not pd.isna(d.get("Abroad_Institution")) else None)
            add(id=item_id("inst", d["ek"]), legacy=item_id("inst", d["ek_legacy"]), check="phd_institution", subject=d["i"],
                title=f'Awarding institution unknown for {d["i"]}', auto="review",
                reason='the register gives "ВАК" or nothing as the awarding body' + (", but it names a foreign institution" if foreign else ""),
                data=dict(ek=d["ek"], focal=d["Name"], degree=d["Rank_or_Degree"], date=str(d["Event_Date"]),
                          current=None if pd.isna(inst) else inst, suggest=foreign or ""))

    # --- dates and career order
    pos = ev[(ev["Section"] != "Degree") & ev["date"].notna()].sort_values(["i", "date"])
    issues_by_person = {}
    for i, g in ev.groupby("i"):
        probs = []
        d0 = first_deg.loc[first_deg["i"] == i, "date"]
        phd = d0.iloc[0] if len(d0) else pd.NaT
        p = pos[pos["i"] == i]
        if g["ERROR"].notna().any() and g["ERROR"].astype(str).str.strip().ne("").any():
            probs.append("the scraper reported an error on this profile")
        if pd.isna(phd):
            probs.append("no dated degree on record")
        else:
            if first_deg.loc[first_deg["i"] == i, "date_from_defense"].iloc[0]:
                probs.append("degree date taken from the defence or protocol date, no diploma date")
            hab = p[p["Rank_or_Degree"].isin(HAB)]
            if len(hab) and hab["date"].min() < phd:
                probs.append("habilitated appointment dated before the PhD")
            if len(p) and (phd - p["date"].min()).days > 15 * 365:
                probs.append("first appointment more than 15 years before the PhD")
        if len(p) and p.iloc[0]["Rank_or_Degree"] in HAB:
            probs.append("first appointment on record is already docent or professor, the real entry is missing")
        if not len(p):
            probs.append("no dated appointment on record")
        issues_by_person[i] = probs
        for n, pr in enumerate(probs):
            add(id=item_id("date", i, pr), check="date_check", subject=i, title=f"{i}: {pr}", auto="review", reason=pr, data=dict(person=i))

    # --- one sign-off per listed person
    for i in sorted(listed):
        probs = issues_by_person.get(i, [])
        add(id=item_id("profile", i), check="person_profile", subject=i, title=f"Profile of {i}",
            auto="review" if probs else "pass", reason="; ".join(probs) or "degree, appointments and dates are present and in order",
            data=dict(person=i))
    return items


def advisor_on_jury_items(seats_a):
    """Built from the audited identities, so it follows your merge and split decisions."""
    items = []
    live = seats_a[~seats_a["dropped"]]
    adv = live[live["role"] == "Advisor"]
    app = live[live["section"] != "Degree"]
    for _, a in adv.iterrows():
        hit = app[(app["i"] == a["i"]) & (app["identity"] == a["identity"])]
        for _, h in hit.iterrows():
            ma, mh = middle(a["std"]), middle(h["std"])
            sure = bool(ma and mh and same_middle(ma, mh))
            items.append(dict(
                id=item_id("advjury", a["i"], h["seat"]), legacy=item_id("advjury", a["i"], h.get("seat_legacy", "")),
                check="advisor_on_jury", subject=a["i"],
                title=f'{a["identity"]}, advisor of {a["i"]}, sits on the {h["rank"]} jury of {str(h["date"])[:10]}',
                auto="pass" if sure else "review",
                reason="middle names agree in both records" if sure else "one of the two records has no middle name, so the match rests on first and last name",
                data=dict(seat=h["seat"], advisor_raw=a["raw"], juror_raw=h["raw"], role=h["role"], rank=h["rank"],
                          date=str(h["date"])[:10], identity=a["identity"], focal=a["focal"])))
    return items


# ============================================================================
# 3. DECISION LOG (append only) AND ITS EFFECT ON THE DATA
# ============================================================================
LOG_COLS = ["ts_utc", "reviewer", "input_file", "item_id", "check", "subject", "title", "decision", "payload", "note", "auto_verdict", "auto_reason", "app_version"]


def store_dir(file_name, sha):
    d = STORE / f"{Path(file_name).stem}_{sha[:8]}"
    d.mkdir(parents=True, exist_ok=True)
    return d


def read_log(d):
    f = d / "decisions.csv"
    if not f.exists():
        return pd.DataFrame(columns=LOG_COLS)
    return pd.read_csv(f, dtype=str, keep_default_na=False)


def append_log(d, **rec):
    f = d / "decisions.csv"
    rec = {c: rec.get(c, "") for c in LOG_COLS}
    rec["ts_utc"] = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    rec["app_version"] = APP_VERSION
    rec["payload"] = json.dumps(rec["payload"], ensure_ascii=False) if not isinstance(rec["payload"], str) else rec["payload"]
    pd.DataFrame([rec]).to_csv(f, mode="a", header=not f.exists(), index=False, encoding="utf-8-sig")
    return rec


def translate_legacy(log, ev, seats, items):
    """Decisions saved by version 1.0 pointed at row numbers. Rewrite them to the stable keys."""
    if not len(log):
        return log, 0
    item_map = {it["legacy"]: it["id"] for it in items if it.get("legacy")}
    for _, r in seats.iterrows():                                   # every possible advisor-on-jury item
        item_map[item_id("advjury", r["i"], r["seat_legacy"])] = item_id("advjury", r["i"], r["seat"])
    seat_map = dict(zip(seats["seat_legacy"], seats["seat"]))
    ek_map = dict(zip(ev["ek_legacy"], ev["ek"]))
    log = log.copy()
    changed = 0
    for k, r in log.iterrows():
        p = json.loads(r["payload"] or "{}") if isinstance(r["payload"], str) else dict(r["payload"])
        old = (r["item_id"], json.dumps(p, sort_keys=True, ensure_ascii=False))
        if p.get("seat") in seat_map:
            p["seat"] = seat_map[p["seat"]]
        if isinstance(p.get("rows"), dict):
            p["rows"] = {seat_map.get(a, a): b for a, b in p["rows"].items()}
        if p.get("ek") in ek_map:
            p["ek"] = ek_map[p["ek"]]
        for e in p.get("edits", []) if isinstance(p.get("edits"), list) else []:
            if e.get("ek") in ek_map:
                e["ek"] = ek_map[e["ek"]]
        new_id = item_map.get(r["item_id"], r["item_id"])
        if (new_id, json.dumps(p, sort_keys=True, ensure_ascii=False)) != old:
            changed += 1
        log.at[k, "item_id"] = new_id
        log.at[k, "payload"] = json.dumps(p, ensure_ascii=False)
    return log, changed


class Session:
    """The progress file. One JSON document next to the workbook, rewritten after every decision.

    It holds the reviewer, where you were (check, view, current case), a summary of progress and the full,
    append-only list of decisions. Opening the workbook again, or opening this file, restores all of it."""

    def __init__(self, path):
        self.path = Path(path)
        now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        self.data = dict(format="nacid-audit-session", version=1, app_version=APP_VERSION, created_utc=now, saved_utc=now,
                         source={}, settings={}, reviewer="", view={}, progress={}, decisions=[])

    @classmethod
    def path_for(cls, workbook):
        return Path(workbook).with_suffix(SESSION_EXT)

    @classmethod
    def load(cls, path):
        s = cls(path)
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        if data.get("format") != "nacid-audit-session":
            raise ValueError(f"{Path(path).name} is not an audit progress file.")
        s.data.update(data)
        return s

    def save(self):
        self.data["saved_utc"] = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        self.data["app_version"] = APP_VERSION
        tmp = self.path.with_name(self.path.name + ".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.data, f, ensure_ascii=False, indent=1)
        tmp.replace(self.path)                                  # the old file stays intact until the new one is complete

    @property
    def log(self):
        rows = [dict(d, payload=json.dumps(d.get("payload", {}), ensure_ascii=False)) for d in self.data["decisions"]]
        return pd.DataFrame(rows, columns=LOG_COLS).fillna("") if rows else pd.DataFrame(columns=LOG_COLS)

    def set_log(self, log):
        log = log.reindex(columns=LOG_COLS).fillna("")
        self.data["decisions"] = [dict(r, payload=json.loads(r["payload"] or "{}")) for r in log.to_dict("records")]

    def append(self, **rec):
        rec = {c: rec.get(c, "") for c in LOG_COLS}
        rec["ts_utc"] = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        rec["app_version"] = APP_VERSION
        if isinstance(rec["payload"], str):
            rec["payload"] = json.loads(rec["payload"] or "{}")
        self.data["decisions"].append(rec)
        self.save()
        return rec


def latest(log):
    """Last decision per item."""
    if not len(log):
        return {}
    return {r["item_id"]: r for _, r in log.iterrows()}


def apply_decisions(ev, seats, lg, log):
    """Returns audited events and seats. Only the last decision on an item counts, and 'unsure' changes nothing.
    Harmonisation of name variants is applied first, decisions on single seats after it, so the specific one wins."""
    ev_a = ev.copy()
    s = seats.copy()
    s["dropped"] = False
    s["source"] = "automatic"
    added, edits, row_level = [], [], []
    for iid, r in latest(log).items():
        dec = r["decision"]
        p = json.loads(r["payload"] or "{}")
        if dec == "unsure":
            continue
        if dec == "harmonize":
            name = norm(p["identity"])
            m = s["std"].isin(p.get("variants", []))
            s.loc[m, ["identity", "source"]] = [name, "reviewer"]
            ev_a.loc[ev_a["person"].isin(p.get("variants", [])), "i"] = name
        elif dec == "drop_name":
            s.loc[s["std"] == p.get("std"), ["dropped", "source"]] = [True, "reviewer"]
        elif dec in ("set_identity", "drop", "assign_rows"):
            row_level.append((dec, p))
        elif dec == "add_people":
            for n in p.get("names", []):
                added.append(dict(ek=p["ek"], role=p.get("role", "Advisor"), raw=p.get("raw", n), std=norm(n), identity=name_key(norm(n)), row=p.get("row", -1)))
        elif dec == "set_institution":
            edits.append((p["ek"], "Institution", norm(p["institution"])))
        elif dec == "edit_events":
            for e in p.get("edits", []):
                edits.append((e["ek"], e["field"], e["new"]))
    s["i"] = s["ek"].map(ev_a.set_index("ek")["i"])
    for dec, p in row_level:
        if dec == "set_identity":
            s.loc[s["seat"] == p.get("seat"), ["identity", "source"]] = [norm(p["identity"]), "reviewer"]
        elif dec == "drop":
            s.loc[s["seat"] == p.get("seat"), ["dropped", "source"]] = [True, "reviewer"]
        else:
            for seat, ident in p.get("rows", {}).items():
                s.loc[s["seat"] == seat, ["identity", "source"]] = [norm(ident), "reviewer"]
    info = ev_a.set_index("ek")
    for n, a in enumerate(added):
        if a["ek"] not in info.index:
            continue
        e = info.loc[a["ek"]]
        s.loc[len(s)] = dict(row=a["row"], ek=a["ek"], url=e["NACID_URL"], event=e["Event_Order"], i=e["i"], focal=e["Name"],
                             section=e["Section"], rank=e["Rank_or_Degree"], institution=e["Institution"], date=e["date"],
                             role=a["role"], raw=a["raw"], seat=f"added:{n}", std=a["std"], key=a["identity"],
                             mid=middle(a["std"]), n_in_cell=1, identity=a["identity"], dropped=False, source="reviewer")
    ev_a["Audit_Edited"] = ""
    for ek, field, new in edits:
        m = ev_a["ek"] == ek
        if m.any() and field in ev_a.columns:
            ev_a.loc[m, field] = new
            ev_a.loc[m, "Audit_Edited"] = (ev_a.loc[m, "Audit_Edited"] + " " + field).str.strip()
            if field in ("Event_Date", "Defense_Date"):
                ev_a.loc[m, "date"] = ev_a.loc[m, "Event_Date"].map(to_date)
    s = s[s["i"] != s["identity"]].reset_index(drop=True)
    return ev_a, s


def status_table(items, log):
    last = latest(log)
    rows = []
    for it in items:
        r = last.get(it["id"])
        if r is None:
            status = "auto-passed" if it["auto"] == "pass" else "needs review"
        else:
            status = "unsure" if r["decision"] == "unsure" else "decided"
        rows.append(dict(item_id=it["id"], check=it["check"], subject=it["subject"], title=it["title"], auto_verdict=it["auto"],
                         auto_reason=it["reason"], status=status, decision=r["decision"] if r is not None else "",
                         reviewer=r["reviewer"] if r is not None else "", decided_utc=r["ts_utc"] if r is not None else "",
                         note=r["note"] if r is not None else ""))
    return pd.DataFrame(rows)


def export_workbook(ev_a, ev_all, seats_a, table, log):
    out_ev = ev_a.drop(columns=[c for c in ("ek", "ek_legacy", "person", "date", "date_from_defense") if c in ev_a]).rename(columns={"i": "Person_Key_Audited"})
    live = seats_a[~seats_a["dropped"]].copy()
    live["Person_No"] = live.groupby("ek").cumcount() + 1
    out_lg = pd.DataFrame({
        "Name": live["focal"], "NACID_URL": live["url"], "Event_Order": live["event"], "Section": live["section"],
        "Rank_or_Degree": live["ek"].map(ev_a.set_index("ek")["Rank_or_Degree"]), "Institution": live["ek"].map(ev_a.set_index("ek")["Institution"]),
        "Event_Date": live["date"].map(lambda d: "" if pd.isna(d) else d.strftime("%d.%m.%Y")),
        "Role": live["role"], "Person": live["identity"], "Person_Original": live["raw"], "Person_Std": live["std"],
        "Person_Key_Audited": live["identity"], "Focal_Key_Audited": live["i"], "Person_No": live["Person_No"],
        "Is_Listed_Staff": live["identity"].isin(set(ev_a["i"])), "Identity_Source": live["source"]})
    removed = seats_a[seats_a["dropped"]][["focal", "section", "role", "raw", "std"]]
    name_map = (live.groupby(["std", "identity", "source"]).size().reset_index(name="seats")
                .rename(columns={"std": "name_as_written", "identity": "harmonized_name", "source": "decided_by"})
                .sort_values(["harmonized_name", "name_as_written"]))
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as xw:
        out_ev.to_excel(xw, sheet_name="events", index=False)
        out_lg.to_excel(xw, sheet_name="jury_long", index=False)
        table.to_excel(xw, sheet_name="audit_items", index=False)
        log.to_excel(xw, sheet_name="audit_log", index=False)
        name_map.to_excel(xw, sheet_name="name_map", index=False)
        removed.to_excel(xw, sheet_name="removed_rows", index=False)
    return buf.getvalue()


def audit_file(path, home_pattern="Софийски университет", threshold=0.90):
    """Run every automatic check without the interface, for use in a notebook.
    Returns the item table, the audited events and seats (with any saved decisions applied) and the log."""
    data = Path(path).read_bytes()
    ev, ev_all, lg, seats, unparsed = load_workbook(data)
    phd = ev[ev["Section"] == "Degree"].groupby("i")["date"].min().to_dict()
    seats, ambiguous = auto_disambiguate(seats, phd)
    items = build_items(ev, lg, seats, unparsed, ambiguous, home_pattern, threshold)
    sfile = Session.path_for(path)
    log = Session.load(sfile).log if sfile.exists() else pd.DataFrame(columns=LOG_COLS)
    log, _ = translate_legacy(log, ev, seats, items)
    ev_a, seats_a = apply_decisions(ev, seats, lg, log)
    items = items + advisor_on_jury_items(seats_a)
    table = status_table(items, log)
    return dict(items=table, events=ev_a, seats=seats_a, log=log, store=sfile,
                workbook=lambda: export_workbook(ev_a, ev_all, seats_a, table, log))


# ============================================================================
# 4. USER INTERFACE
# ============================================================================
CHECK_LABEL = {
    "advisor_on_jury": "Advisor on the student's jury", "same_name_split": "One name, several people?",
    "name_harmonization": "Name harmonisation", "advisor_tie": "Advisor ties", "advisor_missing": "Advisor missing",
    "phd_institution": "Awarding institution (ВАК)", "date_check": "Dates and career order",
    "suspicious_name": "Odd names", "unparsed_cell": "Unreadable cells", "person_profile": "Person sign-off"}


def main():
    import streamlit as st
    st.set_page_config(page_title="NACID audit desk", layout="wide")
    st.title("NACID audit desk")

    with st.sidebar:
        reviewer = st.text_input("Reviewer", key="reviewer", placeholder="your name or initials")
        up = st.file_uploader("Scraper output (.xlsx)", type=["xlsx"])
        home = st.text_input("Home institution", "Софийски университет")
        thr = st.slider("Name similarity that triggers a review", 0.80, 0.98, 0.90, 0.01,
                        help="Two different names whose similarity is at or above this value are put in front of you as a possible single person. Lower it to see more candidates.")
    if up is None:
        st.info("Upload the Excel file the scraper wrote (sheets `events` and `jury_long`). Every entry is checked on upload, "
                "and each decision you make is saved to disk straight away.")
        st.stop()

    data = up.getvalue()
    sha = hashlib.sha1(data).hexdigest()
    sdir = store_dir(up.name, sha)

    @st.cache_data(show_spinner="Reading the workbook and running the checks…")
    def prepare(data, home, thr):
        ev, ev_all, lg, seats, unparsed = load_workbook(data)
        phd = ev[ev["Section"] == "Degree"].groupby("i")["date"].min().to_dict()
        seats, ambiguous = auto_disambiguate(seats, phd)
        return ev, ev_all, lg, seats, unparsed, build_items(ev, lg, seats, unparsed, ambiguous, home, thr)
    ev, ev_all, lg, seats, unparsed, static_items = prepare(data, home, thr)

    log, _ = translate_legacy(read_log(sdir), ev, seats, static_items)
    ev_a, seats_a = apply_decisions(ev, seats, lg, log)
    items = static_items + advisor_on_jury_items(seats_a)
    known = {it["id"] for it in items}
    for iid, r in latest(log).items():                       # items decided earlier whose trigger no longer exists
        if iid not in known:
            items.append(dict(id=iid, check=r["check"], subject=r["subject"], title=r.get("title") or "(no longer applies)",
                              auto=r.get("auto_verdict") or "review", reason=r.get("auto_reason", ""), data={}, stale=True))
    table = status_table(items, log)
    by_id = {it["id"]: it for it in items}

    def save(it, decision, payload, note):
        if not reviewer.strip():
            st.error("Enter a reviewer name in the sidebar first, the log needs to know who decided.")
            st.stop()
        append_log(sdir, reviewer=reviewer.strip(), input_file=up.name, item_id=it["id"], check=it["check"], subject=it["subject"],
                   title=it["title"], decision=decision, payload=payload, note=note, auto_verdict=it["auto"], auto_reason=it["reason"])
        st.session_state["flash"] = f'Saved "{decision}" for {it["subject"]} at {datetime.now().strftime("%H:%M:%S")}'
        st.rerun()

    # ---------------- sidebar: progress and filters
    with st.sidebar:
        st.divider()
        n = len(table)
        done = int((table["status"] == "decided").sum())
        todo = int((table["status"] == "needs review").sum())
        unsure = int((table["status"] == "unsure").sum())
        st.metric("Entries checked", n)
        c1, c2 = st.columns(2)
        c1.metric("Auto-passed", int((table["status"] == "auto-passed").sum()))
        c2.metric("Need review", todo)
        c1.metric("Decided", done)
        c2.metric("Unsure", unsure)
        need = todo + done + unsure
        st.progress(done / need if need else 1.0, text=f"{done} of {need} review items decided")
        st.caption(f"Log file: `{sdir / 'decisions.csv'}`")

    if "flash" in st.session_state:
        st.success(st.session_state.pop("flash"))

    tab_q, tab_all, tab_log, tab_exp = st.tabs(["Review queue", "All entries", "Decision log", "Export"])

    # ---------------- review queue
    with tab_q:
        f1, f2, f3 = st.columns([2, 2, 2])
        order = [c for c in CHECK_LABEL if c in set(table["check"])]
        checks = f1.multiselect("Checks", order, default=order, format_func=lambda c: f"{CHECK_LABEL[c]} ({int(((table['check'] == c) & table['status'].isin(['needs review', 'unsure'])).sum())} open)")
        show = f2.selectbox("Show", ["needs review", "unsure", "auto-passed", "decided", "everything"])
        q = f3.text_input("Find a person")
        view = table[table["check"].isin(checks)]
        if show != "everything":
            view = view[view["status"] == show]
        if q.strip():
            view = view[view["subject"].str.contains(q.strip(), case=False, regex=False) | view["title"].str.contains(q.strip(), case=False, regex=False)]
        view = view.sort_values("check", key=lambda s: s.map({c: n for n, c in enumerate(CHECK_LABEL)})).reset_index(drop=True)
        if not len(view):
            st.success("Nothing in this view.")
        else:
            pos = min(st.session_state.get("pos", 0), len(view) - 1)
            n1, n2, n3 = st.columns([1, 1, 6])
            if n1.button("← Previous", disabled=pos == 0):
                st.session_state["pos"] = pos - 1
                st.rerun()
            if n2.button("Next →", disabled=pos >= len(view) - 1):
                st.session_state["pos"] = pos + 1
                st.rerun()
            n3.caption(f"Item {pos + 1} of {len(view)} in this view")
            row = view.iloc[pos]
            it = by_id[row["item_id"]]
            render_item(st, it, row, ev_a, seats_a, save, home)

    with tab_all:
        st.caption("Every entry with its automatic verdict and, where there is one, your decision.")
        st.dataframe(table, use_container_width=True, hide_index=True, height=600)
    with tab_log:
        st.caption("Append-only. Each click is one line, the last line on an item is the one that counts.")
        st.dataframe(log.iloc[::-1], use_container_width=True, hide_index=True, height=600)
    with tab_exp:
        st.write("The audited workbook keeps the two sheets the analysis reads and adds `Person_Key_Audited`, your item list, "
                 "the decision log and the rows you removed.")
        xlsx = export_workbook(ev_a, ev_all, seats_a, table, log)
        stem = Path(up.name).stem
        (sdir / f"{stem}_audited.xlsx").write_bytes(xlsx)
        st.download_button("Download audited workbook", xlsx, file_name=f"{stem}_audited.xlsx",
                           mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        st.download_button("Download decision log (CSV)", log.to_csv(index=False).encode("utf-8-sig"), file_name=f"{stem}_decisions.csv", mime="text/csv")
        st.caption(f"A copy is also written to `{sdir}` every time this tab is opened.")


def events_of(ev_a, person):
    g = ev_a[ev_a["i"] == person].sort_values("date")
    return g[["ek", "Section", "Rank_or_Degree", "Institution", "Event_Date"]].reset_index(drop=True)


def render_item(st, it, row, ev_a, seats_a, save, home):
    d, chk, iid = it["data"], it["check"], it["id"]
    st.subheader(it["title"])
    badge = {"needs review": "🟠 needs review", "auto-passed": "🟢 auto-passed", "decided": "🔵 decided", "unsure": "🟡 unsure"}[row["status"]]
    st.caption(f'{CHECK_LABEL.get(chk, chk)} · {badge} · automatic check: {it["reason"]}')
    if row["decision"]:
        st.info(f'Last decision: **{row["decision"]}** by {row["reviewer"]} on {row["decided_utc"]} UTC' + (f' — {row["note"]}' if row["note"] else ""))
    if it.get("stale"):
        st.write("After your decision the two records are no longer treated as the same person, so there is nothing left to check here. "
                 "The decision stays in the log, and you can reverse it from the decision's own item or by harmonising the names again.")
        return
    live = seats_a[~seats_a["dropped"]]
    note = st.text_input("Note (optional, saved with the decision)", key=f"note_{iid}")
    seat_cols = ["focal", "section", "rank", "date", "role", "raw", "identity"]

    if chk == "advisor_on_jury":
        c1, c2 = st.columns(2)
        c1.markdown(f'**Advisor, as written on the dissertation**\n\n{d["advisor_raw"]}')
        c2.markdown(f'**Juror, as written on the {d["rank"]} jury of {d["date"]} ({d["role"]})**\n\n{d["juror_raw"]}')
        other = st.text_input("If they are different people, who is the juror?", f'{d["identity"]} (2)', key=f"t_{iid}")
        b1, b2, b3 = st.columns(3)
        if b1.button("Same person", type="primary", key=f"a_{iid}"):
            save(it, "confirm_same_person", dict(seat=d["seat"]), note)
        if b2.button("Different people", key=f"b_{iid}"):
            save(it, "set_identity", dict(seat=d["seat"], identity=other), note)
        if b3.button("Unsure", key=f"u_{iid}"):
            save(it, "unsure", {}, note)

    elif chk == "same_name_split":
        g = seats_a[seats_a["key"] == d["key"]][["seat"] + seat_cols].copy()
        g["date"] = g["date"].astype(str).str[:10]
        st.write("Each row is one seat. Edit the last column so that rows of the same person carry the same identity.")
        ed = st.data_editor(g, key=f"ed_{iid}", hide_index=True, use_container_width=True, disabled=[c for c in g.columns if c != "identity"])
        b1, b2 = st.columns(2)
        if b1.button("Save this assignment", type="primary", key=f"a_{iid}"):
            save(it, "assign_rows", dict(rows=dict(zip(ed["seat"], ed["identity"]))), note)
        if b2.button("Unsure", key=f"u_{iid}"):
            save(it, "unsure", {}, note)

    elif chk == "name_harmonization":
        rows = []
        for v in d["variants"]:
            g = seats_a[seats_a["std"] == v]
            staff = ev_a[ev_a["person"] == v]
            rows.append(dict(name_as_written=v, seats=len(g),
                             years=(f'{g["date"].min().year}–{g["date"].max().year}' if g["date"].notna().any() else ""),
                             roles=", ".join(sorted(set(g["role"]))) + (" · on your staff list" if len(staff) else ""),
                             seen_with=", ".join(sorted(set(g["i"]))[:4]), example_in_register=(g["raw"].iloc[0] if len(g) else staff["Name"].iloc[0]),
                             current_name=(g["identity"].mode().iloc[0] if len(g) else staff["i"].iloc[0])))
        st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True)
        cur = sorted({r["current_name"] for r in rows})
        name = st.text_input("Harmonised name", cur[0] if len(cur) == 1 else d["suggest"], key=f"t_{iid}",
                             help="The single name these spellings will carry in the network and in the export.")
        which = st.multiselect("Spellings that are this person", d["variants"], default=d["variants"], key=f"m_{iid}")
        b1, b2, b3 = st.columns(3)
        if b1.button("Harmonise the selected spellings to this name", type="primary", key=f"a_{iid}"):
            if not norm(name) or not which:
                st.warning("Give a name and select at least one spelling.")
            else:
                save(it, "harmonize", dict(variants=which, identity=name), note)
        if b2.button("Keep them as they are now", key=f"b_{iid}"):
            save(it, "keep_as_is", {}, note)
        if b3.button("Unsure", key=f"u_{iid}"):
            save(it, "unsure", {}, note)

    elif chk in ("advisor_tie", "suspicious_name"):
        st.markdown(f'**As written in the register**\n\n{d["raw"]}')
        st.markdown(f'**Recorded for** {d["focal"]}' + (f' · role {d["role"]}' if "role" in d else ""))
        ident = st.text_input("Harmonised name used in the network", d["identity"], key=f"t_{iid}")
        b1, b2, b3, b4 = st.columns(4)
        by_name = chk == "suspicious_name"
        if b1.button("Correct as read", type="primary", key=f"a_{iid}"):
            save(it, "confirm", {}, note)
        if b2.button("Use the name I typed", key=f"b_{iid}"):
            if by_name:
                save(it, "harmonize", dict(variants=[d["std"]], identity=ident), note)
            else:
                save(it, "set_identity", dict(seat=d["seat"], identity=ident), note)
        if b3.button("Not a person, drop" if by_name else "Not the advisor, drop", key=f"c_{iid}"):
            save(it, "drop_name", dict(std=d["std"]), note) if by_name else save(it, "drop", dict(seat=d["seat"]), note)
        if b4.button("Unsure", key=f"u_{iid}"):
            save(it, "unsure", {}, note)

    elif chk in ("advisor_missing", "unparsed_cell"):
        role = d.get("role", "Advisor")
        if chk == "unparsed_cell":
            st.markdown(f'**Cell content** ({role}, recorded for {d["focal"]})\n\n{d["raw"]}')
        else:
            st.markdown(f'**{d["focal"]}**, {d["degree"]}, {d["date"]}')
            st.dataframe(live[live["ek"] == d["ek"]][["role", "raw", "identity"]], hide_index=True, use_container_width=True)
        names = st.text_input("Name(s) to add, separated by semicolons", key=f"t_{iid}", placeholder="Иван Петров Иванов")
        b1, b2, b3 = st.columns(3)
        if b1.button("Nothing to add", type="primary", key=f"a_{iid}"):
            save(it, "confirm_none", {}, note)
        if b2.button("Add the name(s) I typed", key=f"b_{iid}"):
            got = [std_name(strip_titles(x)) for x in names.split(";") if norm(x)]
            if not got:
                st.warning("Type at least one name first.")
            else:
                save(it, "add_people", dict(ek=d["ek"], role=role, names=got, raw=d.get("raw", names), row=d.get("row", -1)), note)
        if b3.button("Unsure", key=f"u_{iid}"):
            save(it, "unsure", {}, note)

    elif chk == "phd_institution":
        st.markdown(f'**{d["focal"]}**, {d["degree"]}, {d["date"]} · register says: {d["current"] or "nothing"}')
        st.dataframe(events_of(ev_a, it["subject"]).drop(columns="ek"), hide_index=True, use_container_width=True)
        known = sorted(set(ev_a["Institution"].dropna()) - {"ВАК"})
        pick = st.selectbox("Awarding institution", ["(type below)"] + known, key=f"s_{iid}")
        typed = st.text_input("or type it", key=f"t_{iid}")
        b1, b2, b3 = st.columns(3)
        if b1.button("Set institution", type="primary", key=f"a_{iid}"):
            val = norm(typed) or (pick if pick != "(type below)" else "")
            if not val:
                st.warning("Choose or type an institution first.")
            else:
                save(it, "set_institution", dict(ek=d["ek"], institution=val), note)
        if b2.button("Could not establish, leave as is", key=f"b_{iid}"):
            save(it, "confirm_unknown", {}, note)
        if b3.button("Unsure", key=f"u_{iid}"):
            save(it, "unsure", {}, note)

    elif chk in ("date_check", "person_profile"):
        g = events_of(ev_a, d["person"])
        st.write("Events on record. Edit a rank, institution or date here if the register is wrong, then save.")
        ed = st.data_editor(g, key=f"ed_{iid}", hide_index=True, use_container_width=True, disabled=["ek", "Section"],
                            column_config={"ek": None})
        ties = live[live["i"] == d["person"]][["section", "rank", "date", "role", "raw", "identity"]].copy()
        ties["date"] = ties["date"].astype(str).str[:10]
        with st.expander(f"Advisor and jury seats recorded for this person ({len(ties)})"):
            st.dataframe(ties, hide_index=True, use_container_width=True)
        edits = [dict(ek=g.at[r, "ek"], field=c, old=g.at[r, c], new=ed.at[r, c])
                 for r in range(len(g)) for c in ("Rank_or_Degree", "Institution", "Event_Date") if str(g.at[r, c]) != str(ed.at[r, c])]
        b1, b2, b3 = st.columns(3)
        if b1.button("Verified as recorded", type="primary", key=f"a_{iid}", disabled=bool(edits)):
            save(it, "verified", {}, note)
        if b2.button(f"Save {len(edits)} correction(s)", key=f"b_{iid}", disabled=not edits):
            save(it, "edit_events", dict(edits=edits), note)
        if b3.button("Unsure", key=f"u_{iid}"):
            save(it, "unsure", {}, note)


if __name__ == "__main__":
    main()
