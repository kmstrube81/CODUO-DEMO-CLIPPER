"""The window: open a demo, choose clips, record them."""
import os
import queue
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from . import config, stop
from .dropfiles import accept_drops
from .errors import CaptureError, ConfigError, CutError, DemoError, GameError
from .events import END, KILL, START, moment_events
from .game import desktop_size, fit_size
from .install import find_game
from .session import Session
from .settings import Settings

ERRORS = CaptureError, ConfigError, CutError, DemoError, GameError
PRESET_NAMES = {"discord": "Discord", "instagram": "Instagram, blurred background",
                "instagram-crop": "Instagram, cropped with kill feed"}
TICKED, UNTICKED = "\u2611", "\u2610"


def clock(seconds):
    return f"{int(seconds) // 60}:{int(seconds) % 60:02}"


def clean(text):
    """Player names can hold characters that upset a list."""
    return "".join(c if c.isprintable() else "?" for c in text)


def find_demos(game):
    """The newest demos in the game's folders."""
    found = []
    for pattern in ("*/demos/*.dm_3", "mods/*/demos/*.dm_3"):
        for path in game.glob(pattern):
            try:
                found.append((path.stat().st_mtime, path))
            except OSError:
                pass
    return [path for _, path in sorted(found, reverse=True)[:200]]


def picture_sizes(desktop):
    """Sizes offered, best for this desktop first."""
    best = fit_size(desktop)
    sizes = [best]
    for shape in ((4, 3), (16, 9)):
        for height in (1080, 960, 864, 768, 720, 600, 576, 480):
            width = height * shape[0] // shape[1] // 2 * 2
            if width <= desktop[0] and height <= desktop[1] and (width, height) not in sizes:
                sizes.append((width, height))
        width = desktop[0] // 16 * 16           # the widest that fits, whatever its height
        height = width * shape[1] // shape[0] // 2 * 2
        if height <= min(desktop[1], 1080) and (width, height) not in sizes:
            sizes.append((width, height))
    return [best] + sorted(sizes[1:], reverse=True)


def size_label(size):
    shape = "16:9" if size[0] * 3 > size[1] * 4 * 1.1 else "4:3"
    return f"{size[0]}x{size[1]} ({shape})"


class App:
    def __init__(self, root):
        self.root, self.settings = root, Settings.load()
        self.session = self.worker = None
        self.ticked, self.manual, self.marks = set(), [], {}
        self.marked_moment = None               # the ticked moment the marks were last set for
        self.original = None                    # the moment the marks still come from
        self.messages, self.dropped = queue.Queue(), []
        self.closing = False
        root.title("UO Demo Clipper")
        root.minsize(820, 560)
        root.protocol("WM_DELETE_WINDOW", self.close)
        self._build()
        self._refresh_demos()
        accept_drops(root, self.dropped)
        self._poll()

    # Layout

    def _build(self):
        outer = ttk.Frame(self.root, padding=10)
        outer.pack(fill="both", expand=True)
        top = ttk.Frame(outer)
        top.pack(fill="x")
        ttk.Label(top, text="Demo:").pack(side="left")
        self.demo_box = ttk.Combobox(top, state="readonly")
        self.demo_box.pack(side="left", fill="x", expand=True, padx=6)
        self.demo_box.bind("<<ComboboxSelected>>", lambda e: self._demo_chosen())
        self.browse = ttk.Button(top, text="Browse...", command=self._browse)
        self.browse.pack(side="left")
        ttk.Button(top, text="Settings...", command=self._settings).pack(side="left", padx=(6, 0))
        row = ttk.Frame(outer)
        row.pack(fill="x", pady=(6, 0))
        ttk.Label(row, text="Output folder:").pack(side="left")
        self.output = tk.StringVar(value=self.settings.output)
        self.output_box = ttk.Entry(row, textvariable=self.output)
        self.output_box.pack(side="left", fill="x", expand=True, padx=6)
        self.output_browse = ttk.Button(row, text="Browse...", command=self._choose_output)
        self.output_browse.pack(side="left")
        ttk.Button(row, text="Open", command=self._open_folder).pack(side="left", padx=(6, 0))
        self.about = ttk.Label(outer, text="Pick a demo above, or drop one on this window.")
        self.about.pack(anchor="w", pady=(6, 4))

        self.bottom = ttk.Frame(outer)          # packed first so it is never squeezed out
        self.bottom.pack(side="bottom", fill="x")
        self.tabs = ttk.Notebook(outer)
        self.tabs.pack(fill="both", expand=True)
        self._build_moments()
        self._build_manual()
        self._build_bottom()
        self.tabs.bind("<<NotebookTabChanged>>", lambda e: self._tab_changed())

    def _list(self, parent, columns, **options):
        frame = ttk.Frame(parent)
        tree = ttk.Treeview(frame, columns=[c[0] for c in columns], **options)
        for key, title, width, stretch in columns:
            tree.heading(key, text=title, anchor="w")
            tree.column(key, width=width, minwidth=30, stretch=stretch, anchor="w")
        bar = ttk.Scrollbar(frame, command=tree.yview)
        tree.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        tree.pack(side="left", fill="both", expand=True)
        return frame, tree

    def _build_moments(self):
        tab = ttk.Frame(self.tabs, padding=6)
        self.tabs.add(tab, text="Best moments")
        row = ttk.Frame(tab)
        row.pack(fill="x", pady=(0, 6))
        ttk.Label(row, text="Player:").pack(side="left")
        self.player = tk.StringVar()
        ttk.Entry(row, textvariable=self.player, width=22).pack(side="left", padx=6)
        self.player.trace_add("write", lambda *a: self._fill_moments())
        self.only_mine, self.off_screen = tk.BooleanVar(), tk.BooleanVar()
        ttk.Checkbutton(row, text="Only the recording player", variable=self.only_mine,
                        command=self._fill_moments).pack(side="left", padx=6)
        ttk.Checkbutton(row, text="Include kills nobody was watching", variable=self.off_screen,
                        command=self._fill_moments).pack(side="left", padx=6)
        frame, self.moment_list = self._list(tab, [
            ("tick", "", 32, False), ("number", "#", 36, False), ("score", "Score", 48, False),
            ("map", "Map", 110, False), ("time", "Time", 92, False), ("round", "Round", 48, False),
            ("player", "Player", 150, False), ("why", "What happened", 260, True),
            ("view", "View", 80, False)], show="headings", selectmode="browse")
        frame.pack(fill="both", expand=True)
        self.moment_list.bind("<ButtonRelease-1>", self._clicked)
        self.moment_list.bind("<space>", lambda e: self._toggle(self.moment_list.focus()))

    def _build_manual(self):
        tab = ttk.Frame(self.tabs, padding=6)
        self.tabs.add(tab, text="Manual")
        ttk.Label(tab, text="Choose a line and set it as the start, then another as the end. "
                            "Round starts and ends are exact; a kill gets a few seconds before "
                            "or after.", wraplength=760).pack(anchor="w", pady=(0, 6))
        frame, self.event_list = self._list(tab, [
            ("mark", "", 60, False), ("time", "Time", 60, False), ("text", "Event", 420, True),
            ("view", "View", 90, False)], show="tree headings", selectmode="browse")
        self.event_list.column("#0", width=190, stretch=False)
        self.event_list.heading("#0", text="Round", anchor="w")
        self.event_list.tag_configure("marked", background="#cfe8ff", foreground="#000000")
        frame.pack(fill="both", expand=True)
        row = ttk.Frame(tab)
        row.pack(fill="x", pady=6)
        ttk.Button(row, text="Set as start", command=lambda: self._mark(START)).pack(side="left")
        ttk.Button(row, text="Set as end", command=lambda: self._mark(END)).pack(
            side="left", padx=6)
        self.add_button = ttk.Button(row, text="Add clip", command=self._add, state="disabled")
        self.add_button.pack(side="left")
        self.range_text = ttk.Label(row, text="")
        self.range_text.pack(side="left", padx=10)
        row = ttk.Frame(tab)
        row.pack(fill="x")
        self.clip_list = tk.Listbox(row, height=3, activestyle="none")
        self.clip_list.pack(side="left", fill="x", expand=True)
        ttk.Button(row, text="Remove clip", command=self._remove).pack(side="left", padx=(6, 0))

    def _build_bottom(self):
        row = ttk.Frame(self.bottom)
        row.pack(fill="x", pady=(8, 4))
        ttk.Label(row, text="Make:").pack(side="left")
        # Always made: the other versions come from it.
        self.original = tk.BooleanVar(value=True)
        ttk.Checkbutton(row, text="Full Quality Original", variable=self.original,
                        state="disabled").pack(side="left", padx=6)
        self.preset_vars = {}
        for name, label in PRESET_NAMES.items():
            var = self.preset_vars[name] = tk.BooleanVar(value=name in self.settings.presets)
            ttk.Checkbutton(row, text=label, variable=var).pack(side="left", padx=6)
        row = ttk.Frame(self.bottom)
        row.pack(fill="x", pady=4)
        ttk.Label(row, text="Picture:").pack(side="left")
        self.sizes = {size_label(s): s for s in picture_sizes(desktop_size())}
        self.size = tk.StringVar(value=self.settings.size if self.settings.size in self.sizes
                                 else next(iter(self.sizes)))
        ttk.Combobox(row, textvariable=self.size, values=list(self.sizes), state="readonly",
                     width=17).pack(side="left", padx=6)
        row = ttk.Frame(self.bottom)
        row.pack(fill="x", pady=4)
        self.record_button = ttk.Button(row, text="Record", command=self._record,
                                        state="disabled")
        self.record_button.pack(side="left")
        self.preview_button = ttk.Button(row, text="Preview", command=self._preview,
                                         state="disabled")
        self.preview_button.pack(side="left", padx=(6, 0))
        self.cancel_button = ttk.Button(row, text="Cancel", command=self._cancel,
                                        state="disabled")
        self.cancel_button.pack(side="left", padx=6)
        self.bar = ttk.Progressbar(row)
        self.bar.pack(side="left", fill="x", expand=True, padx=(6, 0))
        self.log = tk.Text(self.bottom, height=6, state="disabled", wrap="word",
                           font="TkDefaultFont")
        self.log.pack(fill="x", pady=(4, 0))

    # Opening demos

    def _refresh_demos(self):
        try:
            self.demos = {f"{p.parent.parent.name} / {p.name}": p
                          for p in find_demos(find_game(self.settings.game or None))}
        except GameError as e:
            self.demos = {}
            self._say(f"{e}. You can choose the game folder in Settings.")
        self.demo_box["values"] = list(self.demos)

    def _demo_chosen(self):
        self.demo_box.selection_clear()
        self.open(self.demos[self.demo_box.get()])

    def _browse(self):
        path = filedialog.askopenfilename(parent=self.root, title="Open a demo", filetypes=[
            ("United Offensive demos", "*.dm_3"), ("All files", "*.*")])
        if path:
            self.demo_box.set("")
            self.open(path)

    def open(self, path):
        if self.worker:
            self._say("Wait for the current job to finish first.")
            return
        self.session, self.manual, self.marks, self.marked_moment = None, [], {}, None
        self.original = None
        self.ticked.clear()
        self._fill()
        self.about["text"] = f"Reading {Path(path).name}..."
        self.bar.configure(mode="indeterminate")
        self.bar.start(15)

        def work():
            settings = config.load(config.FILENAME if os.path.exists(config.FILENAME) else None)
            return Session(path, settings)
        self._start(work, self._opened)

    def _opened(self, session, error):
        self.bar.stop()
        self.bar.configure(mode="determinate", value=0)
        if error:
            self.about["text"] = "Pick a demo above, or drop one on this window."
            messagebox.showerror("Cannot open this demo", clean(str(error)), parent=self.root)
            return
        self.session = session
        maps = ", ".join(f"{clean(s.map)} ({clock(s.seconds)})" for s in session.sections)
        self.about["text"] = f"{session.path.name}: {maps}"
        if session.truncated:
            self._say("The recording ends abruptly, but everything before that is usable.")
        if session.report.warmup_rounds:
            self._say(f"Best moments leaves out {session.report.warmup_rounds} warm-up round(s). "
                      "They are in the Manual tab.")
        for number, gametype in session.report.unsupported:
            self._say(f"Best moments only understands Search and Destroy, not map {number} "
                      f"({clean(gametype)}). Use the Manual tab.")
        self._fill()

    # Lists

    def _fill(self):
        self._fill_moments()
        self._fill_events()
        self._fill_clips()

    def _fill_moments(self):
        tree = self.moment_list
        tree.delete(*tree.get_children())
        for m in self.session.moments if self.session else ():
            if (m.on_screen or self.off_screen.get()) and (
                    m.recorder or not self.only_mine.get()) and (
                    self.player.get().lower() in m.player.lower()):
                view = ("killcam" if m.killcam else "live") if m.on_screen else "off screen"
                tree.insert("", "end", iid=str(m.number), values=(
                    TICKED if m.number in self.ticked else UNTICKED, m.number, round(m.score),
                    clean(m.map_name), f"{clock(m.start)}-{clock(m.end)}", m.round,
                    clean(m.player), ", ".join(m.reasons) or "kill", view))
        self._update()

    def _clicked(self, event):
        if self.moment_list.identify_region(event.x, event.y) == "cell":
            self._toggle(self.moment_list.identify_row(event.y))

    def _toggle(self, row):
        if row and not self.worker:
            self.ticked ^= {int(row)}
            if int(row) == self.marked_moment:
                self.marked_moment = None       # ticking it again marks it afresh
            self.moment_list.set(row, "tick", TICKED if int(row) in self.ticked else UNTICKED)
            self._update()

    def _fill_events(self):
        tree = self.event_list
        tree.delete(*tree.get_children())
        for e in self.session.events if self.session else ():
            group = f"g{e.map}.{e.round}"
            if not tree.exists(group):
                name = f"round {e.round}" if e.round else "before round 1"
                tree.insert("", "end", iid=group, text=f"{clean(e.map_name)}, {name}", open=True)
            tree.insert(group, "end", iid=str(e.number), values=(
                "", clock(e.t), clean(e.text),
                "" if e.kind != KILL else "on screen" if e.on_screen else "off screen"))
        self._show_marks()

    def _mark(self, kind):
        row = self.event_list.focus()
        if row.isdigit() and self.marks.get(kind) != int(row):
            self.marks[kind] = int(row)
            self._replace_original()
            self._show_marks()

    def _earliest_ticked(self):
        return min((self.session.moment(n) for n in self.ticked),
                   key=lambda m: (m.map, m.start), default=None)

    def _replace_original(self):
        """Unticks the moment being adjusted, so it is not recorded next to the new version."""
        if self.original in self.ticked:
            self.ticked.discard(self.original)
            if self.moment_list.exists(str(self.original)):
                self.moment_list.set(str(self.original), "tick", UNTICKED)
            self._say(f"Moment #{self.original} is no longer ticked, because you are making your "
                      "own version. Press Add clip to keep that one.")
            # The other ticked moments must not replace these marks.
            rest = self._earliest_ticked()
            self.marked_moment = rest.number if rest else None
            self._update()
        self.original = None

    def _tab_changed(self):
        """Entering Manual marks the earliest ticked moment, unless that was already done and
        the marks have been adjusted since."""
        if self.tabs.index("current") != 1 or not self.ticked:
            return
        moment = self._earliest_ticked()
        if self.marks and moment.number == self.marked_moment:
            return
        self.marked_moment = self.original = moment.number
        self.marks = dict(zip((START, END), moment_events(self.session.events, moment)))
        self._show_marks()
        self.root.after_idle(self._scroll_to, str(self.marks[START]))

    def _scroll_to(self, row):
        """Puts a line at the top of the event list."""
        tree = self.event_list
        if tree.exists(row):
            tree.item(tree.parent(row), open=True)
            lines = [line for group in tree.get_children() for line in (
                group, *(tree.get_children(group) if tree.item(group, "open") else ()))]
            tree.yview_moveto(lines.index(row) / len(lines))

    def _show_marks(self):
        tree = self.event_list
        for group in tree.get_children():
            for row in tree.get_children(group):
                names = [kind for kind in (START, END) if self.marks.get(kind) == int(row)]
                if names or tree.set(row, "mark"):
                    tree.set(row, "mark", " + ".join(names))
                    tree.item(row, tags=("marked",) if names else ())
        self.pending, text = None, ""
        if len(self.marks) == 2:
            try:
                c = self.pending = self.session.clip(self.marks[START], self.marks[END])
                text = f"{clock(c.start)} to {clock(c.end)}, {c.end - c.start:.0f} seconds"
            except CutError as e:
                text = str(e)
        self.range_text["text"] = text
        self.add_button["state"] = "normal" if self.pending and not self.worker else "disabled"

    def _add(self):
        if self.pending and not any((c.map, c.start, c.end) == (
                self.pending.map, self.pending.start, self.pending.end) for c in self.manual):
            self.manual.append(self.pending)
        self._replace_original()
        self.marks = {}
        self._show_marks()
        self._fill_clips()

    def _remove(self):
        if not self.worker:
            for i in reversed(self.clip_list.curselection()):
                del self.manual[i]
            self._fill_clips()

    def _fill_clips(self):
        self.clip_list.delete(0, "end")
        for c in self.manual:
            self.clip_list.insert("end", f"{clock(c.start)}-{clock(c.end)}  {clean(c.text)}")
        self._update()

    def _chosen(self):
        if not self.session:
            return []
        return [m for m in self.session.moments if m.number in self.ticked] + self.manual

    def _update(self):
        n = len(self._chosen())
        self.record_button["text"] = f"Record {n} clip{'s' * (n != 1)}" if n else "Record"
        for button in self.record_button, self.preview_button:
            button["state"] = "normal" if n and not self.worker else "disabled"

    # Recording

    def _choose_output(self):
        path = filedialog.askdirectory(parent=self.root, title="Output folder",
                                       initialdir=self._output())
        if path:
            self.output.set(os.path.normpath(path))

    def _output(self):
        """The chosen folder; the default one if the box is empty."""
        return self.output.get().strip() or self.settings.output

    def _record(self):
        clips, session = self._chosen(), self.session
        self._remember()
        s, output = self.settings, self._output()
        if not os.path.isabs(output):
            messagebox.showerror("Output folder", "Give the output folder's full path, such as "
                                 f"{Settings().output}", parent=self.root)
            return
        self.output.set(output)
        self.recording_to = output
        session.settings["export"] |= {"discord_mb": s.discord_mb, "feed_top": s.feed_top}
        size = self.sizes[self.size.get()]
        self._say(f"Recording {len(clips)} clip(s). The game opens in the background; you can "
                  "keep using the PC.")

        def work():
            return session.record(
                clips, output, list(s.presets), game=s.game or None, size=size,
                say=lambda text: self.messages.put(("say", text)),
                progress=lambda done, total: self.messages.put(("progress", (done, total))))
        self._start(work, self._recorded)
        self.cancel_button["state"] = "normal"

    def _recorded(self, results, error):
        self.cancel_button["state"] = "disabled"
        if error:
            self.bar["value"] = 0
            self._say(f"Not finished: {error}")
            return
        failed = [r for r in results if r.error]
        self._say(f"Finished: {len(results) - len(failed)} of {len(results)} clips are in "
                  f"{self.recording_to}")
        for r in failed:
            self._say(f"  problem: {r.error}")

    def _preview(self):
        clips, session, game = self._chosen(), self.session, self.settings.game or None
        self._say("Previewing full screen. Press Esc to stop." if len(clips) == 1 else
                  f"Previewing {len(clips)} clips full screen, one after another. Press Space to "
                  "skip one or Esc to stop.")

        def work():
            return session.preview(
                clips, game=game, say=lambda text: self.messages.put(("say", text)),
                progress=lambda done, total: self.messages.put(("progress", (done, total))))
        self._start(work, self._previewed)
        self.cancel_button["state"] = "normal"

    def _previewed(self, result, error):
        self.cancel_button["state"] = "disabled"
        self.bar["value"] = 0
        self._say(f"Preview stopped: {error}" if error else "Preview finished.")

    def _cancel(self):
        stop.requested.set()
        self.cancel_button["state"] = "disabled"
        self._say("Stopping...")

    def _remember(self):
        self.settings.presets = [n for n, v in self.preset_vars.items() if v.get()]
        # Only a size the user picked is kept, so a new desktop size gets its own best one.
        self.settings.size = "" if self.size.get() == next(iter(self.sizes)) else self.size.get()
        self.settings.save()

    def _open_folder(self):
        try:
            Path(self._output()).mkdir(parents=True, exist_ok=True)
            os.startfile(self._output())
        except OSError as e:
            self._say(f"Cannot open the folder: {e.strerror}")

    # Jobs run in one thread; only messages come back

    def _start(self, work, done):
        stop.requested.clear()

        def run():
            result = error = None
            try:
                result = work()
            except (*ERRORS, stop.Stopped) as e:
                error = e
            except Exception as e:                      # a bug, but the window must recover
                error = RuntimeError(f"unexpected problem: {type(e).__name__}: {e}")
            self.messages.put(("done", (done, result, error)))
        self.worker = threading.Thread(target=run)
        self.worker.start()
        self._busy()

    def _busy(self):
        state = "disabled" if self.worker else "readonly"
        self.demo_box["state"] = state
        for control in self.browse, self.output_box, self.output_browse:
            control["state"] = "disabled" if self.worker else "normal"
        self.add_button["state"] = "disabled"
        self._update()

    def _poll(self):
        while not self.messages.empty():
            kind, value = self.messages.get()
            if kind == "say":
                self._say(value)
            elif kind == "progress":
                self.bar.configure(value=value[0], maximum=value[1])
            else:
                self.worker.join()
                self.worker = None
                self._busy()
                if self.closing:
                    self.root.destroy()
                    return
                done, result, error = value
                done(result, error)
        if self.dropped:
            path = self.dropped.pop()
            self.dropped.clear()
            self.demo_box.set("")
            self.open(path)
        self.root.after(100, self._poll)

    def _say(self, text):
        self.log["state"] = "normal"
        self.log.insert("end", clean(text) + "\n")
        self.log["state"] = "disabled"
        self.log.see("end")

    def close(self):
        """Stops any job first, so the game never stays open on its own."""
        self._remember()
        if self.worker:
            self.closing = True
            self._cancel()
        else:
            self.root.destroy()

    # Settings window

    def _settings(self):
        box = tk.Toplevel(self.root, padx=12, pady=12)
        box.title("Settings")
        box.transient(self.root)
        box.resizable(False, False)
        s, fields = self.settings, {}
        rows = [("output", "Default Output Folder", s.output, True),
                ("game", "Game folder (empty = find it)", s.game, True),
                ("discord_mb", "Discord size limit, in MB", f"{s.discord_mb:g}", False),
                ("feed_top", "Kill feed distance from the top, in %", f"{s.feed_top:g}", False)]
        for i, (key, label, value, folder) in enumerate(rows):
            ttk.Label(box, text=label).grid(row=i, column=0, sticky="w", pady=3)
            var = fields[key] = tk.StringVar(value=value)
            ttk.Entry(box, textvariable=var, width=46 if folder else 8).grid(
                row=i, column=1, sticky="w", padx=6)
            if folder:
                ttk.Button(box, text="Browse...", command=lambda v=var: v.set(
                    filedialog.askdirectory(parent=box) or v.get())).grid(row=i, column=2)
        ttk.Label(box, text="Discord allows 20 MB, or 50 MB with Nitro Basic.").grid(
            row=len(rows), column=1, sticky="w", padx=6)

        def save():
            try:
                limit, top = float(fields["discord_mb"].get()), float(fields["feed_top"].get())
                if not (1 <= limit <= 10_000 and 0 <= top <= 80):
                    raise ValueError
                game = fields["game"].get().strip()
                if game:
                    find_game(game)
            except ValueError:
                messagebox.showerror("Settings", "The Discord limit must be 1 to 10000 and the "
                                     "kill feed distance 0 to 80.", parent=box)
                return
            except GameError as e:
                messagebox.showerror("Settings", str(e), parent=box)
                return
            s.discord_mb, s.feed_top, s.game = limit, top, game
            output = fields["output"].get().strip() or Settings().output
            if output != s.output and not self.worker:
                self.output.set(output)
            s.output = output
            self._remember()
            self._refresh_demos()
            box.destroy()
        buttons = ttk.Frame(box)
        buttons.grid(row=len(rows) + 1, column=0, columnspan=3, sticky="e", pady=(10, 0))
        ttk.Button(buttons, text="Save", command=save).pack(side="left", padx=6)
        ttk.Button(buttons, text="Close", command=box.destroy).pack(side="left")
        box.grab_set()


def main():
    root = tk.Tk()
    app = App(root)
    if len(sys.argv) > 1:                       # a demo dropped on the program's icon
        root.after(200, lambda: app.open(sys.argv[1]))
    root.mainloop()


if __name__ == "__main__":
    main()
