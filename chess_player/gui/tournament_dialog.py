"""Tournament setup / edit dialogs and saving tournament files."""

import datetime
import os
from typing import Optional
from ..formatting import fmt_duration, parse_duration
from ..settings import default_time_control, engine_candidates, engine_elo, load_tournament_settings, save_tournament_settings, write_json_atomic
from ..tournament import ELO_DEFAULTS, TOURNAMENTS_DIR, Tournament, load_tournament_file



class TournamentDialogMixin:
    # ── Tournament setup dialog ──

    def _open_tournament_dialog(self):
        if not self._tournament_start_cb:
            return
        start_cb = self._tournament_start_cb
        # While a tournament runs (paused, or finished and waiting for ✓) the
        # dialog shows its setup. Before its first game it can be set up anew
        # (Apply restarts it); after that only the number of rounds / matches
        # (also to extend a finished one), pausing and the Elo estimate
        # (recomputed from all games) can be changed.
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
        tk = self._tk
        BG, FG, DIM = "#1a1a1a", "#cccccc", "#888888"
        ENTRY = dict(font=self._font(10), width=9, bg="#2e2e2e", fg="white",
                     insertbackground="white", relief="flat",
                     highlightthickness=1, highlightbackground="#444444",
                     highlightcolor="#55aaff", justify="right",
                     disabledbackground="#222222", disabledforeground="#777777")
        saved = load_tournament_settings()
        if restart:   # show the setup of the paused tournament
            cnt_key = "rr_rounds" if restart["format"] == "rr" else "swiss_matches"
            saved = {**saved, "engines": restart["engines"], "format": restart["format"],
                     cnt_key: restart["count"], "time": restart["time"],
                     "inc": restart["inc"], "auto_pause": restart["auto_pause"],
                     "load_two": restart["load_two"]}
            e = restart.get("elo")
            saved["elo_enabled"] = bool(e)
            if e:
                saved.update(elo_k=e["k"], elo_initial=e["initial"],
                             elo_fixed=e["fixed_known"])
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
            return f"  {disp}" + (f"   ({elo})" if elo is not None else "")

        win = tk.Toplevel(self.root)
        win.title("Tournament")
        win.configure(bg=BG, padx=18, pady=14)
        win.resizable(False, False)
        win.transient(self.root)

        tk.Label(win, text="Tournament", font=self._font(12, "bold"), fg="white",
                 bg=BG).grid(row=0, column=0, columnspan=4, sticky="w", pady=(0, 8))
        tk.Label(win, text="Engines (click to select, 2 or more):", font=self._font(9),
                 fg=DIM, bg=BG).grid(row=1, column=0, columnspan=4, sticky="w")

        lf = tk.Frame(win, bg=BG)
        lf.grid(row=2, column=0, columnspan=4, sticky="we", pady=(2, 4))
        vsb = tk.Scrollbar(lf)
        vsb.pack(side="right", fill="y")
        lb = tk.Listbox(lf, font=self._font(10), bg="#111111", fg=FG, height=8, width=44,
                        selectmode="multiple", exportselection=False,
                        selectbackground="#3a5a00", selectforeground="white",
                        relief="flat", activestyle="none", yscrollcommand=vsb.set)
        lb.pack(side="left", fill="both", expand=True)
        vsb.config(command=lb.yview)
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
        ef = tk.Frame(win, bg=BG)
        ef.grid(row=3, column=0, columnspan=4, sticky="w")
        tk.Button(ef, text="Add engine…", command=_browse, **SB).pack(side="left")
        tk.Button(ef, text="Add all", command=lambda: _select_all(True), **SB
                  ).pack(side="left", padx=(8, 0))
        tk.Button(ef, text="Remove all", command=lambda: _select_all(False), **SB
                  ).pack(side="left", padx=(8, 0))

        def _info(k=None):
            """Info dialog for engine k (default: the last one clicked)."""
            if k is None:
                if not items:
                    return
                k = lb.index("active")
            if not 0 <= k < len(items):
                return
            path = items[k][1]
            if not self._open_engine_info(path, parent=win):
                return
            # Info / profiles changed: rebuild the list, keeping the selection
            # and engines added from disk
            chosen = {items[j][1] for j in lb.curselection()}
            extra = [it for it in items if os.path.isfile(it[1])]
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
                lb.activate(paths.index(path))
                lb.see(paths.index(path))
            _update()

        info_btn = tk.Button(ef, text="Info…", command=_info, **SB)
        info_btn.pack(side="left", padx=(8, 0))
        lb.bind("<Button-3>", lambda e: _info(lb.nearest(e.y)))

        # Format + count
        fmt_var = tk.StringVar(value=saved.get("format", "rr")
                               if saved.get("format") in ("rr", "swiss") else "rr")
        counts = {"rr": int(saved.get("rr_rounds", 1) or 1),
                  "swiss": int(saved.get("swiss_matches", 5) or 5)}
        count_var = tk.StringVar(value=str(counts[fmt_var.get()]))
        cur_fmt = [fmt_var.get()]

        ff = tk.Frame(win, bg=BG)
        ff.grid(row=4, column=0, columnspan=4, sticky="w", pady=(10, 0))
        tk.Label(ff, text="Format:", font=self._font(10), fg=FG, bg=BG, width=20,
                 anchor="w").pack(side="left")
        RB = dict(variable=fmt_var, font=self._font(10), fg=FG, bg=BG,
                  selectcolor="#2e2e2e", activebackground=BG, activeforeground="white",
                  cursor="hand2")

        cf = tk.Frame(win, bg=BG)
        cf.grid(row=5, column=0, columnspan=4, sticky="w", pady=(6, 0))
        count_lbl = tk.Label(cf, text="", font=self._font(10), fg=FG, bg=BG,
                             width=20, anchor="w")
        count_lbl.pack(side="left")
        min_count = restart["min_count"] if locked else 1
        count_sb = tk.Spinbox(cf, from_=min_count, to=999, textvariable=count_var, width=5,
                   font=self._font(10), bg="#2e2e2e", fg="white", relief="flat",
                   buttonbackground="#3a3a3a", insertbackground="white",
                   justify="right")
        count_sb.pack(side="left")
        games_lbl = tk.Label(cf, text="", font=self._font(9), fg=DIM, bg=BG)
        games_lbl.pack(side="left", padx=(10, 0))

        def _on_fmt():
            try:
                counts[cur_fmt[0]] = max(1, int(count_var.get()))
            except ValueError:
                pass
            cur_fmt[0] = fmt_var.get()
            count_var.set(str(counts[cur_fmt[0]]))
            _update()

        tk.Radiobutton(ff, text="Round robin", value="rr", command=_on_fmt, **RB
                       ).pack(side="left")
        tk.Radiobutton(ff, text="Swiss", value="swiss", command=_on_fmt, **RB
                       ).pack(side="left", padx=(10, 0))

        # Time control (same for all engines)
        tf = tk.Frame(win, bg=BG)
        tf.grid(row=6, column=0, columnspan=4, sticky="w", pady=(10, 0))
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
        auto_cb = tk.Checkbutton(win, text="Pause before each match", variable=auto_var, **CB)
        auto_cb.grid(row=7, column=0, columnspan=4, sticky="w", pady=(8, 0))
        load_two_var = tk.BooleanVar(value=bool(saved.get("load_two", False)))
        tk.Checkbutton(win, text="Load only two engines at a time (saves memory)",
                       variable=load_two_var, **CB
                       ).grid(row=8, column=0, columnspan=4, sticky="w", pady=(2, 0))

        # Elo estimate
        elo_var = tk.BooleanVar(value=bool(saved.get("elo_enabled", False)))
        elo_frame = tk.Frame(win, bg=BG)
        elo_frame.grid(row=9, column=0, columnspan=4, sticky="w", pady=(2, 0))
        elo_cb = tk.Checkbutton(elo_frame, text="Estimate Elo", variable=elo_var, **CB)
        elo_cb.pack(anchor="w")
        eo = tk.Frame(elo_frame, bg=BG)
        eo.pack(anchor="w", padx=(24, 0))
        eo1 = tk.Frame(eo, bg=BG)
        eo1.pack(anchor="w")
        SMALL = {**ENTRY, "width": 6}
        init_lbl = tk.Label(eo1, text="Start Elo (unknown):", font=self._font(10),
                            fg=FG, bg=BG)
        init_lbl.pack(side="left")
        init_e = tk.Entry(eo1, **SMALL)
        init_e.insert(0, f"{float(saved.get('elo_initial', ELO_DEFAULTS['initial'])):g}")
        init_e.pack(side="left", padx=(6, 14))
        k_lbl = tk.Label(eo1, text="Max change per game:", font=self._font(10),
                         fg=FG, bg=BG)
        k_lbl.pack(side="left")
        k_e = tk.Entry(eo1, **SMALL)
        k_e.insert(0, f"{float(saved.get('elo_k', ELO_DEFAULTS['k'])):g}")
        k_e.pack(side="left", padx=(6, 0))
        fixed_var = tk.BooleanVar(value=bool(saved.get("elo_fixed",
                                                       ELO_DEFAULTS["fixed_known"])))
        fixed_cb = tk.Checkbutton(eo, text="Keep known Elo fixed (marked * in the table)",
                                  variable=fixed_var, **CB)
        fixed_cb.pack(anchor="w")
        elo_note = tk.Label(eo, text="Equal engines trade half the max change per decisive "
                                     "game.\nSet an engine's known Elo with Info… "
                                     "(or right-click it).",
                            font=self._font(9), fg=DIM, bg=BG, justify="left")
        elo_note.pack(anchor="w")
        elo_widgets = [elo_frame, elo_cb, eo, eo1, init_lbl, init_e, k_lbl, k_e,
                       fixed_cb, elo_note]

        def _elo_state(*_):
            st = "normal" if elo_var.get() else "disabled"
            for w in (init_lbl, init_e, k_lbl, k_e, fixed_cb, elo_note):
                w.config(state=st)

        elo_var.trace_add("write", _elo_state)
        _elo_state()

        def _elo_cfg(names: list, paths: list):
            """(Elo config or None, error message or None)."""
            if not elo_var.get():
                return None, None
            try:
                init = float(init_e.get().strip())
                if not 0 <= init <= 5000:
                    raise ValueError
            except ValueError:
                return None, f"Invalid start Elo: {init_e.get()!r}"
            try:
                k = float(k_e.get().strip())
                if not 0 < k <= 1000:
                    raise ValueError
            except ValueError:
                return None, f"Invalid max change: {k_e.get()!r}"
            return {"k": k, "initial": init, "fixed_known": fixed_var.get(),
                    "known": {n: engine_elo(p) for n, p in zip(names, paths)}}, None

        def _save_elo_settings(d: dict) -> dict:
            out = {**d, "elo_enabled": elo_var.get(), "elo_fixed": fixed_var.get()}
            for key, e in (("elo_initial", init_e), ("elo_k", k_e)):
                try:
                    out[key] = float(e.get())
                except ValueError:
                    pass
            return out

        # A finished tournament with the same engines and format can be
        # extended with more rounds / matches instead of starting over
        extend_var = tk.BooleanVar(value=True)
        extend_cb = tk.Checkbutton(win, text="", variable=extend_var, **CB)
        extend_cb.grid(row=10, column=0, columnspan=4, sticky="w", pady=(2, 0))
        extend_cb.grid_remove()

        def _norm(pth):
            return os.path.normcase(os.path.abspath(pth))

        def _extend_games() -> int:
            """Number of extra games if the finished tournament can be
            extended with the current choices, else 0."""
            ft = self._finished_tournament
            if not ft:
                return 0
            td = ft["tournament"]
            try:
                c = int(count_var.get())
            except ValueError:
                return 0
            sel = sorted(_norm(items[k][1]) for k in lb.curselection())
            if (fmt_var.get() != td["format"] or c <= int(td["count"]) or
                    sel != sorted(_norm(e["path"]) for e in ft["engines"])):
                return 0
            try:
                old = Tournament.from_dict(td)
                new = Tournament.from_dict({**td, "count": c})
            except (KeyError, TypeError, ValueError):
                return 0
            return new.total_games - old.total_games

        msg = tk.Label(win, text="", font=self._font(9), fg="#ff5533", bg=BG)
        msg.grid(row=11, column=0, columnspan=4, sticky="w", pady=(6, 0))

        def _update(*_):
            fmt = fmt_var.get()
            count_lbl.config(text="Rounds:" if fmt == "rr" else "Matches per engine:")
            extra = _extend_games()
            if extra:
                extend_cb.config(text=f"Extend the finished tournament "
                                      f"(+{extra} game{'s' if extra != 1 else ''})")
                extend_cb.grid()
            else:
                extend_cb.grid_remove()
            n = len(lb.curselection())
            try:
                c = max(1, int(count_var.get()))
            except ValueError:
                games_lbl.config(text="")
                return
            if n < 2:
                games_lbl.config(text="select at least 2 engines")
                return
            def _total(c):
                return c * n * (n - 1) // 2 if fmt == "rr" else c * (n // 2)
            total = _total(c)
            note = " (with rematches)" if fmt == "swiss" and c > n - 1 + n % 2 else ""
            if locked and c != restart["count"]:
                diff = total - _total(restart["count"])
                note += f" ({diff:+d})"
            games_lbl.config(text=f"= {total} game{'s' if total != 1 else ''}{note}")

        lb.bind("<<ListboxSelect>>", _update)
        count_var.trace_add("write", _update)
        _update()

        def _apply_running():
            """Change rounds / matches and pausing of the running tournament."""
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
            win.destroy()
            if self._tournament_edit_cb and self._tournament_running:
                self._tournament_edit_cb({"count": count, "auto_pause": auto_var.get(),
                                          "elo": elo})
                saved = load_tournament_settings()
                key = "rr_rounds" if restart["format"] == "rr" else "swiss_matches"
                save_tournament_settings(_save_elo_settings(
                    {**saved, key: count, "auto_pause": auto_var.get()}))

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
                "rr_rounds": counts["rr"], "swiss_matches": counts["swiss"],
                "time": t, "inc": inc, "auto_pause": auto_var.get(),
                "load_two": load_two_var.get(),
            }))
            if extend_var.get() and _extend_games():
                ft = self._finished_tournament
                ft_names = ft["tournament"]["names"]
                ft_elo, _ = _elo_cfg(ft_names, [e["path"] for e in ft["engines"]])
                st = {**ft, "tournament": {**ft["tournament"], "count": count,
                                           "elo": ft_elo},
                      "time": t, "inc": inc, "auto_pause": auto_var.get(),
                      "load_two": load_two_var.get()}
                win.destroy()
                start_cb({"resume": st})
                return
            cfg = {"engines": list(zip(names, sel)), "format": fmt,
                   "count": count, "time": t, "inc": inc,
                   "auto_pause": auto_var.get(), "load_two": load_two_var.get(),
                   "elo": elo}
            win.destroy()
            start_cb(cfg)

        def _continue():
            from tkinter import filedialog
            os.makedirs(TOURNAMENTS_DIR, exist_ok=True)
            path = filedialog.askopenfilename(
                title="Continue tournament", initialdir=TOURNAMENTS_DIR,
                filetypes=[("Tournament", "*.json"), ("All files", "*.*")], parent=win)
            if not path:
                return
            try:
                st = load_tournament_file(path)
            except ValueError as e:
                msg.config(text=str(e))
                return
            st["auto_pause"] = auto_var.get()
            st["load_two"] = load_two_var.get()
            st["autosave"] = path   # keep this file up to date
            win.destroy()
            start_cb({"resume": st})

        if locked:
            # Only the number of rounds / matches, pausing and Elo can be changed
            def _lock(w):
                for ch in w.winfo_children():
                    if ch not in (count_sb, auto_cb, count_lbl, games_lbl, msg,
                                  info_btn, *elo_widgets):
                        try:
                            ch.config(state="disabled", cursor="")
                        except tk.TclError:
                            pass
                    _lock(ch)
            _lock(win)
            _elo_state()
            lb.config(selectbackground="#2a3a10")

        tk.Button(win, text="Continue from file…", font=self._font(9), bg="#3a3a3a",
                  fg="#ffcc44", relief="flat", padx=10, pady=4, activebackground="#555555",
                  activeforeground="#ffdd66", disabledforeground="#555555",
                  cursor="" if restart else "hand2", command=_continue,
                  state="disabled" if restart else "normal",
                  ).grid(row=12, column=0, columnspan=2, sticky="w", pady=(12, 0))

        def _stop():
            win.destroy()
            self._confirm_end_tournament()

        bf = tk.Frame(win, bg=BG)
        bf.grid(row=12, column=2, columnspan=2, sticky="e", pady=(12, 0))
        if restart:   # a tournament is running: Stop ends it (asks to save)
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
            note = ("The tournament is finished: raise the rounds / matches\n"
                    "and Apply to extend it, or Stop to end it.")
        elif locked:
            note = "Engines and time control can only be changed before the first game."
        elif restart:
            note = "Apply restarts the paused tournament with this setup."
        elif self.game_in_progress:
            note = "Starting a tournament stops the current game."
        if note:
            tk.Label(win, text=note, font=self._font(9), fg="#ffaa44", bg=BG,
                     justify="left").grid(row=13, column=0, columnspan=4,
                                          sticky="w", pady=(8, 0))

        win.bind("<Escape>", lambda e: win.destroy())
        win.bind("<Return>", _start)

        win.update_idletasks()
        x = self.root.winfo_rootx() + (self.root.winfo_width()  - win.winfo_reqwidth())  // 2
        y = self.root.winfo_rooty() + (self.root.winfo_height() - win.winfo_reqheight()) // 3
        win.geometry(f"+{max(x, 0)}+{max(y, 0)}")
        win.grab_set()
        win.wait_window()

    def save_tournament_file(self, st: dict, ask: Optional[str] = None) -> Optional[str]:
        """Let the user save a tournament state to a file. With `ask`, first
        ask whether to save at all. Returns the path, or None. Main thread."""
        from tkinter import filedialog, messagebox
        if ask and not messagebox.askyesno("Save tournament", ask, parent=self.root):
            return None
        try:
            os.makedirs(TOURNAMENTS_DIR, exist_ok=True)
        except OSError:
            pass
        stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M")
        path = filedialog.asksaveasfilename(
            title="Save tournament", parent=self.root, initialdir=TOURNAMENTS_DIR,
            initialfile=f"tournament_{stamp}.json", defaultextension=".json",
            filetypes=[("Tournament", "*.json"), ("All files", "*.*")])
        if not path:
            return None
        try:
            write_json_atomic(path, st)
        except OSError as e:
            messagebox.showerror("Save tournament", f"Could not save:\n{e}", parent=self.root)
            return None
        return path
