"""
NACID audit desk, desktop window
================================
Opens in its own window and walks you through the problematic cases one by one.

Start it in any of these ways
    double-click this file, or run        python nacid_audit_gui.py
    from a notebook cell                  import nacid_audit_gui as gui; gui.open_window()

The window starts with an "Open Excel file…" button. Pick the workbook the scraper wrote
(sheets `events` and `jury_long`). You can also pass the file directly,
    python nacid_audit_gui.py FEBA_careers_juries.xlsx --reviewer SR

Needs `nacid_audit_app.py` in the same folder (it holds the checks), plus pandas and openpyxl.
Tkinter comes with Python, so there is nothing else to install.

As soon as a workbook is loaded a progress file is created next to it, <workbook name>.nacidaudit.
It holds every decision, the reviewer and the case you were on, and it is rewritten after each click.
Open the workbook again, or open the .nacidaudit file itself, and you are back where you stopped.
If anything goes wrong the window says what, and the full details go to audit_error.log.
Keys: Page Down / Page Up move between cases, Ctrl+1 … Ctrl+4 press the decision buttons from left to right.
"""
import hashlib
import os
import subprocess
import sys
import traceback
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, font as tkfont, messagebox, ttk

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
IMPORT_ERROR = None
try:
    import pandas as pd
    import nacid_audit_app as core
except Exception as exc:                      # reported in a dialog by launch()
    IMPORT_ERROR = exc

ERROR_LOG = Path("audit_error.log")
REQUIRED = {"events": ["Name", "NACID_URL", "Event_Order", "Section", "Rank_or_Degree", "Institution", "Event_Date"],
            "jury_long": ["NACID_URL", "Event_Order", "Role", "Person"]}


def log_error(exc):
    try:
        with open(ERROR_LOG, "a", encoding="utf-8") as f:
            f.write(f"\n--- {datetime.now():%Y-%m-%d %H:%M:%S} ---\n")
            f.write("".join(traceback.format_exception(type(exc), exc, exc.__traceback__)))
    except OSError:
        pass


def explain(exc, path=None):
    """Plain-language reason for the usual failures."""
    if isinstance(exc, FileNotFoundError):
        return f"The file was not found.\n\n{path}\n\nUse the Open Excel file… button and pick it."
    if isinstance(exc, PermissionError):
        return "The file could not be read. It is probably open in Excel. Close it there and try again."
    if isinstance(exc, ImportError):
        return f"A Python package is missing ({exc}).\n\nInstall it with\n    pip install pandas openpyxl"
    if isinstance(exc, WorkbookError) or (isinstance(exc, ValueError) and "audit progress file" in str(exc)):
        return str(exc)
    return f"{type(exc).__name__}: {exc}"


class WorkbookError(Exception):
    pass


def check_workbook(path):
    """Make sure the file is the scraper's output before the checks run."""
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


# Windows 95 palette
GRAY, NAVY, TEAL, WHITE, SHADOW = "#c0c0c0", "#000080", "#008080", "#ffffff", "#808080"

SHOW = ["needs review", "unsure", "needs review + unsure", "decided", "auto-passed", "everything"]
PAD = dict(padx=8, pady=4)


class AuditWindow(tk.Tk):
    def __init__(self, path=None, reviewer="", home="Софийски университет", threshold=0.90):
        super().__init__()
        self.title("NACID Audit Desk")
        self.geometry("1280x860")
        self.minsize(1000, 700)
        self.home, self.threshold = home, threshold
        self.loaded = False
        self.path = None
        self.queue, self.pos, self.decision_buttons = [], 0, []
        self._build_frame(reviewer)
        self.start_screen()
        if path:
            self.after(150, lambda: self.open_file(path))

    def report_callback_exception(self, exc, val, tb):
        """Any error inside a button click lands here instead of killing the window."""
        log_error(val)
        messagebox.showerror("Something went wrong", f"{explain(val)}\n\nNothing was lost, decisions already saved stay saved.\n"
                             f"Details were written to {ERROR_LOG.resolve()}", parent=self)

    def start_screen(self, message=""):
        self.loaded = False
        for w in list(self.body.winfo_children()) + list(self.buttons.winfo_children()):
            w.destroy()
        self.decision_buttons = []
        self.title_lbl.config(text="Open the scraper's Excel file to begin")
        self.sub_lbl.config(text="The workbook with the sheets `events` and `jury_long`. Every entry is checked when it opens, "
                                 "and you then go through the problematic cases one by one.")
        self.last_lbl.config(text="")
        self.pos_lbl.config(text="")
        desk = tk.Frame(self.body, bg=TEAL)                       # the teal desktop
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
        ttk.Label(inner, text=f"Current folder: {Path.cwd()}").pack(pady=(14, 0))

    def open_file(self, path=None):
        if path is None:
            path = filedialog.askopenfilename(parent=self, title="Open the scraper output or a saved audit", initialdir=str(Path.cwd()),
                                              filetypes=[("Workbook or audit progress", "*.xlsx *.xlsm *" + core.SESSION_EXT),
                                                         ("Excel workbook", "*.xlsx *.xlsm"), ("Audit progress", "*" + core.SESSION_EXT),
                                                         ("All files", "*.*")])
            if not path:
                return
        path = Path(path)
        had_file = self.loaded
        if had_file:
            self.save_progress()
        self.title_lbl.config(text=f"Opening {path.name}…")
        self.sub_lbl.config(text="Reading the workbook and running the checks. This takes a few seconds.")
        self.status("Working…")
        self.config(cursor="watch")
        self.update()
        try:
            session = None
            if path.suffix.lower() == core.SESSION_EXT:               # a progress file: find its workbook
                session = core.Session.load(path)
                src = session.data.get("source", {})
                options = [Path(src.get("path", "")), path.with_name(src.get("file_name", "")), path.with_suffix(".xlsx")]
                book = next((o for o in options if str(o) not in ("", ".") and o.is_file()), None)
                if book is None:
                    messagebox.showinfo("Workbook not found", f'This progress file belongs to {src.get("file_name", "a workbook")}, '
                                        "which is not where it used to be. Point to it in the next window.", parent=self)
                    chosen = filedialog.askopenfilename(parent=self, title="Locate the workbook", initialdir=str(path.parent),
                                                        filetypes=[("Excel workbook", "*.xlsx *.xlsm")])
                    if not chosen:
                        raise WorkbookError("The workbook for this progress file was not chosen, so nothing was opened.")
                    book = Path(chosen)
                path = book
            check_workbook(path)
            data = path.read_bytes()
            sha = hashlib.sha1(data).hexdigest()
            ev, ev_all, lg, seats, unparsed = core.load_workbook(data)
            if not len(ev):
                raise WorkbookError("The `events` sheet has no rows with a Section, so there is nothing to audit.")
            phd = ev[ev["Section"] == "Degree"].groupby("i")["date"].min().to_dict()
            seats, ambiguous = core.auto_disambiguate(seats, phd)
            static_items = core.build_items(ev, lg, seats, unparsed, ambiguous, self.home, self.threshold)

            notes = []
            if session is None:
                sfile = core.Session.path_for(path)
                if sfile.exists():
                    session = core.Session.load(sfile)
                else:                                                 # first time this workbook is opened
                    session = core.Session(sfile)
                    old = core.STORE / f"{path.stem}_{sha[:8]}" / "decisions.csv"
                    if old.exists():                                  # decisions made with the previous version
                        session.set_log(core.read_log(old.parent))
                        notes.append(f"{len(session.data['decisions'])} decisions were carried over from audit_store.")
            log, _ = core.translate_legacy(session.log, ev, seats, static_items)
            session.set_log(log)
            was = session.data.get("source", {})
            if was.get("sha1") and was["sha1"] != sha and len(log):
                _, seats_now = core.apply_decisions(ev, seats, lg, log)
                live = {it["id"] for it in static_items + core.advisor_on_jury_items(seats_now)}
                last = core.latest(log)
                kept = sum(k in live for k in last)
                notes.append(f"The workbook has changed since this audit was saved. {kept} of {len(last)} decided cases still match it "
                             "and are applied. The others stay in the log.")
            session.data["source"] = dict(file_name=path.name, path=str(path.resolve()), sha1=sha, size=len(data),
                                          events=int(len(ev)), people=int(ev["i"].nunique()))
            session.data["settings"] = dict(home=self.home, threshold=self.threshold)
            if not self.reviewer.get().strip():
                self.reviewer.set(session.data.get("reviewer", ""))
            session.save()                                            # the progress file exists from the moment a workbook is loaded
        except Exception as exc:
            log_error(exc)
            self.config(cursor="")
            self.status("")
            if had_file:                              # keep working on the file that was already open
                self.render()
            else:
                self.start_screen(explain(exc, path))
            messagebox.showerror("Could not open the file", f"{explain(exc, path)}\n\nDetails were written to {ERROR_LOG.resolve()}", parent=self)
            return
        self.config(cursor="")
        self.path, self.ev, self.ev_all, self.lg, self.seats = path, ev, ev_all, lg, seats
        self.static_items, self.session = static_items, session
        self.loaded = True
        self.title(f"{path.name} - NACID Audit Desk")
        self.refresh()
        view = session.data.get("view", {})                           # back to where you stopped
        code = view.get("check")
        self.check_box.current(self.check_codes.index(code) if code in self.check_codes else 0)
        if view.get("show") in SHOW:
            self.show_var.set(view["show"])
        self.rebuild_queue()
        if view.get("item_id") in self.queue:
            self.pos = self.queue.index(view["item_id"])
            self.render()
        self.status(f"Ready. Progress is saved in {session.path.name}")
        if notes:
            messagebox.showinfo("Audit progress", "\n\n".join(notes), parent=self)

    def save_progress(self, announce=False):
        """Write reviewer, position and counts to the progress file. Decisions are already written when they are made."""
        if not self.loaded:
            return
        t = self.table
        code = self.check_codes[max(self.check_box.current(), 0)]
        self.session.data["reviewer"] = self.reviewer.get().strip()
        self.session.data["view"] = dict(check=code, show=self.show_var.get(),
                                         item_id=self.queue[self.pos] if self.queue else None, position=self.pos + 1 if self.queue else 0)
        self.session.data["progress"] = dict(entries=int(len(t)), **{k.replace(" ", "_").replace("-", "_"): int((t["status"] == k).sum())
                                             for k in ("auto-passed", "decided", "needs review", "unsure")})
        try:
            self.session.save()
        except OSError as exc:
            log_error(exc)
            messagebox.showerror("Progress not saved", f"The progress file could not be written.\n\n{self.session.path}\n\n{exc}", parent=self)
            return
        if announce:
            self.status(f"Progress saved to {self.session.path.name} at {datetime.now().strftime('%H:%M:%S')}")

    def close(self):
        self.save_progress()
        self.destroy()

    # ------------------------------------------------------------------ layout
    def _build_frame(self, reviewer):
        # Windows: the TrueType successor of the Windows 95 system font, which has Cyrillic.
        # Elsewhere: whatever the system default is, since a guessed font may lack Cyrillic glyphs.
        have = set(tkfont.families(self))
        fam = tkfont.nametofont("TkDefaultFont").actual("family")
        if os.name == "nt":
            fam = next((f for f in ("Microsoft Sans Serif", "Tahoma", "Segoe UI") if f in have), fam)
        self.F, self.FB, self.FBIG = (fam, 9), (fam, 9, "bold"), (fam, 11)
        self.configure(bg=GRAY)
        self.option_add("*Font", self.F)
        self.option_add("*Menu.background", GRAY)
        self.option_add("*Menu.activeBackground", NAVY)
        self.option_add("*Menu.activeForeground", WHITE)
        self.option_add("*TCombobox*Listbox.background", WHITE)
        self.option_add("*TCombobox*Listbox.selectBackground", NAVY)
        self.option_add("*TCombobox*Listbox.selectForeground", WHITE)

        st = ttk.Style(self)
        st.theme_use("classic")                              # flat grey, square, bevelled, the same on every system
        st.configure(".", background=GRAY, foreground="black", font=self.F, troughcolor="#dfdfdf", borderwidth=2,
                     highlightthickness=0, focuscolor=GRAY, selectbackground=NAVY, selectforeground=WHITE)
        st.configure("TFrame", background=GRAY)
        st.configure("TLabel", background=GRAY)
        st.configure("Sub.TLabel", background=GRAY, foreground="black")
        st.configure("Raw.TLabel", background=GRAY, font=self.FBIG)
        st.configure("TButton", background=GRAY, relief="raised", borderwidth=2, padding=(12, 3), anchor="center")
        st.map("TButton", background=[("active", GRAY)], relief=[("pressed", "sunken")])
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

        # ---- menu bar
        bar = tk.Menu(self, tearoff=0)
        filem = tk.Menu(bar, tearoff=0)
        filem.add_command(label="Open workbook or saved audit...", underline=0, accelerator="Ctrl+O", command=self.open_file)
        filem.add_command(label="Save progress", underline=0, accelerator="Ctrl+S", command=lambda: self.save_progress(announce=True))
        filem.add_command(label="Export audited workbook...", underline=0, command=self.export)
        filem.add_separator()
        filem.add_command(label="Exit", underline=1, command=self.close)
        bar.add_cascade(label="File", underline=0, menu=filem)
        self.show_var = tk.StringVar(value="needs review + unsure")
        viewm = tk.Menu(bar, tearoff=0)
        for opt in SHOW:
            viewm.add_radiobutton(label=opt.capitalize(), variable=self.show_var, value=opt, command=self.rebuild_queue)
        bar.add_cascade(label="View", underline=0, menu=viewm)
        casem = tk.Menu(bar, tearoff=0)
        casem.add_command(label="Next case", accelerator="Page Down", command=lambda: self.move(1))
        casem.add_command(label="Previous case", accelerator="Page Up", command=lambda: self.move(-1))
        bar.add_cascade(label="Case", underline=0, menu=casem)
        helpm = tk.Menu(bar, tearoff=0)
        helpm.add_command(label="Keyboard shortcuts", command=lambda: messagebox.showinfo(
            "Keyboard shortcuts", "Page Down / Page Up\tnext and previous case\nCtrl+1 ... Ctrl+4\tdecision buttons, left to right\nCtrl+O\t\topen an Excel file", parent=self))
        helpm.add_command(label="About NACID Audit Desk", command=lambda: messagebox.showinfo(
            "About NACID Audit Desk", "NACID Audit Desk\n\nChecks every entry of the scraper output and keeps all progress "
            "in a .nacidaudit file next to the workbook, rewritten after every decision.", parent=self))
        bar.add_cascade(label="Help", underline=0, menu=helpm)
        self.config(menu=bar)

        # ---- toolbar
        top = tk.Frame(self, bg=GRAY, relief="raised", bd=2)
        top.pack(fill="x")
        inner = ttk.Frame(top, padding=(6, 4))
        inner.pack(fill="x")
        ttk.Label(inner, text="Reviewer:").pack(side="left")
        self.reviewer = tk.StringVar(value=reviewer)
        ttk.Entry(inner, textvariable=self.reviewer, width=12).pack(side="left", padx=(4, 14))
        ttk.Label(inner, text="Check:").pack(side="left")
        self.check_var = tk.StringVar(value="All checks")
        self.check_box = ttk.Combobox(inner, textvariable=self.check_var, state="readonly", width=38)
        self.check_box.pack(side="left", padx=(4, 14))
        self.check_box.bind("<<ComboboxSelected>>", lambda e: self.rebuild_queue())
        ttk.Label(inner, text="Show:").pack(side="left")
        show = ttk.Combobox(inner, textvariable=self.show_var, values=SHOW, state="readonly", width=22)
        show.pack(side="left", padx=(4, 14))
        show.bind("<<ComboboxSelected>>", lambda e: self.rebuild_queue())
        ttk.Button(inner, text="Export...", command=self.export).pack(side="right")
        ttk.Button(inner, text="Open...", command=self.open_file).pack(side="right", padx=6)

        # ---- status bar (packed first so it stays at the bottom)
        sb = tk.Frame(self, bg=GRAY)
        sb.pack(side="bottom", fill="x", padx=2, pady=2)
        self.status_lbl = tk.Label(sb, text="", bg=GRAY, anchor="w", relief="sunken", bd=1, padx=4)
        self.status_lbl.pack(side="left", fill="x", expand=True)
        self.progress_text = tk.Label(sb, text="", bg=GRAY, anchor="w", relief="sunken", bd=1, padx=4)
        self.progress_text.pack(side="left", padx=(2, 0))
        self.pos_lbl = tk.Label(sb, text="", bg=GRAY, width=16, anchor="w", relief="sunken", bd=1, padx=4)
        self.pos_lbl.pack(side="left", padx=(2, 0))

        # ---- wizard-style navigation and decision buttons, above the status bar
        nav = ttk.Frame(self, padding=(8, 4))
        nav.pack(side="bottom", fill="x")
        ttk.Button(nav, text="Next >", command=lambda: self.move(1)).pack(side="right")
        ttk.Button(nav, text="< Back", command=lambda: self.move(-1)).pack(side="right", padx=(0, 2))
        self.buttons = ttk.Frame(nav)
        self.buttons.pack(side="left")
        tk.Frame(self, height=2, bd=1, relief="sunken", bg=GRAY).pack(side="bottom", fill="x", padx=8)

        notef = ttk.Frame(self, padding=(8, 4))
        notef.pack(side="bottom", fill="x")
        ttk.Label(notef, text="Note (saved with the decision):").pack(side="left")
        self.note = tk.StringVar()
        ttk.Entry(notef, textvariable=self.note).pack(side="left", fill="x", expand=True, padx=6)

        # ---- progress, blocky like a file copy dialog
        prog = ttk.Frame(self, padding=(8, 6, 8, 2))
        prog.pack(fill="x")
        ttk.Label(prog, text="Review progress:").pack(side="left", padx=(0, 6))
        self.progress = tk.Canvas(prog, height=16, bg=GRAY, relief="sunken", bd=2, highlightthickness=0)
        self.progress.pack(side="left", fill="x", expand=True)
        self.progress_frac = 0.0
        self.progress.bind("<Configure>", lambda e: self.set_progress(self.progress_frac))

        # ---- the case, framed like a window of its own
        case = tk.Frame(self, bg=GRAY, relief="raised", bd=2)
        case.pack(fill="both", expand=True, padx=8, pady=6)
        cap = tk.Frame(case, bg=NAVY)
        cap.pack(fill="x", padx=2, pady=2)
        self.title_lbl = tk.Label(cap, text="", bg=NAVY, fg=WHITE, font=(fam, 10, "bold"), anchor="w", justify="left", wraplength=1200, padx=4, pady=2)
        self.title_lbl.pack(fill="x")
        self.sub_lbl = tk.Label(case, text="", bg=GRAY, anchor="w", justify="left", wraplength=1220, padx=6)
        self.sub_lbl.pack(fill="x", pady=(2, 0))
        self.last_lbl = tk.Label(case, text="", bg=GRAY, fg=NAVY, anchor="w", justify="left", wraplength=1220, padx=6, font=self.FB)
        self.last_lbl.pack(fill="x")
        self.body = ttk.Frame(case, padding=(8, 4))
        self.body.pack(fill="both", expand=True)

        self.bind_all("<Control-o>", lambda e: self.open_file())
        self.bind_all("<Control-s>", lambda e: self.save_progress(announce=True))
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.bind_all("<Next>", lambda e: self.move(1))
        self.bind_all("<Prior>", lambda e: self.move(-1))
        for n in range(1, 5):
            self.bind_all(f"<Control-Key-{n}>", lambda e, n=n: self.press(n))

    def set_progress(self, frac):
        """Chunky blue blocks."""
        self.progress_frac = frac
        c = self.progress
        c.delete("all")
        w, h = c.winfo_width() - 6, c.winfo_height() - 6
        block, gap = 9, 2
        n = int(max(w, 0) // (block + gap))
        for k in range(int(round(n * frac))):
            x = 4 + k * (block + gap)
            c.create_rectangle(x, 4, x + block, 4 + h - 2, fill=NAVY, outline=NAVY)

    def status(self, text):
        self.status_lbl.config(text=text)

    # ------------------------------------------------------------------ state
    def refresh(self):
        self.log = self.session.log
        self.ev_a, self.seats_a = core.apply_decisions(self.ev, self.seats, self.lg, self.log)
        items = self.static_items + core.advisor_on_jury_items(self.seats_a)
        known = {it["id"] for it in items}
        for iid, r in core.latest(self.log).items():
            if iid not in known:
                items.append(dict(id=iid, check=r["check"], subject=r["subject"], title=r.get("title") or "(no longer applies)",
                                  auto=r.get("auto_verdict") or "review", reason=r.get("auto_reason", ""), data={}, stale=True))
        self.items = {it["id"]: it for it in items}
        self.table = core.status_table(items, self.log).set_index("item_id", drop=False)
        t = self.table
        open_ = t["status"].isin(["needs review", "unsure"])
        labels = ["All checks"] + [f"{core.CHECK_LABEL[c]} ({int((open_ & (t['check'] == c)).sum())} open)"
                                   for c in core.CHECK_LABEL if (t["check"] == c).any()]
        self.check_codes = [None] + [c for c in core.CHECK_LABEL if (t["check"] == c).any()]
        current = self.check_box.current()
        self.check_box.config(values=labels)
        self.check_box.current(max(current, 0))
        done = int((t["status"] == "decided").sum())
        todo = int((t["status"] == "needs review").sum())
        unsure = int((t["status"] == "unsure").sum())
        auto = int((t["status"] == "auto-passed").sum())
        need = done + todo + unsure
        self.set_progress(done / need if need else 1.0)
        self.progress_text.config(text=f"{len(t)} entries · {auto} auto-passed · {done} decided · {todo} to review · {unsure} unsure")

    def rebuild_queue(self):
        if not self.loaded:
            return
        t = self.table
        code = self.check_codes[max(self.check_box.current(), 0)]
        if code:
            t = t[t["check"] == code]
        show = self.show_var.get()
        if show == "needs review + unsure":
            t = t[t["status"].isin(["needs review", "unsure"])]
        elif show != "everything":
            t = t[t["status"] == show]
        order = {c: n for n, c in enumerate(core.CHECK_LABEL)}
        t = t.assign(_o=t["check"].map(order)).sort_values("_o", kind="stable")
        self.queue = list(t["item_id"])
        self.pos = 0
        self.render()
        self.save_progress()

    def move(self, step):
        if not self.loaded or not self.queue:
            return
        self.pos = min(max(self.pos + step, 0), len(self.queue) - 1)
        self.render()
        self.save_progress()

    def press(self, n):
        if self.loaded and n <= len(self.decision_buttons):
            self.decision_buttons[n - 1].invoke()

    def save(self, it, decision, payload):
        who = self.reviewer.get().strip()
        if not who:
            messagebox.showwarning("Reviewer missing", "Type your name or initials in the Reviewer box first, the log records who decided.")
            return
        try:
            self.session.append(reviewer=who, input_file=self.path.name, item_id=it["id"], check=it["check"], subject=it["subject"],
                                title=it["title"], decision=decision, payload=payload, note=self.note.get().strip(),
                                auto_verdict=it["auto"], auto_reason=it["reason"])
        except OSError as exc:
            self.session.data["decisions"].pop()
            log_error(exc)
            messagebox.showerror("Decision not saved", f"The progress file could not be written, so this decision was not recorded.\n\n{self.session.path}\n\n{exc}", parent=self)
            return
        self.status(f'Saved "{decision}" for {it["subject"]} at {datetime.now().strftime("%H:%M:%S")}')
        self.note.set("")
        self.refresh()
        if self.pos < len(self.queue) - 1:
            self.pos += 1
        self.render()
        self.save_progress()

    def export(self):
        if not self.loaded:
            messagebox.showinfo("No file open", "Open the scraper's Excel file first.", parent=self)
            return
        out = self.path.with_name(self.path.stem + "_audited.xlsx")
        try:
            out.write_bytes(core.export_workbook(self.ev_a, self.ev_all, self.seats_a, self.table.reset_index(drop=True), self.log))
        except PermissionError:
            messagebox.showerror("Could not write", f"{out.name} is open in Excel. Close it and try again.")
            return
        self.status(f"Exported {out}")
        messagebox.showinfo("Exported", f"Audited workbook written to\n{out}\n\nIt contains the decision log as a sheet. "
                            f"Your progress stays in\n{self.session.path}", parent=self)

    # ------------------------------------------------------------------ widgets
    def tree(self, parent, df, height=6, select="extended", hide=()):
        frame = ttk.Frame(parent)
        frame.pack(fill="both", expand=True, pady=4)
        cols = [c for c in df.columns if c not in hide]
        tv = ttk.Treeview(frame, columns=cols, show="headings", height=min(max(len(df), 2), height), selectmode=select)
        for c in cols:
            tv.heading(c, text=c.replace("_", " "))
            width = int(min(max(df[c].astype(str).str.len().max() if len(df) else 8, len(c)) * 8 + 24, 420))
            tv.column(c, width=width, anchor="w", stretch=True)
        for n, (_, r) in enumerate(df.iterrows()):
            tv.insert("", "end", iid=str(n), values=[("" if pd.isna(r[c]) else str(r[c])) for c in cols])
        sx = ttk.Scrollbar(frame, orient="horizontal", command=tv.xview)
        sy = ttk.Scrollbar(frame, orient="vertical", command=tv.yview)
        tv.configure(xscrollcommand=sx.set, yscrollcommand=sy.set)
        tv.grid(row=0, column=0, sticky="nsew")
        sy.grid(row=0, column=1, sticky="ns")
        sx.grid(row=1, column=0, sticky="ew")
        frame.rowconfigure(0, weight=1)
        frame.columnconfigure(0, weight=1)
        return tv

    def raw(self, heading, text):
        ttk.Label(self.body, text=heading, style="Sub.TLabel").pack(anchor="w", pady=(6, 0))
        ttk.Label(self.body, text=str(text), style="Raw.TLabel", wraplength=1220, justify="left").pack(anchor="w")

    def field(self, label, value="", values=None, width=60):
        f = ttk.Frame(self.body)
        f.pack(fill="x", pady=6)
        ttk.Label(f, text=label).pack(side="left")
        var = tk.StringVar(value=value)
        w = ttk.Combobox(f, textvariable=var, values=values, width=width) if values is not None else ttk.Entry(f, textvariable=var, width=width)
        w.pack(side="left", padx=6)
        return var

    def button(self, text, command, primary=False):
        n = len(self.decision_buttons) + 1
        b = ttk.Button(self.buttons, text=f"{text}   (Ctrl+{n})" if n <= 4 else text, command=command,
                       style="Primary.TButton" if primary else "TButton")
        b.pack(side="left", padx=(0, 8))
        self.decision_buttons.append(b)
        return b

    # ------------------------------------------------------------------ one case
    def render(self):
        for w in list(self.body.winfo_children()) + list(self.buttons.winfo_children()):
            w.destroy()
        self.decision_buttons = []
        if not self.queue:
            self.title_lbl.config(text="Nothing in this view.")
            self.sub_lbl.config(text="Change Check or Show above to see other cases.")
            self.last_lbl.config(text="")
            self.pos_lbl.config(text="")
            return
        iid = self.queue[self.pos]
        it, row = self.items[iid], self.table.loc[iid]
        self.pos_lbl.config(text=f"Case {self.pos + 1} of {len(self.queue)}")
        self.title_lbl.config(text=it["title"])
        self.sub_lbl.config(text=f'{core.CHECK_LABEL.get(it["check"], it["check"])}  ·  {row["status"]}  ·  automatic check: {it["reason"]}')
        self.last_lbl.config(text=(f'Last decision: {row["decision"]} by {row["reviewer"]} on {row["decided_utc"]} UTC'
                                   + (f'  ·  {row["note"]}' if row["note"] else "")) if row["decision"] else "")
        if it.get("stale"):
            ttk.Label(self.body, wraplength=1200, justify="left",
                      text="After your decision these two records are no longer treated as the same person, so there is nothing left to check. "
                           "The decision stays in the log.").pack(anchor="w", pady=10)
            return
        getattr(self, "case_" + it["check"])(it)
        self.button("Unsure, come back later", lambda: self.save(it, "unsure", {}))

    def live(self):
        return self.seats_a[~self.seats_a["dropped"]]

    def events_of(self, person):
        return core.events_of(self.ev_a, person)

    def seat_table(self, g):
        g = g[["focal", "section", "rank", "date", "role", "raw", "identity"]].copy()
        g["date"] = g["date"].astype(str).str[:10]
        return g.rename(columns={"focal": "recorded_for", "raw": "as_written", "identity": "current_name"})

    def case_advisor_on_jury(self, it):
        d = it["data"]
        self.raw("Advisor, as written on the dissertation", d["advisor_raw"])
        self.raw(f'Juror, as written on the {d["rank"]} jury of {d["date"]} ({d["role"]})', d["juror_raw"])
        other = self.field("If they are different people, name for the juror", f'{d["identity"]} (2)')
        self.button("Same person", lambda: self.save(it, "confirm_same_person", dict(seat=d["seat"])), primary=True)
        self.button("Different people", lambda: self.save(it, "set_identity", dict(seat=d["seat"], identity=other.get())))

    def case_name_harmonization(self, it):
        d = it["data"]
        rows = []
        for v in d["variants"]:
            g = self.seats_a[self.seats_a["std"] == v]
            staff = self.ev_a[self.ev_a["person"] == v]
            rows.append(dict(name_as_written=v, seats=len(g),
                             years=(f'{g["date"].min().year}–{g["date"].max().year}' if g["date"].notna().any() else ""),
                             roles=", ".join(sorted(set(g["role"]))) + (" · on your staff list" if len(staff) else ""),
                             current_name=(g["identity"].mode().iloc[0] if len(g) else staff["i"].iloc[0]),
                             seen_with=", ".join(sorted(set(g["i"]))[:4]),
                             example_in_register=(g["raw"].iloc[0] if len(g) else staff["Name"].iloc[0])))
        df = pd.DataFrame(rows)
        ttk.Label(self.body, text="Spellings found in the document. The highlighted rows are the ones the harmonised name will be given to. "
                                  "Click, or Ctrl+click, to change the selection.", style="Sub.TLabel", wraplength=1220).pack(anchor="w")
        tv = self.tree(self.body, df, height=10)
        tv.selection_set(tv.get_children())
        cur = sorted(set(df["current_name"]))
        name = self.field("Harmonised name", cur[0] if len(cur) == 1 else d["suggest"])

        def harmonise():
            which = [d["variants"][int(k)] for k in tv.selection()]
            if not name.get().strip() or not which:
                messagebox.showwarning("Nothing to save", "Give a harmonised name and keep at least one spelling selected.")
                return
            self.save(it, "harmonize", dict(variants=which, identity=name.get()))
        self.button("Harmonise the selected spellings", harmonise, primary=True)
        self.button("Keep them as they are now", lambda: self.save(it, "keep_as_is", {}))

    def case_same_name_split(self, it):
        g = self.seats_a[self.seats_a["key"] == it["data"]["key"]].reset_index(drop=True)
        ttk.Label(self.body, text="Each row is one seat. Select the rows that belong to one person, type that person's name and press Assign. "
                                  "Repeat for the other person, then save.", style="Sub.TLabel", wraplength=1220).pack(anchor="w")
        tv = self.tree(self.body, self.seat_table(g), height=14)
        name = self.field("Name for the selected rows", it["data"]["key"])
        col = len(tv["columns"]) - 1

        def assign():
            for k in tv.selection():
                vals = list(tv.item(k, "values"))
                vals[col] = name.get().strip()
                tv.item(k, values=vals)
        ttk.Button(self.body, text="Assign this name to the selected rows", command=assign).pack(anchor="w")
        self.button("Save this assignment",
                    lambda: self.save(it, "assign_rows", dict(rows={g.at[int(k), "seat"]: tv.item(k, "values")[col] for k in tv.get_children()})), primary=True)

    def _name_case(self, it, by_name):
        d = it["data"]
        self.raw("As written in the register", d["raw"])
        self.raw("Recorded for", d["focal"] + (f'  ·  role {d["role"]}' if "role" in d else ""))
        name = self.field("Harmonised name used in the network", d["identity"])
        self.button("Correct as read", lambda: self.save(it, "confirm", {}), primary=True)
        if by_name:
            self.button("Use the name I typed", lambda: self.save(it, "harmonize", dict(variants=[d["std"]], identity=name.get())))
            self.button("Not a person, drop", lambda: self.save(it, "drop_name", dict(std=d["std"])))
        else:
            self.button("Use the name I typed", lambda: self.save(it, "set_identity", dict(seat=d["seat"], identity=name.get())))
            self.button("Not the advisor, drop", lambda: self.save(it, "drop", dict(seat=d["seat"])))

    def case_advisor_tie(self, it):
        self._name_case(it, by_name=False)

    def case_suspicious_name(self, it):
        self._name_case(it, by_name=True)

    def _add_case(self, it):
        d = it["data"]
        role = d.get("role", "Advisor")
        if it["check"] == "unparsed_cell":
            self.raw(f'Cell content ({role}, recorded for {d["focal"]})', d["raw"])
        else:
            self.raw("Degree", f'{d["focal"]}  ·  {d["degree"]}  ·  {d["date"]}')
            g = self.live()
            g = g[g["ek"] == d["ek"]][["role", "raw", "identity"]].rename(columns={"raw": "as_written", "identity": "current_name"})
            if len(g):
                self.tree(self.body, g, height=8)
        names = self.field("Name(s) to add, separated by semicolons", "")

        def add():
            got = [core.std_name(core.strip_titles(x)) for x in names.get().split(";") if core.norm(x)]
            if not got:
                messagebox.showwarning("Nothing to add", "Type at least one name first.")
                return
            self.save(it, "add_people", dict(ek=d["ek"], role=role, names=got, raw=d.get("raw", names.get()), row=d.get("row", -1)))
        self.button("Nothing to add", lambda: self.save(it, "confirm_none", {}), primary=True)
        self.button("Add the name(s) I typed", add)

    case_advisor_missing = _add_case
    case_unparsed_cell = _add_case

    def case_phd_institution(self, it):
        d = it["data"]
        self.raw("Degree", f'{d["focal"]}  ·  {d["degree"]}  ·  {d["date"]}  ·  register says: {d["current"] or "nothing"}')
        self.tree(self.body, self.events_of(it["subject"]), height=10, hide=("ek",))
        known = sorted(set(self.ev_a["Institution"].dropna()) - {"ВАК"})
        home = [k for k in known if self.home in k]
        inst = self.field("Awarding institution (choose or type)", d.get("suggest", ""), values=home + [k for k in known if k not in home], width=70)

        def set_inst():
            if not inst.get().strip():
                messagebox.showwarning("Nothing to save", "Choose or type an institution first.")
                return
            self.save(it, "set_institution", dict(ek=d["ek"], institution=inst.get()))
        self.button("Set institution", set_inst, primary=True)
        self.button("Could not establish, leave as is", lambda: self.save(it, "confirm_unknown", {}))

    def _events_case(self, it):
        person = it["data"]["person"]
        g = self.events_of(person)
        ttk.Label(self.body, text="Events on record. To correct one, select the row, change the fields below and press Apply, then save.",
                  style="Sub.TLabel", wraplength=1220).pack(anchor="w")
        tv = self.tree(self.body, g, height=9, select="browse", hide=("ek",))
        f = ttk.Frame(self.body)
        f.pack(fill="x", pady=4)
        vars_ = {}
        for c, w in (("Rank_or_Degree", 22), ("Institution", 48), ("Event_Date", 12)):
            ttk.Label(f, text=c.replace("_", " ")).pack(side="left")
            vars_[c] = tk.StringVar()
            ttk.Entry(f, textvariable=vars_[c], width=w).pack(side="left", padx=(4, 12))
        cols = list(tv["columns"])

        def on_select(_=None):
            if tv.selection():
                vals = tv.item(tv.selection()[0], "values")
                for c in vars_:
                    vars_[c].set(vals[cols.index(c)])
        tv.bind("<<TreeviewSelect>>", on_select)

        def edits():
            out = []
            for k in tv.get_children():
                vals = tv.item(k, "values")
                for c in vars_:
                    old = "" if pd.isna(g.at[int(k), c]) else str(g.at[int(k), c])
                    if vals[cols.index(c)] != old:
                        out.append(dict(ek=g.at[int(k), "ek"], field=c, old=old, new=vals[cols.index(c)]))
            return out

        def apply():
            if not tv.selection():
                return
            k = tv.selection()[0]
            vals = list(tv.item(k, "values"))
            for c in vars_:
                vals[cols.index(c)] = vars_[c].get().strip()
            tv.item(k, values=vals)
            self.status(f"{len(edits())} correction(s) not saved yet")
        ttk.Button(f, text="Apply to the selected row", command=apply).pack(side="left")
        ties = self.live()
        ties = ties[ties["i"] == person][["section", "rank", "date", "role", "raw", "identity"]].copy()
        ties["date"] = ties["date"].astype(str).str[:10]
        ttk.Label(self.body, text=f"Advisor and jury seats recorded for this person ({len(ties)})", style="Sub.TLabel").pack(anchor="w", pady=(6, 0))
        self.tree(self.body, ties.rename(columns={"raw": "as_written", "identity": "current_name"}), height=7)

        def verified():
            if edits():
                messagebox.showwarning("Unsaved corrections", "You changed a row. Use Save corrections, or reopen the case to discard the change.")
                return
            self.save(it, "verified", {})

        def save_edits():
            e = edits()
            if not e:
                messagebox.showwarning("Nothing to save", "No row was changed.")
                return
            self.save(it, "edit_events", dict(edits=e))
        self.button("Verified as recorded", verified, primary=True)
        self.button("Save corrections", save_edits)

    case_date_check = _events_case
    case_person_profile = _events_case


def launch(path=None, reviewer="", home="Софийски университет", threshold=0.90):
    """Open the audit window in this process. The call returns when the window is closed."""
    if IMPORT_ERROR is not None:
        log_error(IMPORT_ERROR)
        root = tk.Tk()
        root.withdraw()
        why = (f"nacid_audit_app.py must be in the same folder as this file.\n\nFolder: {HERE}"
               if "nacid_audit_app" in str(IMPORT_ERROR) else explain(IMPORT_ERROR))
        messagebox.showerror("NACID audit desk cannot start", why)
        root.destroy()
        return
    app = AuditWindow(path, reviewer, home, threshold)
    app.lift()
    app.attributes("-topmost", True)
    app.after(600, lambda: app.attributes("-topmost", False))
    app.focus_force()
    app.mainloop()


def open_window(path=None, reviewer=""):
    """Start the window as a separate program, so a notebook cell returns at once and the kernel stays free."""
    args = [sys.executable, str(Path(__file__).resolve())]
    if path:
        args.append(str(path))
    if reviewer:
        args += ["--reviewer", reviewer]
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
    return subprocess.Popen(args, cwd=str(Path.cwd()), creationflags=flags)


if __name__ == "__main__":
    argv = sys.argv[1:]
    who = ""
    if "--reviewer" in argv:
        k = argv.index("--reviewer")
        who = argv[k + 1] if k + 1 < len(argv) else ""
        argv = argv[:k] + argv[k + 2:]
    try:
        launch(argv[0] if argv else None, reviewer=who)
    except Exception as exc:
        log_error(exc)
        raise
