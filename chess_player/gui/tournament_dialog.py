"""Tournament setup / edit dialogs."""

import datetime
import os
from typing import Optional
from ..formatting import fmt_duration, parse_duration
from ..settings import default_time_control, engine_candidates, engine_elo, engine_elo_fixed, engine_elo_games, load_tournament_settings, save_engine_history, save_tournament_settings
from ..tournament import ELO_DEFAULTS, ELO_EDGE_WEIGHT, ELO_FORMATS, FORMAT_NAMES, TOURNAMENTS_DIR, load_tournament_file

# Saved setting holding each format's rounds / matches per engine
COUNT_KEYS     = {"rr": "rr_rounds", "swiss": "swiss_matches", "elo": "elo_matches",
                  "elo1": "elo1_matches"}
COUNT_DEFAULTS = {"rr": 1, "swiss": 5, "elo": 10, "elo1": 4}


class TournamentDialogMixin:
    # ── Continue a saved tournament ──

    def _ask_tournament_file(self, parent, on_error) -> Optional[dict]:
        """The state of a saved tournament the user picks, or None (cancelled,
        or not a tournament file: on_error(message))."""
        from tkinter import filedialog
        os.makedirs(TOURNAMENTS_DIR, exist_ok=True)
        path = filedialog.askopenfilename(
            title="Continue tournament", initialdir=TOURNAMENTS_DIR,
            filetypes=[("Tournament", "*.json"), ("All files", "*.*")], parent=parent)
        if not path:
            return None
        try:
            st = load_tournament_file(path)
        except ValueError as e:
            on_error(str(e))
            return None
        st["autosave"] = path   # keep this file up to date
        return st

    def _open_tournament_file(self):
        """📂 → Tournament: continue a saved tournament."""
        if not self._tournament_start_cb:
            return
        st = self._ask_tournament_file(self.root, lambda e: self._status.config(text=e))
        if st and not (self._tournament_running or self.game_in_progress):
            self._tournament_start_cb({"resume": st})

    # ── Tournament setup dialog ──

    def _open_tournament_dialog(self):
        if not self._tournament_start_cb:
            return
        start_cb = self._tournament_start_cb
        # While a tournament runs (paused, or finished and waiting for ✓) the
        # dialog shows its setup. Before its first game it can be set up anew
        # (Apply restarts it); after that only the number of rounds / matches
        # (also to extend a finished one), pausing and the
        # Elo estimate settings (for the games still to come) can be changed.
        restart = None   # info on the running tournament
        locked = False
        if self._tournament_running:
            if self._resume_event.is_set() or not self._tournament_info_cb:
                return
            restart = self._tournament_info_cb()
            if restart is None:
                return
            locked = not restart["fresh"]
            start_cb = self._tournament_restart_cb
        engines_editable = locked and restart.get("engines_editable", False)
        tk = self._tk
        BG, FG, DIM = "#1a1a1a", "#cccccc", "#888888"
        ENTRY = dict(font=self._font(10), width=9, bg="#2e2e2e", fg="white",
                     insertbackground="white", relief="flat",
                     highlightthickness=1, highlightbackground="#444444",
                     highlightcolor="#55aaff", justify="right",
                     disabledbackground="#222222", disabledforeground="#777777")
        saved = load_tournament_settings()
        if restart:   # show the setup of the paused tournament
            saved = {**saved, "engines": restart["engines"], "format": restart["format"],
                     COUNT_KEYS[restart["format"]]: restart["count"], "time": restart["time"],
                     "inc": restart["inc"], "auto_pause": restart["auto_pause"]}
            e = restart.get("elo")
            if e:
                saved.update(elo_k=e["k"], elo_k_settled=e.get("k_settled", e["k"]),
                             elo_settle_games=e.get("settle_games", 0),
                             elo_initial=e["initial"], elo_max_diff=e.get("max_diff", 0),
                             elo_ignore_time=e.get("ignore_time", False))
                saved["elo1_fix_others"] = e.get("fix_others", True)
                if e.get("subject") in restart["names"]:
                    saved["elo1_subject"] = restart["engines"][
                        restart["names"].index(e["subject"])]
        tc = self._settings_get_cb() if self._settings_get_cb else default_time_control()

        items = [(disp, path) for disp, path, _ in engine_candidates()]
        known = {p for _, p in items}
        for pth in saved.get("engines", []):
            apath = os.path.abspath(pth)
            if apath not in known and os.path.isfile(apath):
                items.append((os.path.splitext(os.path.basename(apath))[0], apath))
                known.add(apath)
        items.sort(key=lambda it: (it[0].casefold(), it[1]))

        def _label(k):
            disp, path = items[k]
            elo = engine_elo(path)
            if elo is None:
                return f"  {disp}"
            return f"  {disp}   ({elo}{', fixed' if engine_elo_fixed(path) else ''})"

        win = tk.Toplevel(self.root)
        win.title("Tournament")
        win.configure(bg=BG, padx=18, pady=14)
        win.resizable(False, False)
        win.transient(self.root)

        tk.Label(win, text="Tournament", font=self._font(12, "bold"), fg="white",
                 bg=BG).grid(row=0, column=0, columnspan=4, sticky="w", pady=(0, 8))
        # Two columns: the engines on the left, at the dialog's full height; on
        # the right all settings, and the messages and buttons at the bottom
        left = tk.Frame(win, bg=BG)
        left.grid(row=1, column=0, columnspan=2, rowspan=13, sticky="nswe", padx=(0, 18))
        win.rowconfigure(10, weight=1)      # empty: takes the spare height
        win.columnconfigure(3, weight=1)
        left.rowconfigure(1, weight=1)
        right = tk.Frame(win, bg=BG)
        right.grid(row=1, column=2, columnspan=2, sticky="nw")

        tk.Label(left, text="Engines (click to select, 2 or more):", font=self._font(9),
                 fg=DIM, bg=BG).grid(row=0, column=0, sticky="w")

        # One border around the list and its info icons
        lf = tk.Frame(left, bg=BG, highlightthickness=1, highlightbackground="#444444")
        lf.grid(row=1, column=0, sticky="nswe", pady=(2, 4))
        vsb = tk.Scrollbar(lf)
        vsb.pack(side="right", fill="y")
        # Column of info icons right of the list, one per row (a Listbox can't
        # hold widgets); redrawn when the list scrolls or changes
        icons = tk.Canvas(lf, bg="#111111", width=round(24 * self._scale),
                          highlightthickness=0, bd=0)
        icons.pack(side="right", fill="y")

        def _yscroll(first, last):
            vsb.set(first, last)
            _draw_icons()

        lb = tk.Listbox(lf, font=self._font(10), bg="#111111", fg=FG, height=19, width=44,
                        selectmode="multiple", exportselection=False,
                        selectbackground="#3a5a00", selectforeground="white",
                        relief="flat", activestyle="none", highlightthickness=0,
                        yscrollcommand=_yscroll)
        lb.pack(side="left", fill="both", expand=True)
        vsb.config(command=lb.yview)
        hover = [None]   # row whose icon the mouse is over

        def _draw_icons():
            icons.delete("all")
            sel = set(lb.curselection())
            w = int(icons.cget("width"))
            for k in range(lb.size()):
                box = lb.bbox(k)
                if not box:
                    continue
                y, h = box[1], box[3]
                if k in sel:   # continue the row's selection color
                    icons.create_rectangle(0, y, w, y + h, outline="",
                                           fill=lb.cget("selectbackground"))
                cx, cy = w / 2, y + h / 2
                col = "#ffffff" if k == hover[0] else "#808080"
                d, gap = 1.6 * self._scale, 5 * self._scale   # "..." as three dots
                for dx in (-gap, 0, gap):
                    icons.create_oval(cx + dx - d, cy - d, cx + dx + d, cy + d,
                                      fill=col, outline="")

        def _icon_row(e):
            k = lb.nearest(e.y)
            box = lb.bbox(k) if lb.size() else None
            return k if box and box[1] <= e.y < box[1] + box[3] else None

        def _icon_hover(e):
            k = _icon_row(e) if e.type != tk.EventType.Leave else None
            icons.config(cursor="hand2" if k is not None else "")
            if k != hover[0]:
                hover[0] = k
                _draw_icons()

        icons.bind("<Motion>", _icon_hover)
        icons.bind("<Leave>", _icon_hover)
        icons.bind("<Button-1>", lambda e: (_icon_row(e) is not None) and _info(_icon_row(e)))
        lb.bind("<Configure>", lambda e: _draw_icons(), add="+")
        selected = {os.path.abspath(p) for p in saved.get("engines", [])}
        for k, (disp, path) in enumerate(items):
            lb.insert("end", _label(k))
            if path in selected:
                lb.selection_set(k)

        def _browse():
            from tkinter import filedialog
            path = filedialog.askopenfilename(
                title="Add engine to tournament",
                filetypes=[("Executable", "*.exe"), ("All files", "*.*")], parent=win)
            if not path:
                return
            apath = os.path.abspath(path)
            save_engine_history(apath)   # stays in the engine lists even if not picked now
            if apath in known:
                k = [p for _, p in items].index(apath)
            else:
                items.append((os.path.splitext(os.path.basename(apath))[0], apath))
                known.add(apath)
                lb.insert("end", _label(len(items) - 1))
                k = len(items) - 1
            lb.selection_set(k)
            lb.see(k)
            _update()

        def _select_all(on: bool):
            if on:
                lb.selection_set(0, "end")
            else:
                lb.selection_clear(0, "end")
            _update()

        SB = dict(font=self._font(9), bg="#3a3a3a", fg="#aaaaaa", relief="flat",
                  padx=10, pady=2, activebackground="#555555",
                  activeforeground="white", cursor="hand2")
        ef = tk.Frame(left, bg=BG)
        ef.grid(row=2, column=0, sticky="w")
        add_btn = tk.Button(ef, text="Add engine…", command=_browse, **SB)
        add_btn.pack(side="left")
        all_btn = tk.Button(ef, text="Add all", command=lambda: _select_all(True), **SB)
        all_btn.pack(side="left", padx=(8, 0))
        none_btn = tk.Button(ef, text="Remove all", command=lambda: _select_all(False), **SB)
        none_btn.pack(side="left", padx=(8, 0))

        def _info(k):
            """Info dialog for engine k (its info icon, or a right-click)."""
            if not 0 <= k < len(items):
                return
            path = items[k][1]
            if not self._open_engine_info(path, parent=win):
                return
            # Info / profiles changed: rebuild the list, keeping the selection
            # and engines added from disk
            removed = self.__dict__.get("_removed_engines", set())
            chosen = {items[j][1] for j in lb.curselection()} - removed
            extra = [it for it in items if os.path.isfile(it[1]) and it[1] not in removed]
            items[:] = [(d, p) for d, p, _ in engine_candidates()]
            have = {p for _, p in items}
            items.extend(it for it in extra if it[1] not in have)
            items.sort(key=lambda it: (it[0].casefold(), it[1]))
            known.clear()
            known.update(p for _, p in items)
            lb.delete(0, "end")
            for j, (_, p) in enumerate(items):
                lb.insert("end", _label(j))
                if p in chosen:
                    lb.selection_set(j)
            paths = [p for _, p in items]
            if path in paths:
                lb.see(paths.index(path))
            _update()

        lb.bind("<Button-3>", lambda e: _info(lb.nearest(e.y)))

        # Time control (same for all engines) and options for all formats
        tf = tk.Frame(right, bg=BG)
        tf.grid(row=0, column=0, sticky="w", pady=(18, 0))
        tk.Label(tf, text="Time / increment:", font=self._font(10), fg=FG, bg=BG,
                 width=20, anchor="w").pack(side="left")
        time_e = tk.Entry(tf, **ENTRY)
        time_e.insert(0, fmt_duration(saved.get("time", tc["white_time"])))
        time_e.pack(side="left")
        tk.Label(tf, text="+", font=self._font(10), fg=DIM, bg=BG).pack(side="left", padx=4)
        inc_e = tk.Entry(tf, **ENTRY)
        inc_e.insert(0, f"{float(saved.get('inc', tc['white_inc'])):g}")
        inc_e.pack(side="left")

        CB = dict(font=self._font(10), fg=FG, bg=BG, selectcolor="#2e2e2e",
                  activebackground=BG, activeforeground="white", cursor="hand2")
        auto_var = tk.BooleanVar(value=bool(saved.get("auto_pause", False)))
        auto_cb = tk.Checkbutton(right, text="Pause before each match", variable=auto_var, **CB)
        auto_cb.grid(row=1, column=0, sticky="w", pady=(6, 0))

        # Format: one tab per format (● marks the chosen one); the box below
        # the tabs holds the chosen format's settings
        fmt_var = tk.StringVar(value=saved.get("format", "rr")
                               if saved.get("format") in COUNT_KEYS else "rr")
        counts = {f: int(saved.get(key, COUNT_DEFAULTS[f]) or COUNT_DEFAULTS[f])
                  for f, key in COUNT_KEYS.items()}
        count_var = tk.StringVar(value=str(counts[fmt_var.get()]))
        cur_fmt = [fmt_var.get()]
        PANEL, EDGE = "#262626", "#4a4a4a"

        tk.Label(right, text="Format:", font=self._font(10), fg=FG, bg=BG, anchor="w"
                 ).grid(row=3, column=0, sticky="w", pady=(12, 2))
        tabbar = tk.Frame(right, bg=BG)
        tabbar.grid(row=4, column=0, sticky="w")
        body = tk.Frame(right, bg=PANEL, highlightthickness=1, highlightbackground=EDGE,
                        padx=12, pady=10)
        body.grid(row=5, column=0, sticky="we")

        cf = tk.Frame(body, bg=PANEL)
        cf.pack(anchor="w")
        count_lbl = tk.Label(cf, text="", font=self._font(10), fg=FG, bg=PANEL,
                             width=20, anchor="w")
        count_lbl.pack(side="left")
        min_count = restart["min_count"] if locked else 1
        count_sb = tk.Spinbox(cf, from_=min_count, to=999, textvariable=count_var, width=5,
                   font=self._font(10), bg="#2e2e2e", fg="white", relief="flat",
                   buttonbackground="#3a3a3a", insertbackground="white",
                   justify="right")
        count_sb.pack(side="left")
        games_lbl = tk.Label(cf, text="", font=self._font(9), fg=DIM, bg=PANEL)
        games_lbl.pack(side="left", padx=(10, 0))

        # Elo estimate settings (Elo estimate format only)
        SMALL = {**ENTRY, "width": 6}
        LBL = dict(font=self._font(10), fg=FG, bg=PANEL)
        elo_box = tk.Frame(body, bg=PANEL)

        def _elo_row(label: str, value: float):
            """One setting per line: label, entry. Returns (label, entry, row)."""
            row = tk.Frame(elo_box, bg=PANEL)
            row.pack(anchor="w", pady=(6, 0))
            lbl = tk.Label(row, text=label, width=20, anchor="w", **LBL)
            lbl.pack(side="left")
            e = tk.Entry(row, **SMALL)
            e.insert(0, f"{float(value):g}")
            e.pack(side="left")
            return lbl, e, row

        init_lbl, init_e, init_row = _elo_row(
            "Start Elo (unknown):", saved.get("elo_initial", ELO_DEFAULTS["initial"]))
        # Max change per game: from "initial" (no games yet) linearly to
        # "settled" (after the settling games)
        NOTE = dict(font=self._font(9), fg=DIM, bg=PANEL)
        k_lbl, k_e, eo2 = _elo_row(
            "Max ΔElo per game:", saved.get("elo_k", ELO_DEFAULTS["k"]))
        k_note = tk.Label(eo2, text="initial", **NOTE)
        k_note.pack(side="left", padx=(4, 10))
        k2_e = tk.Entry(eo2, **SMALL)
        k2_e.insert(0, f"{float(saved.get('elo_k_settled', ELO_DEFAULTS['k_settled'])):g}")
        k2_e.pack(side="left")
        k2_note = tk.Label(eo2, text="settled", **NOTE)
        k2_note.pack(side="left", padx=(4, 0))
        settle_lbl, settle_e, eo4 = _elo_row(
            "Settled after:", saved.get("elo_settle_games", ELO_DEFAULTS["settle_games"]))
        settle_note = tk.Label(eo4, text="games", **NOTE)
        settle_note.pack(side="left", padx=(4, 0))
        diff_lbl, diff_e, eo3 = _elo_row(
            "Pairing: max ΔElo:", saved.get("elo_max_diff", ELO_DEFAULTS["max_diff"]))
        diff_note = tk.Label(eo3, text="0 = no limit", font=self._font(9), fg=DIM, bg=PANEL)
        diff_note.pack(side="left", padx=(10, 0))
        # How much an engine wants opponents across its window: most at an
        # equal rating, ELO_EDGE_WEIGHT at ±max ΔElo (flat without a limit)
        s = self._scale
        pw, ph = round(64 * s), round(22 * s)
        pref_cv = tk.Canvas(eo3, width=pw, height=ph, bg=PANEL, highlightthickness=0)
        pref_cv.pack(side="left", padx=(10, 0))

        def _draw_pref():
            c = pref_cv
            c.delete("all")
            try:
                limited = float(diff_e.get().strip() or 0) > 0
            except ValueError:
                limited = False
            x0, x1, base, top = 2, pw - 2, ph - 3, 3
            low = base - (base - top) * ELO_EDGE_WEIGHT
            edge = low if limited else top
            c.create_polygon(x0, base, x0, edge, (x0 + x1) / 2, top, x1, edge, x1, base,
                             fill="#2e4a66", outline="#6fa8dc")
            c.create_line(x0 - 2, base, x1 + 2, base, fill="#777777")
            c.create_line((x0 + x1) / 2, base, (x0 + x1) / 2, base + 3, fill="#777777")

        _draw_pref()
        # Redraw (and recount the games) on any change, typed or pasted
        diff_var = tk.StringVar(value=diff_e.get())
        diff_e.config(textvariable=diff_var)
        diff_var.trace_add("write", lambda *_: (_draw_pref(), _update()))
        ignore_time_var = tk.BooleanVar(value=bool(saved.get("elo_ignore_time", False)))
        ignore_time_cb = tk.Checkbutton(
            elo_box, text="Ignore games lost on time", variable=ignore_time_var,
            font=self._font(10), fg=FG, bg=PANEL, selectcolor="#2e2e2e",
            activebackground=PANEL, activeforeground="white", cursor="hand2")
        ignore_time_cb.pack(anchor="w", pady=(6, 0))
        # Elo Single: the engine to rate (one whose Elo isn't fixed)
        subj_row = tk.Frame(elo_box, bg=PANEL)
        tk.Label(subj_row, text="Engine to rate:", width=20, anchor="w", **LBL).pack(side="left")
        subj_var = tk.StringVar(value="")
        subj_paths = {}   # menu label -> engine path
        subj_om = tk.OptionMenu(subj_row, subj_var, "")
        subj_om.config(font=self._font(10), bg="#2e2e2e", fg="white", relief="flat",
                       activebackground="#3a3a3a", activeforeground="white",
                       highlightthickness=0, anchor="w", width=24,
                       disabledforeground="#777777")
        subj_om["menu"].config(font=self._font(10), bg="#2e2e2e", fg="white",
                               activebackground="#3a5a00")
        subj_om.pack(side="left")
        subj_want = [saved.get("elo1_subject")]   # path to keep chosen

        def _refresh_subjects():
            """Offer the selected engines whose Elo isn't fixed (a running
            tournament: its engine)."""
            if locked:
                paths = [p for p in [subj_want[0]] if p]
            else:
                paths = [items[k][1] for k in lb.curselection()
                         if not engine_elo_fixed(items[k][1])]
            cur = subj_paths.get(subj_var.get())
            subj_paths.clear()
            menu = subj_om["menu"]
            menu.delete(0, "end")
            used = {}
            for pth in paths:
                base = os.path.splitext(os.path.basename(pth))[0]
                used[base] = used.get(base, 0) + 1
                label = base if used[base] == 1 else f"{base} #{used[base]}"
                subj_paths[label] = pth
                menu.add_command(label=label, command=lambda v=label: _pick_subject(v))
            by_path = {v: k for k, v in subj_paths.items()}
            for want in (cur, subj_want[0], *paths):
                if want in by_path:
                    subj_var.set(by_path[want])
                    break
            else:
                subj_var.set("(select an engine whose Elo isn't fixed)")

        def _pick_subject(label):
            subj_var.set(label)
            subj_want[0] = subj_paths.get(label)

        # Elo Single: keep the others' Elo (on), or fix / estimate each as in
        # Elo All by its own Fixed setting (off)
        fix_others_var = tk.BooleanVar(value=bool(saved.get("elo1_fix_others", True)))
        fix_others_cb = tk.Checkbutton(
            elo_box, text="Fix Elo of others", variable=fix_others_var,
            font=self._font(10), fg=FG, bg=PANEL, selectcolor="#2e2e2e",
            activebackground=PANEL, activeforeground="white", cursor="hand2")

        elo_widgets = [init_lbl, init_e, k_lbl, k_e, k_note, k2_e, k2_note,
                       settle_lbl, settle_e, settle_note, diff_lbl, diff_e, diff_note, pref_cv,
                       ignore_time_cb, fix_others_cb]

        tabs = {}

        def _show_fmt():
            fmt = fmt_var.get()
            for f, tab in tabs.items():
                on = f == fmt
                tab.config(text=("● " if on else "○ ") + FORMAT_NAMES[f],
                           bg=PANEL if on else BG, fg="white" if on else DIM,
                           font=self._font(10, "bold" if on else "normal"),
                           highlightbackground=EDGE if on else "#333333")
            if fmt in ELO_FORMATS:
                elo_box.pack(anchor="w")
            else:
                elo_box.pack_forget()
            if fmt == "elo1":   # plays everyone: no pairing window
                subj_row.pack(anchor="w", pady=(6, 0), before=init_row)
                fix_others_cb.pack(anchor="w", pady=(4, 0), before=init_row)
                eo3.pack_forget()
            else:
                subj_row.pack_forget()
                fix_others_cb.pack_forget()
                eo3.pack(anchor="w", pady=(6, 0), before=ignore_time_cb)

        def _on_fmt(f):
            if locked or f == fmt_var.get():
                return
            try:
                counts[cur_fmt[0]] = max(1, int(count_var.get()))
            except ValueError:
                pass
            fmt_var.set(f)
            cur_fmt[0] = f
            count_var.set(str(counts[f]))
            _show_fmt()
            _update()

        for f in COUNT_KEYS:
            tab = tk.Label(tabbar, text="", padx=12, pady=4, highlightthickness=1,
                           cursor="" if locked else "hand2")
            tab.pack(side="left", padx=(0, 2))
            tab.bind("<Button-1>", lambda e, f=f: _on_fmt(f))
            tabs[f] = tab
        _show_fmt()

        def _elo_cfg(names: list, paths: list):
            """(Elo config or None, error message or None). A running
            tournament keeps its engines' start Elos and fixed flags (their
            current Elo may be the estimate written back since)."""
            fmt = fmt_var.get()
            if fmt not in ELO_FORMATS:
                return (restart or {}).get("elo") if locked else None, None
            try:
                init = float(init_e.get().strip())
                if not 0 <= init <= 5000:
                    raise ValueError
            except ValueError:
                return None, f"Invalid start Elo: {init_e.get()!r}"
            ks = []
            for e in (k_e, k2_e):
                try:
                    ks.append(float(e.get().strip()))
                    if not 0 < ks[-1] <= 1000:
                        raise ValueError
                except ValueError:
                    return None, f"Invalid max ΔElo: {e.get()!r}"
            try:
                settle = int(settle_e.get().strip() or 0)
                if not 0 <= settle <= 100000:
                    raise ValueError
            except ValueError:
                return None, f"Invalid number of games to settle: {settle_e.get()!r}"
            try:
                md = float(diff_e.get().strip() or 0)
                if not 0 <= md < 10000:
                    raise ValueError
            except ValueError:
                return None, f"Invalid pairing max ΔElo: {diff_e.get()!r}"
            cfg = {"k": ks[0], "k_settled": ks[1], "settle_games": settle,
                   "initial": init, "max_diff": md, "ignore_time": ignore_time_var.get(),
                   "fix_others": fix_others_var.get()}
            if locked and restart.get("elo"):
                cfg.update(known=restart["elo"]["known"], fixed=restart["elo"]["fixed"],
                           games=restart["elo"].get("games") or {},
                           subject=restart["elo"].get("subject"))
            else:
                cfg.update(known={n: engine_elo(p) for n, p in zip(names, paths)},
                           games={n: engine_elo_games(p) for n, p in zip(names, paths)},
                           fixed={n: engine_elo_fixed(p) for n, p in zip(names, paths)})
                if fmt == "elo1":
                    pth = subj_paths.get(subj_var.get())
                    if pth not in paths:
                        return None, "Choose the engine to rate (one whose Elo isn't fixed)."
                    cfg["subject"] = names[paths.index(pth)]
            return cfg, None

        def _save_elo_settings(d: dict) -> dict:
            out = dict(d)
            for key, e in (("elo_initial", init_e), ("elo_k", k_e), ("elo_k_settled", k2_e),
                           ("elo_settle_games", settle_e), ("elo_max_diff", diff_e)):
                try:
                    out[key] = float(e.get())
                except ValueError:
                    pass
            out["elo_ignore_time"] = ignore_time_var.get()
            out["elo1_fix_others"] = fix_others_var.get()
            subject = subj_paths.get(subj_var.get()) or subj_want[0]
            if subject:
                out["elo1_subject"] = subject
            return out

        WRAP = round(400 * self._scale)
        msg = tk.Label(win, text="", font=self._font(9), fg="#ff5533", bg=BG,
                       justify="left", wraplength=WRAP)
        msg.grid(row=11, column=2, columnspan=2, sticky="w", pady=(6, 0))

        def _update(*_):
            _draw_icons()   # selection colors in the icon column
            fmt = fmt_var.get()
            count_lbl.config(text={"rr": "Rounds:", "elo1": "Matches per opponent:"}
                             .get(fmt, "Matches per engine:"))
            _refresh_subjects()
            n = len(lb.curselection())
            try:
                c = max(1, int(count_var.get()))
            except ValueError:
                games_lbl.config(text="")
                return
            if n < 2:
                games_lbl.config(text="= 0 games")
                return
            def _total(c):
                return (c * n * (n - 1) // 2 if fmt == "rr" else
                        c * (n - 1) if fmt == "elo1" else c * (n // 2))
            total = _total(c)
            note = " (with rematches)" if fmt == "swiss" and c > n - 1 + n % 2 else ""
            if locked and c != restart["count"]:
                diff = total - _total(restart["count"])
                note += f" ({diff:+d})"
            limited = fmt == "elo" and diff_e.get().strip() not in ("", "0")
            games_lbl.config(text=f"= {'at most ' if limited else ''}{total} "
                                  f"game{'s' if total != 1 else ''}{note}")

        lb.bind("<<ListboxSelect>>", _update)
        count_var.trace_add("write", _update)
        _update()

        def _norm(pth):
            return os.path.normcase(os.path.abspath(pth))

        def _apply_running():
            """Change rounds / matches, pausing, engine loading, Elo settings
            and (round robin, Elo estimate) the engines of the running
            tournament."""
            try:
                count = int(count_var.get())
                if not min_count <= count <= 999:
                    raise ValueError
            except ValueError:
                msg.config(text=f"Enter a number from {min_count} to 999.")
                return
            elo, err = _elo_cfg(restart["names"], restart["engines"])
            if err:
                msg.config(text=err)
                return
            # Read everything before the dialog (and its widgets) is destroyed
            ch = {"count": count, "auto_pause": auto_var.get(), "elo": elo}
            if engines_editable:
                sel = [items[k][1] for k in lb.curselection()]
                if len(sel) < 2:
                    msg.config(text="Select at least 2 engines.")
                    return
                chosen = {_norm(p) for p in sel}
                gone = [k for k, p in enumerate(restart["engines"]) if _norm(p) not in chosen]
                subject = (restart.get("elo") or {}).get("subject")
                if any(restart["names"][k] == subject for k in gone):
                    msg.config(text=f"{subject} is the engine being rated and can't be removed.")
                    return
                playing = {_norm(p) for p in restart["playing"]}
                busy = [restart["names"][k] for k in gone
                        if _norm(restart["engines"][k]) in playing]
                if busy:
                    msg.config(text=f"{', '.join(busy)} is playing the current game — "
                                    f"remove it after that game.")
                    return
                lost = sum(restart["games"][k] for k in gone)
                if lost:
                    from tkinter import messagebox
                    who = ", ".join(restart["names"][k] for k in gone)
                    if not messagebox.askyesno(
                            "Remove engines",
                            f"Remove {who} from the tournament?\n\n"
                            f"{'Its' if len(gone) == 1 else 'Their'} {lost} "
                            f"game{'s' if lost != 1 else ''} will be removed from the "
                            f"standings and the Elo estimate.", parent=win):
                        return
                ch["engines"] = sel
            defaults = _save_elo_settings(
                {**load_tournament_settings(), COUNT_KEYS[restart["format"]]: count,
                 "auto_pause": ch["auto_pause"]})
            win.destroy()
            if self._tournament_edit_cb and self._tournament_running:
                self._tournament_edit_cb(ch)
                save_tournament_settings(defaults)

        def _start(event=None):
            if locked:
                _apply_running()
                return
            sel = [items[k][1] for k in lb.curselection()]
            if len(sel) < 2:
                msg.config(text="Select at least 2 engines.")
                return
            try:
                count = int(count_var.get())
                if not 1 <= count <= 999:
                    raise ValueError
            except ValueError:
                msg.config(text=f"Invalid number: {count_var.get()!r}")
                return
            try:
                t = parse_duration(time_e.get())
                if t <= 0:
                    raise ValueError
            except ValueError:
                msg.config(text=f"Invalid time: {time_e.get()!r}")
                return
            try:
                inc = float(inc_e.get().strip() or 0)
                if inc < 0:
                    raise ValueError
            except ValueError:
                msg.config(text=f"Invalid increment: {inc_e.get()!r}")
                return
            # Unique display names (two engines may share a file name)
            names, used = [], {}
            for pth in sel:
                base = os.path.splitext(os.path.basename(pth))[0]
                used[base] = used.get(base, 0) + 1
                names.append(base if used[base] == 1 else f"{base} #{used[base]}")
            elo, err = _elo_cfg(names, sel)
            if err:
                msg.config(text=err)
                return
            fmt = fmt_var.get()
            counts[fmt] = count
            save_tournament_settings(_save_elo_settings({
                "engines": sel, "format": fmt,
                **{COUNT_KEYS[f]: c for f, c in counts.items()},
                "time": t, "inc": inc, "auto_pause": auto_var.get(),
            }))
            cfg = {"engines": list(zip(names, sel)), "format": fmt,
                   "count": count, "time": t, "inc": inc,
                   "auto_pause": auto_var.get(), "elo": elo}
            if restart:   # same tournament, new setup: keep its name and file
                cfg["name"], cfg["autosave"] = restart["name"], restart["autosave"]
            else:
                stamp = datetime.datetime.now().strftime("%Y-%m-%d %H.%M")
                name = self._ask_tournament_name(win, f"{FORMAT_NAMES[fmt]} {stamp}")
                if not name:
                    return   # back to the setup
                cfg["name"] = name
            win.destroy()
            start_cb(cfg)

        def _continue():
            st = self._ask_tournament_file(win, lambda e: msg.config(text=e))
            if not st:
                return
            st["auto_pause"] = auto_var.get()
            win.destroy()
            start_cb({"resume": st})

        if locked:
            # Only the number of rounds / matches, pausing and Elo can be changed
            def _lock(w):
                for ch in w.winfo_children():
                    if ch not in (count_sb, auto_cb, count_lbl, games_lbl, msg,
                                  icons, *elo_widgets, *tabs.values(),
                                  *((lb, vsb, add_btn, all_btn, none_btn)
                                    if engines_editable else ())):
                        try:
                            ch.config(state="disabled", cursor="")
                        except tk.TclError:
                            pass
                    _lock(ch)
            _lock(win)
            if not engines_editable:
                lb.config(selectbackground="#2a3a10")
                _draw_icons()

        # Same icon as in the bottom bar; here it opens a tournament right away
        open_btn = tk.Button(win, text="📂", font=self._font(14, family="Segoe UI Symbol", fixed=True),
                             bg="#3a3a3a", fg="#cccccc", relief="flat", padx=10, pady=4,
                             activebackground="#555555", activeforeground="white",
                             disabledforeground="#555555",
                             cursor="" if restart else "hand2", command=_continue,
                             state="disabled" if restart else "normal")
        open_btn.grid(row=12, column=2, sticky="w", pady=(12, 0))
        self._add_tooltip(open_btn, "Open tournament")

        def _stop():
            win.destroy()
            self._confirm_end_tournament()

        bf = tk.Frame(win, bg=BG)
        bf.grid(row=12, column=3, sticky="e", pady=(12, 0))
        if restart:   # a tournament is running: Stop ends it (it is saved)
            tk.Button(bf, text="Stop", font=self._font(9),
                      bg="#5a1500", fg="#ff5533", relief="flat", padx=14, pady=4,
                      activebackground="#7a2000", activeforeground="#ff7755",
                      cursor="hand2", command=_stop).pack(side="left", padx=(0, 8))
        tk.Button(bf, text="Apply" if restart else "Start", font=self._font(9),
                  bg="#2a4a00", fg="#88ff44", relief="flat", padx=14, pady=4,
                  activebackground="#3a6a00", activeforeground="#aaff66",
                  cursor="hand2", command=_start).pack(side="left", padx=(0, 8))
        tk.Button(bf, text="Cancel", font=self._font(9),
                  bg="#3a3a3a", fg="#aaaaaa", relief="flat", padx=12, pady=4,
                  activebackground="#555555", activeforeground="white",
                  cursor="hand2", command=win.destroy).pack(side="left")
        note = None
        if locked and restart["done"]:
            note = ("The tournament is finished: raise the rounds / matches"
                    + (" or add engines" if engines_editable else "")
                    + "\nand Apply to extend it, or Stop to end it.")
        elif locked:
            if not engines_editable:
                note = "Engines and time control can only be changed before the first game."
        elif restart:
            note = "Apply restarts the paused tournament with this setup."
        elif self.game_in_progress:
            note = "Starting a tournament stops the current game."
        if note:
            tk.Label(win, text=note, font=self._font(9), fg="#ffaa44", bg=BG,
                     justify="left", wraplength=WRAP).grid(row=13, column=2, columnspan=2,
                                          sticky="w", pady=(8, 0))

        win.bind("<Escape>", lambda e: win.destroy())
        win.bind("<Return>", _start)

        win.update_idletasks()
        x = self.root.winfo_rootx() + (self.root.winfo_width()  - win.winfo_reqwidth())  // 2
        y = self.root.winfo_rooty() + (self.root.winfo_height() - win.winfo_reqheight()) // 3
        win.geometry(f"+{max(x, 0)}+{max(y, 0)}")
        win.grab_set()
        win.wait_window()

    def _ask_tournament_name(self, parent, default: str) -> Optional[str]:
        """Ask for the name of a new tournament; it also names the file the
        tournament is saved in. None if cancelled. Main thread."""
        tk, BG = self._tk, "#1a1a1a"
        win = tk.Toplevel(parent)
        win.title("Tournament name")
        win.configure(bg=BG, padx=24, pady=18)
        win.resizable(False, False)
        win.transient(parent)
        tk.Label(win, text="Name of the tournament:", font=self._font(10),
                 fg="#cccccc", bg=BG, anchor="w").pack(fill="x")
        e = tk.Entry(win, font=self._font(10), width=34, bg="#2b2b2b", fg="white",
                     insertbackground="white", relief="flat")
        e.insert(0, default)
        e.pack(fill="x", pady=(6, 4), ipady=3)
        e.select_range(0, "end")
        e.focus_set()
        msg = tk.Label(win, text="It is saved after every game in the tournaments folder.",
                       font=self._font(8), fg="#777777", bg=BG, anchor="w")
        msg.pack(fill="x", pady=(0, 12))
        result = [None]

        def _ok(event=None):
            name = " ".join(e.get().split())
            if not name:
                msg.config(text="Enter a name.", fg="#ff5533")
                return
            result[0] = name
            win.destroy()

        bf = tk.Frame(win, bg=BG)
        bf.pack(anchor="e")
        tk.Button(bf, text="Start", font=self._font(9),
                  bg="#2a4a00", fg="#88ff44", relief="flat", padx=14, pady=4,
                  activebackground="#3a6a00", activeforeground="#aaff66",
                  cursor="hand2", command=_ok).pack(side="left", padx=(0, 8))
        tk.Button(bf, text="Cancel", font=self._font(9),
                  bg="#3a3a3a", fg="#aaaaaa", relief="flat", padx=12, pady=4,
                  activebackground="#555555", activeforeground="white",
                  cursor="hand2", command=win.destroy).pack(side="left")
        win.bind("<Return>", _ok)
        win.bind("<Escape>", lambda ev: win.destroy())
        self._center_dialog(win)
        win.grab_set()
        win.wait_window()
        try:
            parent.grab_set()   # the setup dialog stays modal
        except tk.TclError:
            pass
        return result[0]
