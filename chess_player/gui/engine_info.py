"""Engine info dialog (name, path, author, Elo) and the engine profile editor."""

import os
import threading
from ..profiles import (LIMIT_KINDS, check_profile_name, delete_profile, load_profile,
                        profile_elo, profile_path, save_profile)
from ..settings import (engine_elo_fixed, engine_removable, load_engine_info,
                        remove_engine_history, save_engine_info)

# Options the profile editor shows as "Limit strength"
_STRENGTH = ("UCI_LimitStrength", "UCI_Elo")


class EngineInfoMixin:
    ELO_MIN, ELO_MAX = 0, 5000

    def _open_engine_info(self, path: str, parent=None) -> bool:
        """Show / edit the info of the engine at `path` (an exe or an engine
        profile). The Elo is fixed (set here) or evaluated (estimated in Elo
        estimate tournaments; read-only here, can be cleared).
        Profiles can be created, edited and deleted from here. Returns True
        if anything changed (the caller refreshes its engine list)."""
        tk = self._tk
        parent = parent or self.root
        BG, FG, DIM = "#1a1a1a", "#cccccc", "#888888"
        info = load_engine_info(path)
        name = os.path.splitext(os.path.basename(path))[0]
        profile = load_profile(path)
        derived_elo = profile_elo(path)
        if profile:   # what the engine reports is recorded for its exe too
            exe_info = load_engine_info(profile["exe"])
            for k in ("uci_name", "uci_author"):
                info[k] = info[k] or exe_info[k]

        win = tk.Toplevel(parent)
        win.title(f"Engine info — {name}")
        win.configure(bg=BG, padx=18, pady=14)
        win.resizable(False, False)
        win.transient(parent)

        ENTRY = dict(font=self._font(10), bg="#2e2e2e", fg="white",
                     insertbackground="white", relief="flat", highlightthickness=1,
                     highlightbackground="#444444", highlightcolor="#55aaff")

        def _row(r, label):
            tk.Label(win, text=label, font=self._font(10), fg=DIM, bg=BG,
                     anchor="nw").grid(row=r, column=0, sticky="nw", padx=(0, 12), pady=3)

        def _value(r, text, fg=FG):
            tk.Label(win, text=text, font=self._font(10), fg=fg, bg=BG, anchor="w",
                     justify="left", wraplength=round(420 * self._scale)
                     ).grid(row=r, column=1, sticky="w", pady=3)

        _row(0, "Name")
        _value(0, name, "white")
        r = 1
        if info["uci_name"] and info["uci_name"] != name:
            _row(r, "Reports as")
            _value(r, info["uci_name"])
            r += 1
        if profile:
            _row(r, "Engine")
            _value(r, profile["exe"])
            r += 1
            _row(r, "Options")
            _value(r, "\n".join(f"{k} = {v}" for k, v in profile["options"].items())
                   or "(engine defaults)")
            r += 1
        else:
            _row(r, "Path")
            _value(r, os.path.abspath(path))
            r += 1

        _row(r, "Author")   # as the engine reports it (UCI 'id author')
        _value(r, info["uci_author"] or "(not reported)",
               FG if info["uci_author"] else DIM)
        r += 1

        # Elo: fixed (a value set here, a reference in Elo estimate
        # tournaments) or evaluated (the estimate from those tournaments).
        # The two values are kept apart: one tab each.
        _row(r, "Elo")
        PANEL, EDGE = "#262626", "#4a4a4a"
        eb = tk.Frame(win, bg=BG)
        eb.grid(row=r, column=1, sticky="w", pady=3)
        tabbar = tk.Frame(eb, bg=BG)
        tabbar.pack(anchor="w")
        body = tk.Frame(eb, bg=PANEL, highlightthickness=1, highlightbackground=EDGE,
                        padx=12, pady=8)
        body.pack(anchor="w", fill="x")
        RO = dict(font=self._font(10), width=7, justify="right", relief="flat",
                  state="readonly", readonlybackground="#222222", fg="#bbbbbb",
                  highlightthickness=1, highlightbackground="#3a3a3a")

        # Fixed: the Elo, editable
        fixed_box = tk.Frame(body, bg=PANEL)
        elo_e = tk.Entry(fixed_box, width=7, justify="right", **ENTRY)
        fixed_value = info["elo_fixed_value"]
        if fixed_value is None:
            fixed_value = derived_elo
        if fixed_value is not None:
            elo_e.insert(0, str(fixed_value))
        elo_e.pack(side="left")

        # Evaluated: the estimate and its games, read-only; Clear forgets them
        est = {"elo": info["elo"], "games": info["elo_games"]}
        eval_box = tk.Frame(body, bg=PANEL)
        est_var, games_var = tk.StringVar(), tk.StringVar()
        tk.Entry(eval_box, textvariable=est_var, **RO).pack(side="left")
        tk.Entry(eval_box, textvariable=games_var, **RO).pack(side="left", padx=(8, 0))
        tk.Label(eval_box, text="games", font=self._font(9), fg=DIM, bg=PANEL
                 ).pack(side="left", padx=(4, 0))

        def _show_est():
            est_var.set("" if est["elo"] is None else str(est["elo"]))
            games_var.set(str(est["games"]))

        def _clear():
            est.update(elo=None, games=0)
            _show_est()

        tk.Button(eval_box, text="Clear", command=_clear, font=self._font(9),
                  bg="#3a3a3a", fg="#aaaaaa", relief="flat", padx=8, pady=0,
                  activebackground="#555555", activeforeground="white", cursor="hand2"
                  ).pack(side="left", padx=(12, 0))
        _show_est()

        mode = [engine_elo_fixed(path)]   # True = fixed
        tabs = {}

        def _show_mode():
            for m, tab in tabs.items():
                on = m == mode[0]
                tab.config(text=("● " if on else "○ ") + ("Fixed" if m else "Evaluated"),
                           bg=PANEL if on else BG, fg="white" if on else DIM,
                           font=self._font(10, "bold" if on else "normal"),
                           highlightbackground=EDGE if on else "#333333")
            fixed_box.pack_forget()
            eval_box.pack_forget()
            (fixed_box if mode[0] else eval_box).pack(anchor="w")

        def _on_mode(m):
            if m == mode[0]:
                return
            mode[0] = m
            # To fixed: start from the estimate, unless an Elo is written
            if m and not elo_e.get().strip() and est["elo"] is not None:
                elo_e.insert(0, str(est["elo"]))
            _show_mode()
            if m:
                elo_e.focus_set()

        for m in (True, False):
            tab = tk.Label(tabbar, text="", padx=12, pady=3, highlightthickness=1,
                           cursor="hand2")
            tab.pack(side="left", padx=(0, 2))
            tab.bind("<Button-1>", lambda e, m=m: _on_mode(m))
            tabs[m] = tab
        _show_mode()
        r += 1

        msg = tk.Label(win, text="", font=self._font(9), fg="#ff5533", bg=BG)
        msg.grid(row=r, column=0, columnspan=2, sticky="w", pady=(4, 0))
        r += 1

        saved = [False]

        def _save(event=None):
            fixed = mode[0]
            txt = elo_e.get().strip()
            value = None
            if txt:
                try:
                    value = int(round(float(txt)))
                    if not self.ELO_MIN <= value <= self.ELO_MAX:
                        raise ValueError
                except ValueError:
                    value = "bad"
            if value == "bad" or (fixed and value is None):
                if not fixed:   # an unused, invalid fixed Elo: forget it
                    value = None
                else:
                    msg.config(text=f"Fixed Elo: a number from {self.ELO_MIN} to "
                                    f"{self.ELO_MAX}.")
                    return
            default_fixed = derived_elo is not None
            save_engine_info(path, {
                "elo": est["elo"], "elo_games": est["games"],
                "elo_fixed": None if fixed == default_fixed else fixed,
                # Equal to the profile's UCI_Elo: keep following it
                "elo_fixed_value": None if value == derived_elo else value})
            saved[0] = True
            win.destroy()

        # Engine profiles
        pf = tk.Frame(win, bg=BG)
        pf.grid(row=r, column=0, columnspan=2, sticky="w", pady=(10, 0))
        SB = dict(font=self._font(9), bg="#3a3a3a", fg="#aaaaaa", relief="flat",
                  padx=10, pady=4, activebackground="#555555",
                  activeforeground="white", cursor="hand2")
        action = [None]

        def _then(what):
            action[0] = what
            win.destroy()

        if profile:
            tk.Button(pf, text="Edit profile…", command=lambda: _then("edit"), **SB
                      ).pack(side="left")
            tk.Button(pf, text="Delete profile", command=lambda: _then("delete"),
                      **{**SB, "fg": "#ff7755"}).pack(side="left", padx=(8, 0))
        else:
            # New profile on a line of its own, above the other buttons
            npf = tk.Frame(win, bg=BG)
            npf.grid(row=r, column=0, columnspan=3, sticky="w", pady=(10, 0))
            tk.Button(npf, text="New profile…", command=lambda: _then("new"), **SB
                      ).pack(side="left")
            tk.Label(npf, text="the engine with its own options, e.g. a limited Elo",
                     font=self._font(9), fg=DIM, bg=BG).pack(side="left", padx=(8, 0))
            r += 1
            pf.grid_configure(row=r)
            if engine_removable(path):   # off the engine lists (file stays)
                tk.Button(pf, text="Remove", command=lambda: _then("remove"),
                          **{**SB, "fg": "#ff7755"}).pack(side="left")

        bf = tk.Frame(win, bg=BG)
        bf.grid(row=r, column=2, sticky="e", pady=(10, 0))
        tk.Button(bf, text="Save", font=self._font(9), bg="#2a4a00", fg="#88ff44",
                  relief="flat", padx=14, pady=4, activebackground="#3a6a00",
                  activeforeground="#aaff66", cursor="hand2", command=_save
                  ).pack(side="left", padx=(0, 8))
        tk.Button(bf, text="Cancel", font=self._font(9), bg="#3a3a3a", fg="#aaaaaa",
                  relief="flat", padx=12, pady=4, activebackground="#555555",
                  activeforeground="white", cursor="hand2", command=win.destroy
                  ).pack(side="left")

        win.bind("<Escape>", lambda e: win.destroy())
        win.bind("<Return>", _save)
        win.update_idletasks()
        x = parent.winfo_rootx() + (parent.winfo_width() - win.winfo_reqwidth()) // 2
        y = parent.winfo_rooty() + (parent.winfo_height() - win.winfo_reqheight()) // 3
        win.geometry(f"+{max(x, 0)}+{max(y, 0)}")
        win.grab_set()
        if mode[0]:
            elo_e.focus_set()
        win.wait_window()
        changed = saved[0]
        if action[0] == "new":
            changed = self._open_profile_editor(path, parent=parent) or changed
        elif action[0] == "edit":
            changed = self._open_profile_editor(profile["exe"], path, parent=parent) or changed
        elif action[0] == "delete":
            from tkinter import messagebox
            if messagebox.askyesno("Delete profile", f"Delete the engine profile "
                                   f"'{name}'?\n\nThe engine itself is not affected.",
                                   parent=parent):
                delete_profile(path)
                changed = True
        elif action[0] == "remove":
            from tkinter import messagebox
            if messagebox.askyesno("Remove engine", f"Remove '{name}' from the engine "
                                   f"lists?\n\nThe engine file is not deleted; add it "
                                   f"again with Browse / Add engine.", parent=parent):
                try:
                    remove_engine_history(path)
                    self.__dict__.setdefault("_removed_engines", set()).add(
                        os.path.abspath(path))
                    changed = True
                except OSError as e:
                    messagebox.showerror("Remove engine", f"Could not remove: {e}",
                                         parent=parent)
        try:   # give the grab back to the dialog we came from
            if parent is not self.root and parent.winfo_exists():
                parent.grab_set()
        except tk.TclError:
            pass
        return changed

    # ── Engine profile editor ──

    def _read_engine_options(self, exe: str, done):
        """Start `exe` once to read its UCI options (cached per exe), then call
        done(options dict or None, error) on the main thread."""
        cache = self.__dict__.setdefault("_engine_opt_cache", {})
        key = os.path.normcase(os.path.abspath(exe))
        if key in cache:
            done(cache[key], None)
            return
        from ..engine import UCIEngine
        box = {}

        def work():
            eng = UCIEngine(exe, os.path.splitext(os.path.basename(exe))[0])
            try:
                eng.start()
                box["opts"] = {n: dict(o) for n, o in eng.options.items()}
            except Exception as e:
                box["err"] = str(e)
            finally:
                try:
                    eng.quit()
                except Exception:
                    pass

        t = threading.Thread(target=work, daemon=True)
        t.start()

        def poll():
            if t.is_alive():
                self.root.after(50, poll)
                return
            if "opts" in box:
                cache[key] = box["opts"]
            done(box.get("opts"), box.get("err"))

        poll()

    def _open_profile_editor(self, exe: str, path: str = None, parent=None) -> bool:
        """Create (path None) or edit the engine profile at `path` for the
        engine `exe`. Only options that differ from the engine's defaults are
        saved. Returns True if saved."""
        tk = self._tk
        parent = parent or self.root
        BG, FG, DIM = "#1a1a1a", "#cccccc", "#888888"
        prof = load_profile(path) if path else None
        values = {k.lower(): v for k, v in (prof["options"] if prof else {}).items()}
        base = os.path.splitext(os.path.basename(exe))[0]

        win = tk.Toplevel(parent)
        win.title("Edit engine profile" if path else "New engine profile")
        win.configure(bg=BG, padx=18, pady=14)
        win.resizable(False, True)
        win.transient(parent)
        ENTRY = dict(font=self._font(10), bg="#2e2e2e", fg="white",
                     insertbackground="white", relief="flat", highlightthickness=1,
                     highlightbackground="#444444", highlightcolor="#55aaff",
                     disabledbackground="#222222", disabledforeground="#888888")
        CB = dict(font=self._font(10), fg=FG, bg=BG, selectcolor="#2e2e2e",
                  activebackground=BG, activeforeground="white", cursor="hand2")

        top = tk.Frame(win, bg=BG)
        top.pack(fill="x")
        tk.Label(top, text="Name", font=self._font(10), fg=DIM, bg=BG
                 ).grid(row=0, column=0, sticky="w", padx=(0, 12), pady=3)
        name_var = tk.StringVar(value=os.path.splitext(os.path.basename(path))[0]
                                if path else f"{base} profile")
        name_e = tk.Entry(top, textvariable=name_var, width=30, **ENTRY)
        name_e.grid(row=0, column=1, sticky="w", pady=3)
        if path:   # saved tournaments and history refer to the profile by name
            name_e.config(state="disabled")
        tk.Label(top, text="Engine", font=self._font(10), fg=DIM, bg=BG
                 ).grid(row=1, column=0, sticky="w", padx=(0, 12), pady=3)
        tk.Label(top, text=os.path.abspath(exe), font=self._font(10), fg=FG, bg=BG,
                 anchor="w").grid(row=1, column=1, sticky="w", pady=3)
        # Row 2: "Limit strength", added by _build() if the engine supports it
        # Search limit: instead of the clock, the engine searches to a fixed
        # depth / number of nodes / time per move (moves at once, weaker)
        tk.Label(top, text="Search limit", font=self._font(10), fg=DIM, bg=BG
                 ).grid(row=3, column=0, sticky="w", padx=(0, 12), pady=3)
        lf = tk.Frame(top, bg=BG)
        lf.grid(row=3, column=1, sticky="w", pady=3)
        NONE = "None (the clock)"
        labels = {k: lab for k, (lab, _) in LIMIT_KINDS.items()}
        old_limit = prof.get("limit") if prof else None
        limit_var = tk.StringVar(value=labels[old_limit["kind"]] if old_limit else NONE)
        lom = tk.OptionMenu(lf, limit_var, NONE, *labels.values())
        lom.config(font=self._font(9), bg="#2a2a2a", fg=FG, relief="flat",
                   activebackground="#3a3a3a", activeforeground=FG, highlightthickness=0)
        lom["menu"].config(bg="#2a2a2a", fg=FG, font=self._font(9))
        lom.pack(side="left")
        limit_e = tk.Entry(lf, width=8, justify="right", **ENTRY)
        limit_e.insert(0, str(old_limit["value"]) if old_limit else "")
        limit_e.pack(side="left", padx=(6, 6))
        limit_unit = tk.Label(lf, text="", font=self._font(9), fg=DIM, bg=BG)
        limit_unit.pack(side="left")

        def _limit_shown(*_):
            kind = next((k for k, lab in labels.items() if lab == limit_var.get()), None)
            limit_e.config(state="normal" if kind else "disabled")
            limit_unit.config(text=LIMIT_KINDS[kind][1] if kind else "")
        limit_var.trace_add("write", _limit_shown)
        _limit_shown()

        body = tk.Frame(win, bg=BG)
        body.pack(fill="both", expand=True, pady=(8, 0))
        status = tk.Label(body, text="Reading the engine's options…", font=self._font(9),
                          fg=DIM, bg=BG)
        status.pack(anchor="w")
        msg = tk.Label(win, text="", font=self._font(9), fg="#ff5533", bg=BG,
                       justify="left")
        msg.pack(anchor="w", pady=(6, 0))

        getters = {}     # option name -> function returning its value (str)
        defaults = {}
        strength = {}    # "on": BooleanVar, "elo": Entry, "min", "max"
        auto_name = [not path]   # follow the Elo until the name is edited
        result = [False]

        def _suggest(*_):
            if auto_name[0] and strength:
                on = strength["on"].get()
                elo = strength["elo"].get().strip()
                name_var.set(f"{base} {elo}" if on and elo else f"{base} profile")

        name_e.bind("<Key>", lambda e: auto_name.__setitem__(0, False))

        def _build(opts, err):
            if not win.winfo_exists():
                return
            if opts is None:
                status.config(text=f"Could not read the engine's options: {err}",
                              fg="#ff5533")
                return
            status.destroy()
            names = {n.lower(): n for n in opts}
            # Limit strength (to an Elo)
            if all(s.lower() in names for s in _STRENGTH):
                ls, ue = names["uci_limitstrength"], names["uci_elo"]
                o = opts[ue]
                lo = int(o["min"]) if o["min"] not in (None, "") else 0
                hi = int(o["max"]) if o["max"] not in (None, "") else 5000
                on = tk.BooleanVar(value=values.get("uci_limitstrength",
                                                    "").lower() == "true" or not path)
                tk.Checkbutton(top, text="Limit strength", variable=on, bd=0, padx=0,
                               command=_suggest, **CB
                               ).grid(row=2, column=0, sticky="w", padx=(0, 12), pady=3)
                sf = tk.Frame(top, bg=BG)
                sf.grid(row=2, column=1, sticky="w", pady=3)
                elo_e = tk.Entry(sf, width=6, justify="right", **ENTRY)
                elo_e.insert(0, values.get("uci_elo", str(max(lo, min(hi, 1500)))))
                elo_e.pack(side="left", padx=(0, 6))
                elo_e.bind("<KeyRelease>", _suggest)
                tk.Label(sf, text=f"({lo}–{hi})", font=self._font(9), fg=DIM, bg=BG
                         ).pack(side="left")
                lf.lift()   # Tab goes to the search limit after these
                strength.update(on=on, elo=elo_e, min=lo, max=hi, names=(ls, ue))
                _suggest()

            other = [n for n, o in opts.items() if o["type"] != "button"
                     and n.lower() not in ("uci_limitstrength", "uci_elo")]
            if not other:
                return
            tk.Label(body, text="Other options (only changes from the default are saved):",
                     font=self._font(9), fg=DIM, bg=BG).pack(anchor="w")
            box = tk.Frame(body, bg="#111111")
            box.pack(fill="both", expand=True, pady=(2, 0))
            cv = tk.Canvas(box, bg="#111111", highlightthickness=0,
                           height=round(220 * self._scale))
            vsb = tk.Scrollbar(box, command=cv.yview)
            inner = tk.Frame(cv, bg="#111111")
            inner.bind("<Configure>", lambda e: cv.config(scrollregion=cv.bbox("all"),
                                                          width=inner.winfo_reqwidth()))
            cv.create_window((0, 0), window=inner, anchor="nw")
            cv.config(yscrollcommand=vsb.set)
            vsb.pack(side="right", fill="y")
            cv.pack(side="left", fill="both", expand=True)
            win.bind("<MouseWheel>", lambda e: cv.yview_scroll(int(-e.delta / 120), "units"))
            OB = "#111111"
            for k, n in enumerate(other):
                o = opts[n]
                cur = values.get(n.lower(), o["default"] if o["default"] is not None else "")
                defaults[n] = o["default"] if o["default"] is not None else ""
                tk.Label(inner, text=n, font=self._font(9), fg=FG, bg=OB, anchor="w"
                         ).grid(row=k, column=0, sticky="w", padx=(8, 12), pady=2)
                if o["type"] == "check":
                    v = tk.BooleanVar(value=str(cur).lower() == "true")
                    tk.Checkbutton(inner, variable=v, bg=OB, selectcolor="#2e2e2e",
                                   activebackground=OB, cursor="hand2"
                                   ).grid(row=k, column=1, sticky="w")
                    getters[n] = lambda v=v: "true" if v.get() else "false"
                    defaults[n] = str(defaults[n]).lower()
                elif o["type"] == "combo" and o["var"]:
                    v = tk.StringVar(value=cur)
                    om = tk.OptionMenu(inner, v, *o["var"])
                    om.config(font=self._font(9), bg="#2a2a2a", fg=FG, relief="flat",
                              activebackground="#3a3a3a", activeforeground=FG,
                              highlightthickness=0)
                    om["menu"].config(bg="#2a2a2a", fg=FG, font=self._font(9))
                    om.grid(row=k, column=1, sticky="w")
                    getters[n] = v.get
                else:   # spin / string
                    e = tk.Entry(inner, width=10 if o["type"] == "spin" else 24,
                                 **{**ENTRY, "font": self._font(9)})
                    e.insert(0, cur)
                    e.grid(row=k, column=1, sticky="w", padx=(0, 8), pady=1)
                    getters[n] = lambda e=e: e.get().strip()
                    if o["type"] == "spin":
                        rng = f"{o['min']}–{o['max']}" if o["min"] not in (None, "") else ""
                        tk.Label(inner, text=rng, font=self._font(8), fg=DIM, bg=OB
                                 ).grid(row=k, column=2, sticky="w", padx=(0, 8))
                        o_ = o

                        def _check(n=n, e=e, o=o_):
                            try:
                                x = int(e.get().strip())
                            except ValueError:
                                return f"{n}: enter a whole number"
                            if (o["min"] not in (None, "") and x < int(o["min"])) or \
                               (o["max"] not in (None, "") and x > int(o["max"])):
                                return f"{n}: must be {o['min']}–{o['max']}"
                            return None
                        getters[n]._check = _check
            win.update_idletasks()
            _center()

        def _save(event=None):
            if not getters and not strength:
                return   # options not read (yet)
            name = name_var.get().strip()
            err = check_profile_name(name)
            if err:
                msg.config(text=err)
                return
            new_path = profile_path(name)
            if not path and os.path.exists(new_path):
                msg.config(text=f"A profile named '{name}' already exists.")
                return
            options = {}
            if strength and strength["on"].get():
                try:
                    elo = int(strength["elo"].get().strip())
                    if not strength["min"] <= elo <= strength["max"]:
                        raise ValueError
                except ValueError:
                    msg.config(text=f"Elo must be {strength['min']}–{strength['max']}.")
                    return
                ls, ue = strength["names"]
                options[ls] = "true"
                options[ue] = str(elo)
            for n, get in getters.items():
                check = getattr(get, "_check", None)
                if check and check():
                    msg.config(text=check())
                    return
                val = get()
                if str(val) != str(defaults[n]):
                    options[n] = val
            limit = None
            kind = next((k for k, (lab, _) in LIMIT_KINDS.items()
                         if lab == limit_var.get()), None)
            if kind:
                try:
                    value = int(limit_e.get().strip())
                    if value <= 0:
                        raise ValueError
                except ValueError:
                    msg.config(text=f"{LIMIT_KINDS[kind][0]}: enter a whole number above 0.")
                    return
                limit = {"kind": kind, "value": value}
            try:
                save_profile(name, exe, options, limit)
            except OSError as e:
                msg.config(text=f"Could not save: {e}")
                return
            result[0] = True
            win.destroy()

        bf = tk.Frame(win, bg=BG)
        bf.pack(anchor="e", pady=(10, 0))
        tk.Button(bf, text="Save", font=self._font(9), bg="#2a4a00", fg="#88ff44",
                  relief="flat", padx=14, pady=4, activebackground="#3a6a00",
                  activeforeground="#aaff66", cursor="hand2", command=_save
                  ).pack(side="left", padx=(0, 8))
        tk.Button(bf, text="Cancel", font=self._font(9), bg="#3a3a3a", fg="#aaaaaa",
                  relief="flat", padx=12, pady=4, activebackground="#555555",
                  activeforeground="white", cursor="hand2", command=win.destroy
                  ).pack(side="left")
        win.bind("<Escape>", lambda e: win.destroy())
        win.bind("<Return>", _save)

        def _center():
            win.update_idletasks()
            x = parent.winfo_rootx() + (parent.winfo_width() - win.winfo_reqwidth()) // 2
            y = parent.winfo_rooty() + (parent.winfo_height() - win.winfo_reqheight()) // 3
            win.geometry(f"+{max(x, 0)}+{max(y, 0)}")

        _center()
        win.grab_set()
        self._read_engine_options(exe, _build)
        win.wait_window()
        return result[0]
