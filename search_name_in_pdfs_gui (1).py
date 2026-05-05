"""
Hindi PDF Name Search Tool — GUI Version (Multi-Upload, 150+ PDF optimised)
----------------------------------------------------------------------------
• Select any number of individual PDF files OR an entire folder (recursive).
• Parallel PDF processing via ThreadPoolExecutor — fast even for 500+ files.
• Virtual Listbox so the UI stays smooth with thousands of entries.
• Shows file name, page number, and line number for every match.

Requirements:
    pip install pypdf

Run:
    python search_name_in_pdfs_gui.py
"""

import os
import re
import sys
import threading
import queue
import unicodedata
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from datetime import datetime
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, scrolledtext

try:
    from pypdf import PdfReader
except ImportError:
    import subprocess
    subprocess.check_call([sys.executable, "-m", "pip", "install", "pypdf"])
    from pypdf import PdfReader


# ─── Colours & Fonts ──────────────────────────────────────────────────────────
BG       = "#1B1F2E"
PANEL    = "#252A3A"
ACCENT   = "#F4A261"
ACCENT2  = "#E76F51"
TEXT     = "#E8EAF0"
MUTED    = "#8A8FA8"
SUCCESS  = "#52D9A4"
DANGER   = "#FF6B6B"
ENTRY_BG = "#2E3450"
BORDER   = "#3A4060"
SEL_BG   = "#3A4A6A"

FONT_HEAD = ("Georgia", 17, "bold")
FONT_SUB  = ("Georgia", 10, "italic")
FONT_BODY = ("Consolas", 10)
FONT_BTN  = ("Trebuchet MS", 10, "bold")
FONT_LBL  = ("Trebuchet MS", 9)
FONT_TAG  = ("Trebuchet MS", 9, "bold")
FONT_LIST = ("Consolas", 9)

# ─── Parallel worker count ────────────────────────────────────────────────────
# Use up to 8 threads or the CPU count, whichever is smaller.
MAX_WORKERS = min(8, (os.cpu_count() or 2))


# ─── Core search logic ────────────────────────────────────────────────────────

def extract_pages(pdf_path):
    try:
        reader = PdfReader(str(pdf_path))
        pages = [(i + 1, page.extract_text() or "") for i, page in enumerate(reader.pages)]
        return pages, len(reader.pages), None
    except Exception as e:
        return [], 0, str(e)


def find_matches_in_page(page_text, page_number, pattern):
    hits = []
    for line_num, line in enumerate(page_text.split("\n"), 1):
        if pattern.search(line):
            snippet = line.strip() or "(empty line)"
            hits.append({"page": page_number, "line": line_num, "snippet": snippet})
    return hits


def _process_one_pdf(pdf_path, patterns):
    """
    Worker function — runs in a thread-pool thread.
    Returns (pdf_path, per_name_hits, total_pages, error_or_None).
    """
    pages, total_pages, error = extract_pages(pdf_path)
    if error:
        return pdf_path, {}, 0, error

    per_name = {}
    for name, pattern in patterns.items():
        hits = []
        for page_num, page_text in pages:
            hits.extend(find_matches_in_page(page_text, page_num, pattern))
        if hits:
            per_name[name] = hits

    return pdf_path, per_name, total_pages, None


def search_pdfs(pdf_paths, search_names, log_cb, progress_cb, done_cb):
    """
    pdf_paths   : list of Path objects
    log_cb      : fn(msg, tag)
    progress_cb : fn(current, total)
    done_cb     : fn(results | None)
    """
    if not pdf_paths:
        log_cb("No PDF files selected.\n", "warn")
        done_cb(None)
        return

    patterns = {}
    for name in search_names:
        name = name.strip()
        if name:
            try:
                patterns[name] = re.compile(re.escape(name), re.IGNORECASE)
            except re.error:
                log_cb(f"  Skipping invalid name: {name}\n", "warn")

    if not patterns:
        log_cb("No valid names to search.\n", "danger")
        done_cb(None)
        return

    results     = {name: [] for name in patterns}
    error_files = []
    total       = len(pdf_paths)
    completed   = 0

    log_cb(f"\n🔍  Names   : {' | '.join(patterns)}\n", "info")
    log_cb(f"📄  PDFs    : {total}\n", "info")
    log_cb(f"⚡  Threads : {MAX_WORKERS}\n", "info")
    log_cb("─" * 62 + "\n", "muted")

    # ── Parallel scan ─────────────────────────────────────────────────────────
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        future_map = {
            pool.submit(_process_one_pdf, p, patterns): p
            for p in pdf_paths
        }

        for future in as_completed(future_map):
            pdf_path = future_map[future]
            completed += 1
            progress_cb(completed, total)

            try:
                _, per_name_hits, total_pages, error = future.result()
            except Exception as e:
                error_files.append((pdf_path.name, str(e)))
                log_cb(f"  [{completed:>3}/{total}]  ERROR  {pdf_path.name[:50]}\n", "warn")
                continue

            if error:
                error_files.append((pdf_path.name, error))
                log_cb(f"  [{completed:>3}/{total}]  UNREADABLE  {pdf_path.name[:46]}\n", "warn")
                continue

            log_cb(f"  [{completed:>3}/{total}]  {pdf_path.name[:58]}\n", "muted")

            for name, hits in per_name_hits.items():
                results[name].append({
                    "file":        pdf_path.name,
                    "path":        str(pdf_path),
                    "total_pages": total_pages,
                    "match_count": len(hits),
                    "hits":        hits,
                })

    # ── Summary ───────────────────────────────────────────────────────────────
    log_cb("\n" + "=" * 62 + "\n", "muted")
    log_cb("  RESULTS\n", "head")
    log_cb("=" * 62 + "\n", "muted")

    found_names = [n for n in patterns if results[n]]
    not_found   = [n for n in patterns if not results[n]]

    for name in patterns:
        found = results[name]
        log_cb(f'\n  Name: "{name}"\n', "name")
        if found:
            for item in found:
                log_cb(f"    OK  FILE : {item['file']}\n", "success")
                log_cb(f"        Matches : {item['match_count']}  |  Pages : {item['total_pages']}\n", "info")
                for hit in item["hits"]:
                    log_cb(
                        f"        Page {hit['page']:>4}  |  Line {hit['line']:>4}  |  {hit['snippet'][:78]}\n",
                        "match"
                    )
        else:
            log_cb("    ✗  NOT FOUND\n", "danger")

    if error_files:
        log_cb(f"\n  !  Unreadable files : {len(error_files)}\n", "warn")
        for fname, err in error_files:
            log_cb(f"    - {fname}: {err}\n", "warn")

    log_cb("\n" + "=" * 62 + "\n", "muted")

    # ── Save results ──────────────────────────────────────────────────────────
    out_dir     = pdf_paths[0].parent
    output_file = out_dir / f"search_results_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt"
    _save_results(output_file, list(patterns), results, error_files,
                  total, found_names, not_found)
    log_cb(f"\n  Results saved to:\n     {output_file}\n", "success")

    done_cb(results)


def _save_results(output_path, search_names, results, error_files,
                  total, found_names, not_found_names):
    with open(output_path, "w", encoding="utf-8") as f:
        f.write("Hindi PDF Name Search Results\n" + "=" * 60 + "\n")
        f.write(f"Date          : {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
        f.write(f"Names searched: {' | '.join(search_names)}\n")
        f.write(f"Total PDFs    : {total}\n\n")

        f.write("FOUND NAMES ALERT\n" + "*" * 60 + "\n")
        if found_names:
            for name in found_names:
                for item in results[name]:
                    f.write(f'  >> "{name}"\n')
                    f.write(f"     File    : {item['file']}\n")
                    f.write(f"     Matches : {item['match_count']}\n")
                    for hit in item["hits"]:
                        f.write(f"     -> Page {hit['page']}, Line {hit['line']}  |  {hit['snippet']}\n")
                    f.write("\n")
        else:
            f.write("NONE of the searched names were found.\n\n")
        if not_found_names:
            f.write("NOT found:\n")
            for n in not_found_names:
                f.write(f"  ✗  {n}\n")

        f.write("\nDETAILED RESULTS\n" + "=" * 60 + "\n")
        for name in search_names:
            found = results.get(name, [])
            f.write(f'\nName: "{name}"\n' + "-" * 50 + "\n")
            if found:
                for item in found:
                    f.write(f"  File    : {item['file']}\n")
                    f.write(f"  Matches : {item['match_count']}  |  Pages: {item['total_pages']}\n")
                    for hit in item["hits"]:
                        f.write(f"  Page {hit['page']:>4}  |  Line {hit['line']:>4}  |  {hit['snippet']}\n")
                    f.write("\n")
            else:
                f.write("NOT FOUND.\n\n")

        if error_files:
            f.write("\nUNREADABLE FILES:\n")
            for fname, err in error_files:
                f.write(f"{fname}: {err}\n")


# ─── Virtual Listbox (handles thousands of entries without lag) ───────────────

class VirtualListbox(tk.Frame):
    """
    A lightweight virtual listbox backed by a Canvas + Scrollbar.
    Only renders the rows currently visible, so 1 000+ entries stay snappy.
    Supports 'extended' multi-select (click, Shift-click, Ctrl-click).
    """
    ROW_H = 18

    def __init__(self, master, font=FONT_LIST, **kw):
        super().__init__(master, bg=BORDER, bd=1)
        self._items    = []          # list[str]
        self._selected = set()       # set of indices
        self._anchor   = None        # for shift-click range
        self._font_obj = tk.font.Font(font=font) if isinstance(font, tuple) else font

        self._canvas = tk.Canvas(self, bg=ENTRY_BG, highlightthickness=0,
                                 relief="flat", **kw)
        self._sb = tk.Scrollbar(self, orient="vertical",
                                command=self._canvas.yview,
                                bg=PANEL, troughcolor=PANEL, relief="flat")
        self._canvas.configure(yscrollcommand=self._sb.set)
        self._sb.pack(side="right", fill="y")
        self._canvas.pack(side="left", fill="both", expand=True)

        self._canvas.bind("<Configure>",     self._on_resize)
        self._canvas.bind("<ButtonPress-1>", self._on_click)
        self._canvas.bind("<MouseWheel>",    self._on_scroll)
        self._canvas.bind("<Button-4>",      self._on_scroll)
        self._canvas.bind("<Button-5>",      self._on_scroll)

    # ── Public API ────────────────────────────────────────────────────────────

    def set_items(self, items):
        """Replace entire contents."""
        self._items    = list(items)
        self._selected.clear()
        self._anchor = None
        self._redraw()

    def get_count(self):
        return len(self._items)

    def curselection(self):
        return sorted(self._selected)

    def delete_indices(self, indices):
        """Remove items at the given indices (list of ints)."""
        keep = [i for i in range(len(self._items)) if i not in set(indices)]
        self._items    = [self._items[i] for i in keep]
        self._selected = {
            keep.index(i) for i in keep if i in self._selected
        }
        self._redraw()

    # ── Internals ─────────────────────────────────────────────────────────────

    def _total_height(self):
        return len(self._items) * self.ROW_H

    def _redraw(self):
        c = self._canvas
        c.delete("all")
        th = max(self._total_height(), c.winfo_height())
        c.configure(scrollregion=(0, 0, c.winfo_width(), th))
        w   = c.winfo_width() or 300
        y0  = int(c.yview()[0] * th)
        y1  = int(c.yview()[1] * th)
        first = max(0, y0 // self.ROW_H)
        last  = min(len(self._items), y1 // self.ROW_H + 2)
        for i in range(first, last):
            y    = i * self.ROW_H
            fill = SEL_BG if i in self._selected else ENTRY_BG
            c.create_rectangle(0, y, w, y + self.ROW_H,
                               fill=fill, outline="", tags=f"r{i}")
            c.create_text(4, y + self.ROW_H // 2,
                          anchor="w", text=self._items[i],
                          fill=TEXT if i in self._selected else MUTED,
                          font=FONT_LIST, tags=f"t{i}")

    def _on_resize(self, _event):
        self._redraw()

    def _on_click(self, event):
        th    = self._total_height()
        yview = self._canvas.yview()[0]
        abs_y = event.y + yview * th
        idx   = int(abs_y // self.ROW_H)
        if idx >= len(self._items):
            return
        ctrl  = (event.state & 0x0004) != 0
        shift = (event.state & 0x0001) != 0
        if shift and self._anchor is not None:
            lo, hi = sorted([self._anchor, idx])
            self._selected = set(range(lo, hi + 1))
        elif ctrl:
            if idx in self._selected:
                self._selected.discard(idx)
            else:
                self._selected.add(idx)
            self._anchor = idx
        else:
            self._selected = {idx}
            self._anchor   = idx
        self._redraw()

    def _on_scroll(self, event):
        if event.num == 4 or event.delta > 0:
            self._canvas.yview_scroll(-1, "units")
        else:
            self._canvas.yview_scroll(1, "units")
        self._redraw()


# ─── GUI ──────────────────────────────────────────────────────────────────────

# Make tk.font available even before App() is created
import tkinter.font  # noqa: E402


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Hindi PDF Name Search")
        self.geometry("1100x740")
        self.minsize(860, 580)
        self.configure(bg=BG)
        self._running   = False
        self._pdf_paths = []        # list[Path]
        self._build_ui()

    def _build_ui(self):
        # Header
        hdr = tk.Frame(self, bg=BG, pady=12)
        hdr.pack(fill="x", padx=22)
        tk.Label(hdr, text="Hindi PDF Search", font=FONT_HEAD,
                 bg=BG, fg=ACCENT).pack(side="left")
        tk.Label(hdr, text="  — file  page  line  (parallel engine)",
                 font=FONT_SUB, bg=BG, fg=MUTED).pack(side="left", padx=4)

        # ── Left panel ──────────────────────────────────────────────────────
        left = tk.Frame(self, bg=PANEL, padx=16, pady=16, bd=0,
                        highlightbackground=BORDER, highlightthickness=1)
        left.pack(side="left", fill="y", padx=(12, 0), pady=(0, 12))
        left.pack_propagate(False)
        left.configure(width=330)

        # Section: File Selection
        self._section(left, "Add PDF Files")

        btn_row = tk.Frame(left, bg=PANEL)
        btn_row.pack(fill="x", pady=(0, 5))
        self._btn(btn_row, "Select Files", self._add_files)\
            .pack(side="left", fill="x", expand=True, padx=(0, 4))
        self._btn(btn_row, "Add Folder", self._add_folder)\
            .pack(side="left", fill="x", expand=True)

        self.file_count_var = tk.StringVar(value="0 files selected")
        tk.Label(left, textvariable=self.file_count_var, bg=PANEL, fg=ACCENT,
                 font=FONT_TAG).pack(anchor="w", pady=(0, 3))

        # Virtual file listbox (handles 500+ names without UI lag)
        self.file_listbox = VirtualListbox(left, height=8)
        self.file_listbox.pack(fill="x")

        # Remove buttons
        rem = tk.Frame(left, bg=PANEL)
        rem.pack(fill="x", pady=(4, 0))
        self._btn(rem, "Remove Selected", self._remove_selected,
                  bg="#3A2A2A", fg=DANGER)\
            .pack(side="left", fill="x", expand=True, padx=(0, 4))
        self._btn(rem, "Clear All", self._clear_files)\
            .pack(side="left", fill="x", expand=True)

        tk.Frame(left, bg=BORDER, height=1).pack(fill="x", pady=10)

        # Section: Names
        self._section(left, "Names to Search")
        tk.Label(left, text="One name per line  (Hindi or English)",
                 bg=PANEL, fg=MUTED, font=FONT_LBL).pack(anchor="w")

        self.names_box = tk.Text(
            left, height=8, bg=ENTRY_BG, fg=TEXT,
            insertbackground=TEXT, relief="flat",
            font=("Noto Sans Devanagari", 11)
            if self._has_devanagari_font() else FONT_BODY,
            bd=6, wrap="word"
        )
        self.names_box.pack(fill="x", pady=(4, 0))
        self.names_box.insert("1.0", "पांडे\nनीति\nनीति पांडे\nयतिन\nशुभी\n")

        tk.Frame(left, bg=BORDER, height=1).pack(fill="x", pady=10)

        # Threads info label
        tk.Label(left, text=f"Parallel threads: {MAX_WORKERS}  (auto-detected)",
                 bg=PANEL, fg=MUTED, font=FONT_LBL).pack(anchor="w", pady=(0, 6))

        # Action buttons
        self.run_btn = self._btn(left, "▶  Start Search", self._start_search,
                                  bg=ACCENT, fg="#1B1F2E")
        self.run_btn.pack(fill="x", pady=(0, 5))
        self._btn(left, "Clear Output", self._clear_output).pack(fill="x")

        self.status_var = tk.StringVar(value="Ready")
        tk.Label(left, textvariable=self.status_var, bg=PANEL, fg=MUTED,
                 font=FONT_LBL, wraplength=290, justify="left")\
            .pack(anchor="w", pady=(10, 0))

        # ── Right panel (log) ────────────────────────────────────────────────
        right = tk.Frame(self, bg=BG)
        right.pack(side="left", fill="both", expand=True,
                   padx=12, pady=(0, 12))

        tk.Label(right, text="Output Log", bg=BG, fg=MUTED,
                 font=FONT_LBL).pack(anchor="w", padx=2, pady=(0, 2))

        # Progress widgets (hidden until search starts)
        style = ttk.Style()
        style.theme_use("clam")
        style.configure("Det.Horizontal.TProgressbar",
                         troughcolor=ENTRY_BG, background=ACCENT,
                         thickness=6, bordercolor=BG,
                         lightcolor=ACCENT, darkcolor=ACCENT)
        self.progress       = ttk.Progressbar(right,
                                               style="Det.Horizontal.TProgressbar",
                                               mode="determinate", maximum=100)
        self.progress_label = tk.Label(right, text="", bg=BG, fg=MUTED,
                                        font=FONT_LBL)

        self.log = scrolledtext.ScrolledText(
            right, bg=PANEL, fg=TEXT, insertbackground=TEXT,
            relief="flat", font=FONT_BODY, bd=0,
            highlightbackground=BORDER, highlightthickness=1,
            state="disabled", wrap="word"
        )
        self.log.pack(fill="both", expand=True)

        self.log.tag_config("head",    foreground=ACCENT,  font=(FONT_BODY[0], 10, "bold"))
        self.log.tag_config("name",    foreground=ACCENT2, font=(FONT_BODY[0], 10, "bold"))
        self.log.tag_config("success", foreground=SUCCESS)
        self.log.tag_config("match",   foreground="#A8D8EA")
        self.log.tag_config("info",    foreground=TEXT)
        self.log.tag_config("muted",   foreground=MUTED)
        self.log.tag_config("warn",    foreground="#FFD166")
        self.log.tag_config("danger",  foreground=DANGER)

    # ── Helpers ──────────────────────────────────────────────────────────────

    def _section(self, parent, label):
        tk.Label(parent, text=label, bg=PANEL, fg=ACCENT,
                 font=FONT_TAG).pack(anchor="w", pady=(0, 4))

    def _btn(self, parent, text, cmd, bg=ENTRY_BG, fg=TEXT):
        return tk.Button(parent, text=text, command=cmd,
                         bg=bg, fg=fg, activebackground=ACCENT2,
                         activeforeground="#1B1F2E", relief="flat",
                         font=FONT_BTN, bd=0, padx=10, pady=7,
                         cursor="hand2")

    def _has_devanagari_font(self):
        try:
            return "Noto Sans Devanagari" in tkinter.font.families()
        except Exception:
            return False

    def _refresh_file_list(self):
        """Push the current path list to the virtual listbox."""
        names = [p.name for p in self._pdf_paths]
        self.file_listbox.set_items(names)
        n = len(self._pdf_paths)
        self.file_count_var.set(f"{n} file{'s' if n != 1 else ''} selected")

    # ── File management ──────────────────────────────────────────────────────

    def _add_files(self):
        """
        Open a multi-file dialog.
        Use Ctrl+A to select all, Ctrl/Shift+Click for range selection.
        No upper limit — 500+ files work fine.
        """
        files = filedialog.askopenfilenames(
            title="Select PDF files  (Ctrl+A = select all,  Ctrl/Shift+Click = multi-select)",
            filetypes=[("PDF files", "*.pdf"), ("All files", "*.*")]
        )
        if not files:
            return
        existing = set(self._pdf_paths)
        added = 0
        for f in files:
            p = Path(f)
            if p not in existing:
                self._pdf_paths.append(p)
                existing.add(p)
                added += 1
        self._pdf_paths.sort(key=lambda p: p.name.lower())
        self._refresh_file_list()
        if added:
            self.status_var.set(f"Added {added} file(s). Total: {len(self._pdf_paths)}")

    def _add_folder(self):
        """
        Recursively add all PDFs inside a chosen folder.
        Scanning is done in a background thread so the UI stays responsive
        even when a folder contains thousands of files.
        """
        folder = filedialog.askdirectory(title="Select folder containing PDFs")
        if not folder:
            return

        # Show a small loading dialog while we scan
        dlg = tk.Toplevel(self)
        dlg.title("Scanning folder…")
        dlg.geometry("360x90")
        dlg.resizable(False, False)
        dlg.configure(bg=PANEL)
        dlg.grab_set()
        scan_lbl = tk.Label(dlg, text=f"Scanning:\n{folder}",
                            bg=PANEL, fg=TEXT, font=FONT_LBL,
                            wraplength=340, justify="center")
        scan_lbl.pack(expand=True, pady=12)

        def _scan():
            new_paths = sorted(Path(folder).glob("**/*.pdf"),
                               key=lambda p: p.name.lower())
            self.after(0, lambda: _finish(new_paths))

        def _finish(new_paths):
            dlg.destroy()
            if not new_paths:
                messagebox.showinfo("No PDFs", f"No PDF files found in:\n{folder}")
                return
            existing = set(self._pdf_paths)
            added = 0
            for p in new_paths:
                if p not in existing:
                    self._pdf_paths.append(p)
                    existing.add(p)
                    added += 1
            self._pdf_paths.sort(key=lambda p: p.name.lower())
            self._refresh_file_list()
            messagebox.showinfo(
                "Folder Added",
                f"Added {added} PDF(s) from folder.\nTotal: {len(self._pdf_paths)}"
            )

        threading.Thread(target=_scan, daemon=True).start()

    def _remove_selected(self):
        selected = self.file_listbox.curselection()
        if not selected:
            return
        for idx in reversed(selected):
            del self._pdf_paths[idx]
        self._refresh_file_list()

    def _clear_files(self):
        self._pdf_paths.clear()
        self._refresh_file_list()
        self.status_var.set("File list cleared.")

    # ── Output log ───────────────────────────────────────────────────────────

    def _clear_output(self):
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")

    def _log(self, msg, tag="info"):
        def _do():
            self.log.configure(state="normal")
            self.log.insert("end", msg, tag)
            self.log.see("end")
            self.log.configure(state="disabled")
        self.after(0, _do)

    def _update_progress(self, current, total):
        def _do():
            pct = int(current / total * 100) if total else 0
            self.progress["value"] = pct
            self.progress_label.configure(
                text=f"Processing {current} / {total} files  ({pct}%)"
            )
        self.after(0, _do)

    # ── Search ───────────────────────────────────────────────────────────────

    def _start_search(self):
        if self._running:
            return
        if not self._pdf_paths:
            messagebox.showwarning("No files", "Please add PDF files first.")
            return
        names_raw = self.names_box.get("1.0", "end").strip()
        names = [n.strip() for n in names_raw.splitlines() if n.strip()]
        if not names:
            messagebox.showwarning("No names", "Please enter at least one name.")
            return

        self._running = True
        self.run_btn.configure(state="disabled", text="Searching…")
        self.status_var.set(f"Searching {len(self._pdf_paths)} file(s) …")
        self._clear_output()

        # Show progress bar above the log
        self.progress["value"] = 0
        self.progress.pack(fill="x", padx=0, pady=(0, 2), before=self.log)
        self.progress_label.pack(anchor="w", padx=2, before=self.log)

        pdf_snapshot = list(self._pdf_paths)

        threading.Thread(
            target=search_pdfs,
            args=(pdf_snapshot, names, self._log,
                  self._update_progress, self._on_done),
            daemon=True
        ).start()

    def _on_done(self, results):
        def _do():
            self._running = False
            self.progress["value"] = 100
            self.after(1000, lambda: (
                self.progress.pack_forget(),
                self.progress_label.pack_forget()
            ))
            self.run_btn.configure(state="normal", text="▶  Start Search")
            if results is None:
                self.status_var.set("Search failed or no PDFs found.")
            else:
                found = sum(1 for r in results.values() if r)
                total = len(results)
                self.status_var.set(f"Done — {found}/{total} name(s) found.")
        self.after(0, _do)

# ─── Entry point ─────────────────────────────────────────────────────────────

if __name__ == "__main__":
    app = App()
    app.mainloop()