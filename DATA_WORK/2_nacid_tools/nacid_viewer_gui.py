"""
NACID Record Viewer
===================
Open the scraper's Excel file, click a person, and read everything the file holds about them:
degrees, appointments, the juries that judged them, the juries they sat on and the students they supervised.
Names inside a record are links. Back and Forward retrace your steps, as in a browser.

Start it in any of these ways
    double-click this file, or run        python nacid_viewer_gui.py
    as a program of its own               nacid_viewer.exe, made by build_viewer_exe.bat
    from a notebook cell                  import nacid_viewer_gui as viewer; viewer.open_window()
    with a file                           python nacid_viewer_gui.py FEBA_careers_juries.xlsx

Needs `nacid_audit_app.py` in the same folder (it reads the names), plus pandas and openpyxl.
The viewer never writes to the workbook. If an audit progress file (.nacidaudit) sits next to the
workbook, the harmonised names from your audit are used.

A workbook with corrected persons (Person_ID in `jury_long`, Staff_Person_ID in `events`) is read by those
IDs. Nothing is parsed again, namesakes stay apart, and everyone on your list is recognised on every jury.

Keys: Alt+Left / Alt+Right back and forward, Alt+Up / Alt+Down previous and next person in the list,
Ctrl+F jumps to the search box, Ctrl+O opens a file.
"""
import os
import subprocess
import sys
import traceback
import webbrowser
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, font as tkfont, messagebox, ttk

FROZEN = getattr(sys, "frozen", False)                    # True inside nacid_viewer.exe
HERE = Path(sys.executable if FROZEN else __file__).resolve().parent
ASSETS = Path(getattr(sys, "_MEIPASS", HERE))             # where the exe unpacks the icon
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
IMPORT_ERROR = None
try:
    import pandas as pd
    import nacid_audit_app as core
except Exception as exc:
    IMPORT_ERROR = exc

GRAY, NAVY, TEAL, WHITE, LINK = "#c0c0c0", "#000080", "#008080", "#ffffff", "#008000"
ERROR_LOG = HERE / "viewer_error.log"            # next to this file, wherever the program was started from
REQUIRED = {"events": ["Name", "NACID_URL", "Event_Order", "Section", "Rank_or_Degree", "Institution", "Event_Date"],
            "jury_long": ["NACID_URL", "Event_Order", "Role", "Person"]}
RANK_ORDER = {"Професор": 4, "Доцент": 3, "Главен асистент": 2, "Асистент": 1}
ROLE_TEXT = {"Advisor": "advisor", "Consultant": "scientific consultant", "Jury chair": "jury chair", "Jury member": "jury member",
             "Reviewer": "reviewer", "Opinion": "opinion"}
ADVISING = ("Advisor", "Consultant")             # every other role is a seat on a jury
ID_COLUMNS = {"events": "Staff_Person_ID", "jury_long": "Person_ID"}      # a workbook with corrected persons has both


class WorkbookError(Exception):
    pass


def log_error(exc):
    try:
        with open(ERROR_LOG, "a", encoding="utf-8") as f:
            f.write(f"\n--- {datetime.now():%Y-%m-%d %H:%M:%S} ---\n")
            f.write("".join(traceback.format_exception(type(exc), exc, exc.__traceback__)))
    except OSError:
        pass


def explain(exc, path=None):
    if isinstance(exc, FileNotFoundError):
        return f"The file was not found.\n\n{path}\n\nUse Open... and pick it."
    if isinstance(exc, PermissionError):
        return "The file could not be read. It is probably open in Excel. Close it there and try again."
    if isinstance(exc, ImportError):
        return f"A Python package is missing ({exc}).\n\nInstall it with\n    pip install pandas openpyxl"
    if isinstance(exc, WorkbookError):
        return str(exc)
    return f"{type(exc).__name__}: {exc}"


def check_workbook(path):
    try:
        sheets = pd.read_excel(path, sheet_name=None, nrows=1, dtype=str)
    except (FileNotFoundError, PermissionError, ImportError):
        raise
    except Exception as exc:
        raise WorkbookError(f"This file could not be read as an Excel workbook.\n\n{exc}")
    problems = []
    for sheet, cols in REQUIRED.items():
        if sheet not in sheets:
            problems.append(f'sheet "{sheet}" is missing')
        else:
            gone = [c for c in cols if c not in sheets[sheet].columns]
            if gone:
                problems.append(f'sheet "{sheet}" has no column {", ".join(gone)}')
    if problems:
        hint = ""
        if set(sheets) == {"Sheet1"} or any("NACID" in list(v.columns) for v in sheets.values()):
            hint = "\n\nThis looks like the list of names you feed to the scraper. Pick the file the scraper produced instead."
        raise WorkbookError("This is not the scraper's output workbook.\n\n• " + "\n• ".join(problems)
                            + f"\n\nSheets found: {', '.join(sheets)}" + hint)
    return sheets


def blank(v):
    return v is None or (isinstance(v, float) and pd.isna(v)) or str(v).strip() in ("", "nan", "NaT")


def day(d):
    return "" if blank(d) else pd.Timestamp(d).strftime("%d.%m.%Y")


def years_between(a, b):
    return None if blank(a) or blank(b) else (pd.Timestamp(b) - pd.Timestamp(a)).days / 365.25


def flag(col):
    """A True/False column that Excel handed back as text."""
    return col.astype(str).str.strip().str.lower().isin(["true", "1", "yes"])


# ============================================================================
# DATA
# ============================================================================
class Book:
    """Everything the workbook says, indexed by person.

    A person has a key. In a workbook with corrected persons the key is the Person_ID, in the plain scraper
    output it is the harmonised name. `label(key)` gives the name to show."""

    def __init__(self, path):
        sheets = check_workbook(path)
        self.note, self.names, self.variants, self.hint = "", {}, {}, {}
        if all(col in sheets[sheet].columns for sheet, col in ID_COLUMNS.items()):
            ev, seats = self._load_with_ids(path, sheets)
        else:
            ev, seats = self._load_parsed(path)
        self.ev = ev.sort_values(["i", "date"], na_position="last").reset_index(drop=True)
        self.seats = seats.reset_index(drop=True)
        self.listed = set(self.ev["i"])
        self.people = self._index()
        self.known = set(self.people["person"])
        self.names = dict(zip(self.people["person"], self.people["name"]))

    def label(self, person):
        return self.names.get(person, person)

    def _load_with_ids(self, path, sheets):
        """Corrected workbook: every jury row already says who the person is, so the names are not read again."""
        xls = pd.ExcelFile(path)
        ev = xls.parse("events", dtype=str)
        lg = xls.parse("jury_long", dtype=str).reset_index(drop=True)
        self.ev_all, self.lg = ev, lg
        ev = ev[ev["Section"].notna() & (ev["Section"] != "")].copy()
        if not len(ev):
            raise WorkbookError("The `events` sheet has no rows with a Section, so there is nothing to show.")
        for col in ("Defense_Date", "All_Fields", "ERROR", "Institution", "Rank_or_Degree"):
            if col not in ev:
                ev[col] = None
        base = ev["NACID_URL"].astype(str) + "#" + ev["Event_Order"].astype(str)
        ev["ek"] = base + base.groupby(base).cumcount().map(lambda n: f".{n}" if n else "")
        ev["person"] = ev["Name"].map(lambda n: core.std_name(core.strip_titles(n)))
        ev["i"] = ev["Staff_Person_ID"].where(ev["Staff_Person_ID"].notna(), ev["person"].map(core.name_key))
        ev["date"] = ev["Event_Date"].map(core.to_date)
        miss = ev["date"].isna() & (ev["Section"] == "Degree")                # same fallbacks as the audit desk
        ev.loc[miss, "date"] = ev.loc[miss, "Defense_Date"].map(core.to_date)
        miss = ev["date"].isna() & (ev["Section"] == "Degree")
        ev.loc[miss, "date"] = ev.loc[miss, "All_Fields"].map(lambda t: core.to_date(core.field(t, "Дата на протокол")))

        info = ev.set_index("ek")
        ek = lg["NACID_URL"].astype(str) + "#" + lg["Event_Order"].astype(str)
        s = lg[ek.isin(info.index) & lg["Person_ID"].notna()]
        ek = ek[s.index]
        role = s["Role"].where(~flag(s["Is_Consultant"]), "Consultant") if "Is_Consultant" in s else s["Role"]
        seats = pd.DataFrame({
            "row": s.index, "ek": ek, "url": s["NACID_URL"], "event": s["Event_Order"], "i": ek.map(info["i"]),
            "focal": ek.map(info["Name"]), "section": ek.map(info["Section"]), "rank": ek.map(info["Rank_or_Degree"]),
            "institution": ek.map(info["Institution"]), "date": ek.map(info["date"]), "role": role, "raw": s["Person"],
            "identity": s["Person_ID"], "dropped": False})
        seats = seats[seats["i"] != seats["identity"]]                        # nobody sits on their own jury

        self.names = dict(zip(lg["Person_ID"], lg["Person_Key"])) if "Person_Key" in lg else {}
        self.names.update(zip(ev["i"], ev["Name"]))
        if "persons" in sheets and {"Person_ID", "Canonical_Name"} <= set(sheets["persons"].columns):
            persons = xls.parse("persons", dtype=str)
            self.names.update((k, n) for k, n in zip(persons["Person_ID"], persons["Canonical_Name"]) if not blank(n))
            if "Name_Variants" in persons:
                self.variants = {k: n for k, n in zip(persons["Person_ID"], persons["Name_Variants"]) if not blank(n)}
        if "Faculty_or_Institute" in ev:                                      # tells two people with one name apart
            self.hint = ev[ev["Faculty_or_Institute"].notna()].groupby("i")["Faculty_or_Institute"].last().to_dict()
        self.note = "corrected workbook, people are matched by Person_ID"
        return ev, seats

    def _load_parsed(self, path):
        """Plain scraper output: the names are read and harmonised here, as in the audit desk."""
        data = Path(path).read_bytes()
        ev, self.ev_all, lg, seats, _ = core.load_workbook(data)
        if not len(ev):
            raise WorkbookError("The `events` sheet has no rows with a Section, so there is nothing to show.")
        self.lg = lg
        phd = ev[ev["Section"] == "Degree"].groupby("i")["date"].min().to_dict()
        seats, _ = core.auto_disambiguate(seats, phd)
        if "Person_Key_Audited" in lg.columns:                       # an audited export: identities are already decided
            if "Person_Key_Audited" in ev.columns:
                ev["i"] = ev["Person_Key_Audited"].where(ev["Person_Key_Audited"].notna(), ev["i"])
            seats["identity"] = [lg.at[r, "Person_Key_Audited"] if not blank(lg.at[r, "Person_Key_Audited"]) else k
                                 for r, k in zip(seats["row"], seats["identity"])]
            seats["i"] = seats["ek"].map(ev.set_index("ek")["i"])
            seats["dropped"] = False
            self.note = "audited workbook, reviewed names in use"
        else:
            sfile = core.Session.path_for(path)
            log = pd.DataFrame(columns=core.LOG_COLS)
            if sfile.exists():
                try:
                    log, _ = core.translate_legacy(core.Session.load(sfile).log, ev, seats, [])
                    self.note = f"names harmonised with {sfile.name} ({len(core.latest(log))} audit decisions)"
                except Exception as exc:                             # a damaged progress file must not block reading
                    log_error(exc)
                    self.note = f"{sfile.name} could not be read and was ignored"
            ev, seats = core.apply_decisions(ev, seats, lg, log)
        return ev, seats[~seats["dropped"]]

    def _index(self):
        """One row per person: key, name to show, text to search, rank, juries sat on, doctoral students."""
        ev, s = self.ev, self.seats
        def best(part):                                              # highest rank, the first one on a tie
            part = part.assign(_o=part["Rank_or_Degree"].map(lambda r: RANK_ORDER.get(r, 0)))
            return part.sort_values("_o", ascending=False, kind="stable").groupby("i")["Rank_or_Degree"].first()
        rank = best(ev[ev["Section"] == "Current position"]).combine_first(best(ev[ev["Section"] != "Degree"]))
        advising = s["role"].isin(ADVISING)
        held = s[~advising].groupby("identity")["ek"].nunique()      # juries, not rows: reviewer + member is one seat
        students = s[advising].groupby("identity")["i"].nunique()
        keys = sorted(self.listed | set(s["identity"].dropna()))
        p = pd.DataFrame({"person": keys})
        p["listed"] = p["person"].isin(self.listed)
        p["rank"] = p["person"].map(rank).fillna("").where(p["listed"], "")
        p["held"] = p["person"].map(held).fillna(0).astype(int)
        p["students"] = p["person"].map(students).fillna(0).astype(int)
        p["name"] = [self.names.get(k, k) for k in keys]
        twin = p["name"].duplicated(keep=False)                      # two people, one name: say which is which
        p.loc[twin, "name"] = [f"{n} [{self.hint.get(k, k)}]" for k, n in zip(p.loc[twin, "person"], p.loc[twin, "name"])]
        p["find"] = [f"{n} {self.variants.get(k, '')}".lower() for k, n in zip(p["person"], p["name"])]
        return p.sort_values("name").reset_index(drop=True)

    def events(self, p):
        return self.ev[self.ev["i"] == p]

    def judged_by(self, ek):
        return self.seats[self.seats["ek"] == ek]

    def held(self, p):
        return self.seats[self.seats["identity"] == p].sort_values("date", na_position="last")


# ============================================================================
# WINDOW
# ============================================================================
class Viewer(tk.Tk):
    def __init__(self, path=None):
        super().__init__()
        self.title("NACID Record Viewer")
        self.geometry("1280x860")
        self.minsize(960, 640)
        self.set_icon()
        self.book = None
        self.hist, self.hpos, self.current = [], -1, None
        self._build()
        self.start_screen()
        if path:
            self.after(150, lambda: self.open_file(path))

    def report_callback_exception(self, exc, val, tb):
        log_error(val)
        messagebox.showerror("Something went wrong", f"{explain(val)}\n\nDetails were written to {ERROR_LOG.resolve()}", parent=self)

    def set_icon(self):
        """Title bar and taskbar icon. Without the icon file the window keeps the Tk feather."""
        try:
            if os.name == "nt":
                if not FROZEN:                                    # started as a script: own taskbar button instead of Python's
                    import ctypes
                    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("NACID.RecordViewer")
                self.iconbitmap(default=str(ASSETS / "nacid_viewer.ico"))
            else:
                self._icon = tk.PhotoImage(file=str(ASSETS / "nacid_viewer.png"))
                self.iconphoto(True, self._icon)
        except Exception as exc:
            log_error(exc)

    # ------------------------------------------------------------------ layout
    def _build(self):
        have = set(tkfont.families(self))
        fam = tkfont.nametofont("TkDefaultFont").actual("family")
        if os.name == "nt":
            fam = next((f for f in ("Microsoft Sans Serif", "Tahoma", "Segoe UI") if f in have), fam)
        self.fam, self.F, self.FB = fam, (fam, 9), (fam, 9, "bold")
        self.configure(bg=GRAY)
        self.option_add("*Font", self.F)
        self.option_add("*Menu.background", GRAY)
        self.option_add("*Menu.activeBackground", NAVY)
        self.option_add("*Menu.activeForeground", WHITE)
        self.option_add("*TCombobox*Listbox.background", WHITE)
        self.option_add("*TCombobox*Listbox.selectBackground", NAVY)
        self.option_add("*TCombobox*Listbox.selectForeground", WHITE)
        st = ttk.Style(self)
        st.theme_use("classic")
        st.configure(".", background=GRAY, foreground="black", font=self.F, troughcolor="#dfdfdf", borderwidth=2,
                     highlightthickness=0, focuscolor=GRAY, selectbackground=NAVY, selectforeground=WHITE)
        st.configure("TButton", background=GRAY, relief="raised", borderwidth=2, padding=(12, 3), anchor="center")
        st.map("TButton", background=[("active", GRAY)], relief=[("pressed", "sunken")], foreground=[("disabled", "#808080")])
        st.configure("Primary.TButton", font=self.FB, highlightthickness=1, highlightcolor="black", highlightbackground="black")
        st.configure("TEntry", fieldbackground=WHITE, relief="sunken", borderwidth=2, padding=2)
        st.configure("TCombobox", fieldbackground=WHITE, relief="sunken", borderwidth=2, padding=2, arrowsize=14)
        st.map("TCombobox", fieldbackground=[("readonly", WHITE)], foreground=[("readonly", "black")],
               selectbackground=[("readonly", WHITE)], selectforeground=[("readonly", "black")])
        st.configure("Treeview", background=WHITE, fieldbackground=WHITE, rowheight=19, relief="sunken", borderwidth=2)
        st.map("Treeview", background=[("selected", NAVY)], foreground=[("selected", WHITE)])
        st.configure("Treeview.Heading", background=GRAY, relief="raised", borderwidth=2, padding=(4, 1))
        st.map("Treeview.Heading", background=[("active", GRAY)])
        st.configure("TScrollbar", background=GRAY, troughcolor="#dfdfdf", relief="raised", borderwidth=2, arrowsize=15)
        st.map("TScrollbar", background=[("active", GRAY)])
        st.configure("TNotebook", background=GRAY, borderwidth=2)
        st.configure("TNotebook.Tab", background=GRAY, padding=(10, 3), borderwidth=2)
        st.map("TNotebook.Tab", background=[("selected", GRAY)], font=[("selected", self.FB)])
        st.configure("TPanedwindow", background=GRAY)

        bar = tk.Menu(self, tearoff=0)
        filem = tk.Menu(bar, tearoff=0)
        filem.add_command(label="Open Excel file...", underline=0, accelerator="Ctrl+O", command=self.open_file)
        filem.add_separator()
        filem.add_command(label="Exit", underline=1, command=self.destroy)
        bar.add_cascade(label="File", underline=0, menu=filem)
        gom = tk.Menu(bar, tearoff=0)
        gom.add_command(label="Back", accelerator="Alt+Left", command=lambda: self.travel(-1))
        gom.add_command(label="Forward", accelerator="Alt+Right", command=lambda: self.travel(1))
        gom.add_separator()
        gom.add_command(label="Previous person in the list", accelerator="Alt+Up", command=lambda: self.step(-1))
        gom.add_command(label="Next person in the list", accelerator="Alt+Down", command=lambda: self.step(1))
        gom.add_separator()
        gom.add_command(label="Find a person", accelerator="Ctrl+F", command=lambda: self.find_box.focus_set())
        bar.add_cascade(label="Go", underline=0, menu=gom)
        self.scope = tk.StringVar(value="staff")
        viewm = tk.Menu(bar, tearoff=0)
        viewm.add_radiobutton(label="People on your list", variable=self.scope, value="staff", command=self.fill_list)
        viewm.add_radiobutton(label="Everyone named in the file", variable=self.scope, value="all", command=self.fill_list)
        bar.add_cascade(label="View", underline=0, menu=viewm)
        helpm = tk.Menu(bar, tearoff=0)
        helpm.add_command(label="How to use", command=lambda: messagebox.showinfo(
            "How to use", "Click a person on the left to read their record.\n\nGreen underlined names are links, click one to jump to that person.\n\n"
            "Back and Forward retrace the records you opened.\n\nAlt+Left / Alt+Right\tback and forward\nAlt+Up / Alt+Down\tprevious and next person in the list\n"
            "Ctrl+F\t\tsearch box\nCtrl+O\t\topen a file", parent=self))
        helpm.add_command(label="About NACID Record Viewer", command=lambda: messagebox.showinfo(
            "About NACID Record Viewer", "NACID Record Viewer\n\nReads the scraper's workbook and shows one person at a time. It never changes the file.", parent=self))
        bar.add_cascade(label="Help", underline=0, menu=helpm)
        self.config(menu=bar)

        top = tk.Frame(self, bg=GRAY, relief="raised", bd=2)
        top.pack(fill="x")
        inner = ttk.Frame(top, padding=(6, 4))
        inner.pack(fill="x")
        self.back_btn = ttk.Button(inner, text="< Back", command=lambda: self.travel(-1), state="disabled")
        self.back_btn.pack(side="left")
        self.fwd_btn = ttk.Button(inner, text="Forward >", command=lambda: self.travel(1), state="disabled")
        self.fwd_btn.pack(side="left", padx=(2, 16))
        ttk.Label(inner, text="Find:").pack(side="left")
        self.find = tk.StringVar()
        self.find_box = ttk.Entry(inner, textvariable=self.find, width=26)
        self.find_box.pack(side="left", padx=(4, 16))
        self.find.trace_add("write", lambda *a: self.fill_list())
        ttk.Label(inner, text="Show:").pack(side="left")
        self.scope_box = ttk.Combobox(inner, state="readonly", width=28, values=["People on your list", "Everyone named in the file"])
        self.scope_box.current(0)
        self.scope_box.pack(side="left", padx=(4, 16))
        self.scope_box.bind("<<ComboboxSelected>>", lambda e: (self.scope.set("staff" if self.scope_box.current() == 0 else "all"), self.fill_list()))
        ttk.Button(inner, text="Open...", command=self.open_file).pack(side="right")

        sb = tk.Frame(self, bg=GRAY)
        sb.pack(side="bottom", fill="x", padx=2, pady=2)
        self.status_lbl = tk.Label(sb, text="", bg=GRAY, anchor="w", relief="sunken", bd=1, padx=4)
        self.status_lbl.pack(side="left", fill="x", expand=True)
        self.count_lbl = tk.Label(sb, text="", bg=GRAY, anchor="w", relief="sunken", bd=1, padx=4, width=34)
        self.count_lbl.pack(side="left", padx=(2, 0))

        self.main = ttk.Frame(self, padding=(8, 6))
        self.main.pack(fill="both", expand=True)

        self.bind_all("<Control-o>", lambda e: self.open_file())
        self.bind_all("<Control-f>", lambda e: self.find_box.focus_set())
        self.bind_all("<Alt-Left>", lambda e: self.travel(-1))
        self.bind_all("<Alt-Right>", lambda e: self.travel(1))
        self.bind_all("<Alt-Up>", lambda e: self.step(-1))
        self.bind_all("<Alt-Down>", lambda e: self.step(1))

    def status(self, text):
        self.status_lbl.config(text=text)

    def start_screen(self, message=""):
        for w in self.main.winfo_children():
            w.destroy()
        desk = tk.Frame(self.main, bg=TEAL)
        desk.pack(fill="both", expand=True)
        dlg = tk.Frame(desk, bg=GRAY, relief="raised", bd=2)
        dlg.place(relx=0.5, rely=0.45, anchor="center")
        tk.Label(dlg, text=" Open", bg=NAVY, fg=WHITE, font=self.FB, anchor="w").pack(fill="x", padx=2, pady=2)
        inner = ttk.Frame(dlg, padding=(28, 16))
        inner.pack()
        ttk.Label(inner, text="Choose the Excel workbook written by the scraper.").pack(pady=(0, 12))
        ttk.Button(inner, text="Open Excel file...", style="Primary.TButton", command=self.open_file).pack(ipadx=18, ipady=4)
        if message:
            tk.Label(inner, text=message, bg=GRAY, fg="#800000", wraplength=620, justify="left").pack(pady=(14, 0))
        ttk.Label(inner, text="The file is only read, never changed.").pack(pady=(14, 0))

    def work_screen(self):
        for w in self.main.winfo_children():
            w.destroy()
        pane = ttk.Panedwindow(self.main, orient="horizontal")
        pane.pack(fill="both", expand=True)

        left = tk.Frame(pane, bg=GRAY, relief="raised", bd=2)
        tk.Label(left, text=" People", bg=NAVY, fg=WHITE, font=self.FB, anchor="w").pack(fill="x", padx=2, pady=2)
        lf = ttk.Frame(left, padding=4)
        lf.pack(fill="both", expand=True)
        cols = ("person", "rank", "held")
        self.list = ttk.Treeview(lf, columns=cols, show="headings", selectmode="browse")
        name_w = 185
        if self.book is not None and len(self.book.people):          # full three-part names need more room
            names = sorted(self.book.people["name"], key=len)
            name_w = min(max(name_w, tkfont.Font(font=self.F).measure(names[int(len(names) * 0.9)]) + 16), 300)
        for c, t, w in (("person", "Name", name_w), ("rank", "Rank", 115), ("held", "Juries", 56)):
            self.list.heading(c, text=t, command=lambda c=c: self.sort_list(c))
            self.list.column(c, width=w, anchor="w" if c != "held" else "e", stretch=c == "person")
        sy = ttk.Scrollbar(lf, orient="vertical", command=self.list.yview)
        self.list.configure(yscrollcommand=sy.set)
        self.list.pack(side="left", fill="both", expand=True)
        sy.pack(side="left", fill="y")
        self.list.bind("<<TreeviewSelect>>", self.on_pick)
        self.sort_col, self.sort_rev = "person", False
        pane.add(left, weight=1)

        right = tk.Frame(pane, bg=GRAY, relief="raised", bd=2)
        self.caption = tk.Label(right, text="", bg=NAVY, fg=WHITE, font=(self.fam, 10, "bold"), anchor="w", padx=4, pady=2)
        self.caption.pack(fill="x", padx=2, pady=2)
        self.tabs = ttk.Notebook(right)
        self.tabs.pack(fill="both", expand=True, padx=4, pady=4)
        rec = ttk.Frame(self.tabs)
        self.text = tk.Text(rec, wrap="word", bg=WHITE, fg="black", relief="sunken", bd=2, padx=12, pady=8, cursor="arrow",
                            font=(self.fam, 10), spacing1=1, spacing3=2, highlightthickness=0)
        ty = ttk.Scrollbar(rec, orient="vertical", command=self.text.yview)
        self.text.configure(yscrollcommand=ty.set)
        self.text.pack(side="left", fill="both", expand=True)
        ty.pack(side="left", fill="y")
        t = self.text
        t.tag_configure("h1", font=(self.fam, 15, "bold"), foreground=NAVY, spacing3=4)
        t.tag_configure("h2", font=(self.fam, 11, "bold"), foreground=WHITE, background=NAVY, spacing1=14, spacing3=6, lmargin1=4)
        t.tag_configure("h3", font=(self.fam, 10, "bold"), spacing1=10, spacing3=2)
        t.tag_configure("label", font=(self.fam, 10, "bold"))
        t.tag_configure("body", lmargin1=18, lmargin2=18)
        t.tag_configure("small", foreground="#404040", lmargin1=18, lmargin2=18, font=(self.fam, 9))
        t.tag_configure("link", foreground=LINK, underline=True)
        t.tag_configure("url", foreground=NAVY, underline=True)
        for tag in ("link", "url"):
            t.tag_bind(tag, "<Enter>", lambda e: t.config(cursor="hand2"))
            t.tag_bind(tag, "<Leave>", lambda e: t.config(cursor="arrow"))
        self.tabs.add(rec, text="Record")
        self.ev_tab = ttk.Frame(self.tabs)
        self.tabs.add(self.ev_tab, text="Events (all columns)")
        self.jl_tab = ttk.Frame(self.tabs)
        self.tabs.add(self.jl_tab, text="Jury rows (all columns)")
        pane.add(right, weight=4)
        self.after(80, lambda: pane.winfo_exists() and pane.sashpos(0, name_w + 187))     # room for name, rank and juries

    # ------------------------------------------------------------------ file
    def open_file(self, path=None):
        if path is None:
            path = filedialog.askopenfilename(parent=self, title="Choose the scraper output", initialdir=str(getattr(self, "last_dir", HERE)),
                                              filetypes=[("Excel workbook", "*.xlsx *.xlsm"), ("All files", "*.*")])
            if not path:
                return
        path = Path(path)
        self.status(f"Opening {path.name}, a few seconds...")
        self.config(cursor="watch")
        self.update()
        try:
            book = Book(path)
        except Exception as exc:
            log_error(exc)
            self.config(cursor="")
            self.status("")
            if self.book is None:
                self.start_screen(explain(exc, path))
            messagebox.showerror("Could not open the file", f"{explain(exc, path)}\n\nDetails were written to {ERROR_LOG.resolve()}", parent=self)
            return
        self.config(cursor="")
        self.book, self.path, self.last_dir = book, path, path.resolve().parent
        self.hist, self.hpos, self.current = [], -1, None
        self.title(f"{path.name} - NACID Record Viewer")
        self.work_screen()
        self.fill_list()
        self.status(f"{path.name}" + (f" · {book.note}" if book.note else ""))
        first = self.list.get_children()
        if first:
            self.show(first[0])

    # ------------------------------------------------------------------ list
    def fill_list(self):
        if self.book is None:
            return
        self.scope_box.current(0 if self.scope.get() == "staff" else 1)
        p = self.book.people
        if self.scope.get() == "staff":
            p = p[p["listed"]]
        q = self.find.get().strip().lower()
        if q:
            p = p[p["find"].str.contains(q, regex=False)]          # the name shown and every spelling on record
        key = {"person": "name", "rank": "rank", "held": "held"}[self.sort_col]
        if key == "rank":                                         # sort_rev means "largest first"
            p = p.assign(_r=p["rank"].map(lambda r: RANK_ORDER.get(r, 0))).sort_values(["_r", "name"], ascending=[not self.sort_rev, True])
        else:
            p = p.sort_values([key, "name"], ascending=[not self.sort_rev, True], kind="stable")
        self.list.delete(*self.list.get_children())
        for person, name, listed, rank, held in zip(p["person"], p["name"], p["listed"], p["rank"], p["held"]):
            self.list.insert("", "end", iid=person, values=(name, rank if listed else "(not on your list)", held or ""))
        self.count_lbl.config(text=f"{len(p)} shown · {int(self.book.people['listed'].sum())} on your list · {len(self.book.people)} named")
        if self.current and self.list.exists(self.current):
            self._select(self.current)

    def sort_list(self, col):
        self.sort_rev = (not self.sort_rev) if col == self.sort_col else (col != "person")
        self.sort_col = col
        self.fill_list()

    def _select(self, person):
        if self.list.selection() != (person,):
            self.list.selection_set(person)
        self.list.see(person)
        self.after_idle(lambda: self.list.exists(person) and self.list.see(person))     # again once the list is laid out

    def on_pick(self, _=None):
        sel = self.list.selection()
        if sel and sel[0] != self.current:                     # ignore the echo of our own selection
            self.show(sel[0])

    def step(self, n):
        if self.book is None:
            return
        kids = list(self.list.get_children())
        if not kids:
            return
        k = kids.index(self.current) + n if self.current in kids else 0
        self.show(kids[min(max(k, 0), len(kids) - 1)])

    # ------------------------------------------------------------------ history
    def show(self, person, record=True):
        if self.book is None or person not in self.book.known:
            return
        if record and person != self.current:
            self.hist = self.hist[: self.hpos + 1] + [person]
            self.hpos = len(self.hist) - 1
        self.current = person
        if not self.list.exists(person):                              # a link to someone outside the current list
            if self.find.get():
                self.find.set("")
            if not self.list.exists(person):
                self.scope.set("all")
                self.fill_list()
        if self.list.exists(person):
            self._select(person)
        self.back_btn.config(state="normal" if self.hpos > 0 else "disabled")
        self.fwd_btn.config(state="normal" if self.hpos < len(self.hist) - 1 else "disabled")
        self.render(person)

    def travel(self, n):
        k = self.hpos + n
        if self.book is None or not (0 <= k < len(self.hist)):
            return
        self.hpos = k
        self.show(self.hist[k], record=False)

    # ------------------------------------------------------------------ record
    def put(self, text, *tags):
        self.text.insert("end", text, tags)

    def link(self, person, shown=None):
        if person in self.known:
            tag = f"go{len(self.text.tag_names())}"
            self.text.tag_bind(tag, "<Button-1>", lambda e, p=person: self.show(p))
            self.put(shown or self.book.label(person), "link", tag, "body")
        else:
            self.put(shown or self.book.label(person), "body")

    def line(self, label, value):
        if blank(value):
            return
        self.put(f"{label}  ", "label", "body")
        self.put(f"{value}\n", "body")

    def people_line(self, label, rows):
        if not len(rows):
            return
        self.put(f"{label}  ", "label", "body")
        for n, (_, r) in enumerate(rows.iterrows()):
            if n:
                self.put(", ", "body")
            self.link(r["identity"])
            if r["identity"] in self.book.listed:
                self.put(" (on your list)", "small")
        self.put("\n", "body")

    def render(self, p):
        b, t = self.book, self.text
        self.known = b.known
        t.config(state="normal")
        t.delete("1.0", "end")
        for tag in t.tag_names():
            if tag.startswith("go"):
                t.tag_delete(tag)
        ev = b.events(p)
        held = b.held(p)
        self.caption.config(text=f" {b.label(p)}")
        self.put(b.label(p) + "\n", "h1")

        if len(ev):
            first = ev.iloc[0]
            self.put(f'On your list as "{first["Name"]}".  ', "small")
            url = first["NACID_URL"]
            self.text.tag_bind("url", "<Button-1>", lambda e, u=url: webbrowser.open(u))
            self.put("Open the NACID profile", "url")
            self.put("\n", "small")
        else:
            written = sorted(set(held["raw"]))
            self.put("Not on your list. The file knows this person only from other people's juries.\n", "small")
            self.put("Written in the register as  " + "  |  ".join(written[:8]) + ("  | ..." if len(written) > 8 else "") + "\n", "small")

        # ---- at a glance
        deg = ev[ev["Section"] == "Degree"]
        pos = ev[ev["Section"] != "Degree"]
        if len(ev):
            self.put(" At a glance\n", "h2")
            phd = deg["date"].dropna().min() if len(deg) else None
            hire = pos["date"].dropna().min() if len(pos) else None
            doc = pos.loc[pos["Rank_or_Degree"].isin(["Доцент", "Професор"]), "date"].dropna().min() if len(pos) else None
            cur = pos[pos["Section"] == "Current position"]
            self.line("Current position", "; ".join(f'{r["Rank_or_Degree"]}, {r["Institution"]}' for _, r in cur.iterrows()))
            self.line("First degree", day(phd))
            self.line("First appointment on record", day(hire))
            d = years_between(phd, hire)
            if d is not None:
                self.line("From degree to first appointment", f"{d:+.1f} years" + ("  (employed before the degree)" if d < 0 else ""))
            d = years_between(phd, doc)
            if d is not None and d > 0:
                self.line("From degree to docent", f"{d:.1f} years")
            adv = b.seats[(b.seats["i"] == p) & (b.seats["role"] == "Advisor")]
            self.people_line("Advisor", adv.drop_duplicates("identity"))
            self.people_line("Scientific consultant", b.seats[(b.seats["i"] == p) & (b.seats["role"] == "Consultant")].drop_duplicates("identity"))
            if len(adv):
                mine = b.seats[(b.seats["i"] == p) & (b.seats["section"] != "Degree") & b.seats["identity"].isin(set(adv["identity"]))]
                if len(mine):
                    self.line("Own advisor on later juries", f'{mine["ek"].nunique()} of {pos["ek"].isin(set(b.seats["ek"])).sum()} appointment juries on record')
        self.line("Juries sat on, for other people", int(held.loc[~held["role"].isin(ADVISING), "ek"].nunique()) or None)
        self.line("Juries chaired", int(held.loc[held["role"] == "Jury chair", "ek"].nunique()) or None)
        self.line("Doctoral students in the file", held.loc[held["role"] == "Advisor", "i"].nunique() or None)

        # ---- degrees and appointments, every field
        for title, part in ((" Degrees", deg), (" Appointments", pos)):
            if not len(part):
                continue
            self.put(title + "\n", "h2")
            for _, e in part.iterrows():
                head = f'{e["Rank_or_Degree"]}' + (f', {e["Institution"]}' if not blank(e["Institution"]) else "")
                self.put(f'{day(e["date"]) or "no date"}   {head}\n', "h3")
                if e["Section"] != "Degree":
                    self.line("Status", "current" if e["Section"] == "Current position" else "past")
                j = b.judged_by(e["ek"])
                self.people_line("Advisor", j[j["role"] == "Advisor"])
                self.people_line("Scientific consultant", j[j["role"] == "Consultant"])
                self.people_line("Jury chair", j[j["role"] == "Jury chair"])
                self.people_line("Jury members", j[j["role"] == "Jury member"])
                self.people_line("Reviewers", j[j["role"] == "Reviewer"])
                self.people_line("Opinions", j[j["role"] == "Opinion"])
                shown = {"Name", "Name_Std", "NACID_URL", "Event_Order", "Section", "Rank_or_Degree", "Institution", "Advisor", "Jury_Chair",
                         "Jury_Members", "Reviewers", "All_Fields", "ERROR", "Person_Key_Audited", "Audit_Edited"}
                for c in b.ev_all.columns:                              # every other column of the events sheet, bar the ID keys
                    if c not in shown and not c.endswith("_IDs") and c != "Staff_Person_ID" and c in e.index and not blank(e[c]):
                        self.line(c.replace("_", " "), e[c])
                if not blank(e.get("Audit_Edited")):
                    self.line("Corrected in the audit", e["Audit_Edited"])
                fields = [f for f in str(e.get("All_Fields") or "").split(" | ") if ":" in f] if not blank(e.get("All_Fields")) else []
                if fields:
                    self.put("As written in the register\n", "small")
                    for f in fields:
                        label, _, value = f.partition(":")
                        if value.strip():
                            self.put(f"{label.strip()}:  {value.strip()}\n", "small")
                if not blank(e.get("ERROR")):
                    self.line("Scraper error", e["ERROR"])

        # ---- the other direction
        students = held[held["role"].isin(ADVISING)]
        if len(students):
            self.put(" Doctoral students\n", "h2")
            for _, r in students.drop_duplicates("i").iterrows():
                self.put(f'{day(r["date"])}   ', "body")
                self.link(r["i"])
                self.put(f'   {r["rank"]}' + (f', {r["institution"]}' if not blank(r["institution"]) else "")
                         + ("   as scientific consultant" if r["role"] == "Consultant" else "") + "\n", "body")
        sat = held[~held["role"].isin(ADVISING)]
        if len(sat):
            self.put(f" Juries sat on, for other people ({sat['ek'].nunique()})\n", "h2")
            roles = sat.groupby("ek")["role"].agg(lambda x: ", ".join(dict.fromkeys(ROLE_TEXT.get(v, v) for v in x)))
            for _, r in sat.drop_duplicates("ek").iterrows():
                self.put(f'{day(r["date"])}   {roles[r["ek"]]} for ', "body")
                self.link(r["i"])
                self.put(f'   {r["rank"]}' + (f', {r["institution"]}' if not blank(r["institution"]) else "") + "\n", "body")
        t.config(state="disabled")
        t.yview_moveto(0)

        ev_rows = b.ev_all[b.ev_all["NACID_URL"].isin(set(ev["NACID_URL"]))] if len(ev) else b.ev_all.iloc[0:0]
        self.table(self.ev_tab, ev_rows)
        rows = sorted(set(b.seats.loc[(b.seats["i"] == p) | (b.seats["identity"] == p), "row"]))
        self.table(self.jl_tab, b.lg.loc[[r for r in rows if r in b.lg.index]].drop(columns=[c for c in ("ek",) if c in b.lg.columns]))
        self.tabs.tab(1, text=f"Events (all columns) · {len(ev_rows)}")
        self.tabs.tab(2, text=f"Jury rows (all columns) · {len(rows)}")

    def table(self, parent, df):
        for w in parent.winfo_children():
            w.destroy()
        cols = list(df.columns)
        tv = ttk.Treeview(parent, columns=cols, show="headings", selectmode="browse")
        for c in cols:
            tv.heading(c, text=c)
            longest = max([len(str(v)) for v in df[c] if not blank(v)] + [len(c)])       # empty columns have nothing to measure
            tv.column(c, width=int(min(longest * 7 + 20, 360)), anchor="w", stretch=False)
        for n, (_, r) in enumerate(df.iterrows()):
            tv.insert("", "end", iid=str(n), values=["" if blank(r[c]) else str(r[c]) for c in cols])
        sx = ttk.Scrollbar(parent, orient="horizontal", command=tv.xview)
        sy = ttk.Scrollbar(parent, orient="vertical", command=tv.yview)
        tv.configure(xscrollcommand=sx.set, yscrollcommand=sy.set)
        tv.grid(row=0, column=0, sticky="nsew")
        sy.grid(row=0, column=1, sticky="ns")
        sx.grid(row=1, column=0, sticky="ew")
        parent.rowconfigure(0, weight=1)
        parent.columnconfigure(0, weight=1)


def launch(path=None):
    """Open the viewer in this process. The call returns when the window is closed."""
    if IMPORT_ERROR is not None:
        log_error(IMPORT_ERROR)
        root = tk.Tk()
        root.withdraw()
        why = (f"nacid_audit_app.py must be in the same folder as this file.\n\nFolder: {HERE}"
               if "nacid_audit_app" in str(IMPORT_ERROR) else explain(IMPORT_ERROR))
        messagebox.showerror("NACID Record Viewer cannot start", why)
        root.destroy()
        return
    app = Viewer(path)
    app.lift()
    app.attributes("-topmost", True)
    app.after(600, lambda: app.attributes("-topmost", False))
    app.focus_force()
    app.mainloop()


def open_window(path=None):
    """Start the viewer as a separate program, so a notebook cell returns at once."""
    args = [sys.executable] + ([] if FROZEN else [str(Path(__file__).resolve())]) + ([str(path)] if path else [])
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
    return subprocess.Popen(args, cwd=str(Path.cwd()), creationflags=flags)


if __name__ == "__main__":
    try:
        launch(sys.argv[1] if len(sys.argv) > 1 else None)
    except Exception as exc:
        log_error(exc)
        raise
