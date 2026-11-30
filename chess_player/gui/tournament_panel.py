"""Tournament panel (standings, results) and tournament mode of the window."""

import chess
from typing import Optional
from ..formatting import fmt_time
from ..settings import load_gui_settings, save_gui_settings



class TournamentPanelMixin:
    # ── Tournament panel (right of the graph) ──

    TW   = 380         # tournament panel width (px)
    TW_ELO = 56        # extra width for the Elo column
    T_BG = "#161616"
    # Elo graph line colors, in engine order (categorical, for a dark surface);
    # engines beyond the eighth reuse them with dashed lines
    ELO_COLORS = ("#338ced", "#e76624", "#00a888", "#d28e05",
                  "#e24d8b", "#0aac23", "#9887ef", "#eb6263")

    def _build_tournament_panel(self, parent):
        tk, BG = self._tk, self.T_BG
        p = tk.Frame(parent, bg=BG, width=self.TW)
        p.pack_propagate(False)   # size is set by _layout()
        self._tpanel = p
        self._tpanel_shown = False
        self._t_elo = False   # the shown tournament estimates Elo

        hdr = tk.Frame(p, bg=BG)
        hdr.pack(fill="x", padx=10, pady=(8, 2))
        self._t_title = tk.Label(hdr, text="Tournament", font=self._font(11, "bold"),
                                 fg="white", bg=BG, anchor="w")
        self._t_title.pack(side="left")
        self._t_close = tk.Label(hdr, text="✕", font=self._font(10, family="Segoe UI Symbol"),
                                 fg="#444444", bg=BG)
        self._t_close.pack(side="right")
        self._t_close.bind("<Button-1>", lambda e: self._close_tournament_panel())

        self._t_info = tk.Label(p, text="", font=self._font(9), fg="#aaaaaa",
                                bg=BG, anchor="w", justify="left")
        self._t_info.pack(fill="x", padx=10)

        TXT = dict(font=self._font(9), bg="#111111", fg="#cccccc", relief="flat",
                   wrap="none", padx=6, pady=4, cursor="arrow", highlightthickness=0,
                   state="disabled")
        # The table's box is sized in pixels after each render: lines with a
        # pawn glyph are taller than a Text widget's line-based height allows
        self._t_table_box = tk.Frame(p, bg="#111111", height=60)
        self._t_table_box.pack_propagate(False)
        self._t_table_box.pack(fill="x", padx=10, pady=(6, 0))
        self._t_table = tk.Text(self._t_table_box, height=3, **TXT)
        self._t_table.pack(fill="both", expand=True)

        # Elo: note on fixed ratings, graph toggle and the graph (Elo only)
        self._t_elo_box = eb = tk.Frame(p, bg=BG)
        ebar = tk.Frame(eb, bg=BG)
        ebar.pack(fill="x")
        self._t_elo_note = tk.Label(ebar, text="", font=self._font(8), fg="#777777",
                                    bg=BG, anchor="w")
        self._t_elo_note.pack(side="left")
        self._t_elo_graph_var = tk.BooleanVar(
            value=bool(load_gui_settings().get("elo_graph", False)))
        tk.Checkbutton(ebar, text="Show Elo graph", variable=self._t_elo_graph_var,
                       font=self._font(8), fg="#aaaaaa", bg=BG, selectcolor="#2e2e2e",
                       activebackground=BG, activeforeground="white", cursor="hand2",
                       highlightthickness=0, bd=0, command=self._toggle_elo_graph
                       ).pack(side="right")
        self._t_elo_cv = tk.Canvas(eb, bg="#111111", highlightthickness=0, height=150)
        self._t_elo_cv.bind("<Configure>", lambda e: self._draw_elo_graph())
        self._t_elo_cv.bind("<Motion>", self._elo_hover)
        self._t_elo_cv.bind("<Leave>", lambda e: (self._t_elo_cv.delete("hover"),
                                                  self._hide_tip()))
        self._t_elo_data = None

        self._t_recent_lbl = tk.Label(p, text="Recent results", font=self._font(9, "bold"),
                                      fg="#777777", bg=BG, anchor="w")
        self._t_recent_lbl.pack(fill="x", padx=10, pady=(10, 2))
        rf = tk.Frame(p, bg=BG)
        rf.pack(fill="both", expand=True, padx=10, pady=(0, 10))
        sb = tk.Scrollbar(rf)
        self._t_results = tk.Text(rf, **TXT)
        self._t_results.pack(side="left", fill="both", expand=True)
        sb.config(command=self._t_results.yview)

        # Show the scrollbar only when the results don't fit
        sb_shown = [False]

        def _yscroll(first, last):
            sb.set(first, last)
            need = float(first) > 0.0 or float(last) < 1.0
            if need != sb_shown[0]:
                sb_shown[0] = need
                if need:
                    sb.pack(side="right", fill="y", before=self._t_results)
                else:
                    sb.pack_forget()

        self._t_results.config(yscrollcommand=_yscroll)

        for t in (self._t_table, self._t_results):
            t.tag_config("hdr",     foreground="#777777")
            t.tag_config("playing", foreground="#88ff44")
            t.tag_config("leader",  foreground="#ffcc44")
            t.tag_config("dim",     foreground="#666666")
            t.tag_config("win",     foreground="#ffffff")
            t.tag_config("draw",    foreground="#aaaaaa")
            t.tag_config("side_w",  foreground="#ffffff",
                         font=self._font(12, family="Segoe UI Symbol"))
            t.tag_config("side_b",  foreground="#ffffff",
                         font=self._font(12, family="Segoe UI Symbol"))

    def _show_tournament_panel(self):
        if not self._tpanel_shown:
            self._tpanel_shown = True
            self._update_min_size()
            self._layout()

    def _close_tournament_panel(self):
        if self._tournament_running or not self._tpanel_shown:
            return
        self._tpanel_shown = False
        self._last_tournament_snap = None
        self._update_min_size()
        self._layout()

    def _pawn_marker(self, white: bool, font=None):
        """Small pawn image sized to the text of `font` (default: the standings
        font): solid white for White, black with a white outline for Black (so
        both read clearly on the dark background). None without PIL / pieces.png."""
        if not self._piece_src:
            return None
        h = max(8, (font or self._font(9)).metrics("linespace") - 1)
        key = (white, h)
        cache = self.__dict__.setdefault("_pawn_marks", {})
        if key in cache:
            return cache[key]
        from PIL import ImageTk
        from .board import piece_silhouette
        shape = self._piece_src[(chess.PAWN, True)].getchannel("A")
        img = piece_silhouette(shape, white, h - 2)   # 1 px margin for the outline
        cache[key] = ImageTk.PhotoImage(img)
        return cache[key]

    def _set_name_label(self, lbl, name: str, white: bool, font=None):
        """Show `name` with a White/Black pawn image (glyph without PIL)."""
        img = self._pawn_marker(white, font or self._font(13, "bold"))
        if img:
            lbl.config(text=f" {name}", image=img, compound="left")
            lbl._pawn_img = img   # keep a reference
        else:
            lbl.config(text=f"{'♙' if white else '♟'} {name}", image="")

    # ── Tooltips for engine names shortened to fit a column ──

    def _insert_name(self, t, name: str, width: int, tags=()):
        """Insert `name` padded to `width` chars. A longer name is cut off with
        '…' and shows the full name in a tooltip on hover."""
        tags = tuple(tags) if isinstance(tags, (tuple, list)) else ((tags,) if tags else ())
        if len(name) <= width:
            t.insert("end", f"{name:<{width}}", tags)
            return
        self._tip_seq = getattr(self, "_tip_seq", 0) + 1
        tip = f"nametip{self._tip_seq}"
        t.tag_bind(tip, "<Enter>", lambda e, n=name: self._show_tip(e, n))
        t.tag_bind(tip, "<Motion>", lambda e: self._move_tip(e))
        t.tag_bind(tip, "<Leave>", lambda e: self._hide_tip())
        t.insert("end", name[:width - 1] + "…", tags + (tip,))

    def _clear_name_tips(self, t):
        self._hide_tip()
        for tag in t.tag_names():
            if tag.startswith("nametip"):
                t.tag_delete(tag)

    def _show_tip(self, event, text: str):
        self._hide_tip()
        tk = self._tk
        tip = tk.Toplevel(self.root)
        tip.overrideredirect(True)
        tip.attributes("-topmost", True)
        tk.Label(tip, text=text, font=self._font(9), fg="#eeeeee", bg="#333333",
                 padx=6, pady=2, relief="solid", bd=1, justify="left").pack()
        self._tip = tip
        self._move_tip(event)

    def _move_tip(self, event):
        tip = getattr(self, "_tip", None)
        if tip is not None:
            tip.geometry(f"+{event.x_root + 12}+{event.y_root + 16}")

    def _hide_tip(self):
        tip = getattr(self, "_tip", None)
        if tip is not None:
            self._tip = None
            try:
                tip.destroy()
            except Exception:
                pass

    def _fit_table_height(self, lines: int):
        t = self._t_table
        pad = 2 * int(t.cget("pady")) + 4
        px = None
        try:
            t.update_idletasks()
            n = t.count("1.0", "end", "ypixels")
            px = n[0] if isinstance(n, tuple) else n
        except Exception:
            pass
        if not px:
            px = lines * self._font(9).metrics("linespace") * 1.4
        cap = 15 * self._font(9).metrics("linespace") * 1.4   # scroll beyond ~14 rows
        self._t_table_box.config(height=int(min(px, cap)) + pad)

    def _render_tournament(self, snap: dict):
        """Draw a Tournament.snapshot() in the panel."""
        self._show_tournament_panel()
        self._last_tournament_snap = snap
        status, rows = snap["status"], snap["rows"]
        self._t_title.config(text=snap["title"])

        lines = [f"{snap['progress']}   ·   {snap['tc']}"]
        color = "#aaaaaa"
        if status == "starting":
            lines.append("Starting engines…")
        elif status == "running" and snap["current"]:
            lines.append(f"Now: ♙ {snap['current'][0]} – ♟ {snap['current'][1]}")
        elif status == "finished":
            winners = [r["name"] for r in rows if r["rank"] == 1]
            lines.append(("Winner: " if len(winners) == 1 else "Shared 1st: ")
                         + ", ".join(winners))
            color = "#ffcc44"
        elif status == "stopped":
            lines.append("Stopped")
            color = "#ff7755"
        self._t_info.config(text="\n".join(lines), fg=color)

        # Standings
        # Engines in the current game are green, with a pawn of their color
        # in the second column: ♙ = White, ♟ = Black
        playing = {}
        if snap["current"]:
            playing = {snap["current"][0]: "W", snap["current"][1]: "B"}
        t = self._t_table
        t.config(state="normal", cursor="arrow")
        t.delete("1.0", "end")
        self._clear_name_tips(t)
        for tag in t.tag_names():
            if tag.startswith("row_"):
                t.tag_delete(tag)
        # The pawn marker is an image (or a glyph without PIL), not a Consolas
        # character, so a tab stop after it keeps the columns aligned
        f_txt = self._font(9)
        marks = {s: self._pawn_marker(s == "W") for s in ("W", "B")}
        if marks["W"]:
            mark_w = marks["W"].width()
        else:
            mark_w = self._font(12, family="Segoe UI Symbol").measure("♟")
        tab = f_txt.measure("99 ") + mark_w + f_txt.measure(" ")
        t.config(tabs=(tab,))
        elo = snap.get("elo")
        self._set_elo_mode(bool(elo))
        t.insert("end", f"{'#':>2}\t{'Engine':<17} {'G':>2} {'W':>2} {'D':>2} "
                        f"{'L':>2} {'Pts':>5} {'SB':>6}"
                        + (f" {'Elo':>5}" if elo else ""), "hdr")
        for r in rows:
            side = playing.get(r["name"])
            if side:
                tag = "playing"
            elif status == "finished" and r["rank"] == 1:
                tag = "leader"
            else:
                tag = ()
            t.insert("end", f"\n{r['rank']:>2} ", tag)
            if side and marks[side]:
                t.image_create("end", image=marks[side], align="center")
            elif side:
                t.insert("end", "♙" if side == "W" else "♟",
                         "side_w" if side == "W" else "side_b")
            t.insert("end", "\t", tag)
            self._insert_name(t, r["name"], 17, tag)
            t.insert("end", f" {r['games']:>2} {r['wins']:>2} "
                            f"{r['draws']:>2} {r['losses']:>2} {r['points']:>5g} "
                            f"{r['sb']:>6.2f}", tag)
            if elo:
                t.insert("end", f" {r['elo']:>5}", tag)
                if r["elo_fixed"]:
                    t.insert("end", "*", "dim")
            # Click a row for the engine's matches
            line = int(t.index("end-1c").split(".")[0])
            rt = f"row_{r['idx']}"
            t.tag_add(rt, f"{line}.0", f"{line}.end")
            t.tag_bind(rt, "<Button-1>", lambda e, n=r["name"]: self._open_engine_matches(n))
            t.tag_bind(rt, "<Enter>", lambda e: self._t_table.config(cursor="hand2"))
            t.tag_bind(rt, "<Leave>", lambda e: self._t_table.config(cursor="arrow"))
        t.config(state="disabled")
        self._fit_table_height(len(rows) + 1)
        if elo:
            self._t_elo_note.config(
                text="* known Elo, kept fixed" if any(elo["fixed"]) else
                f"start {elo['initial']:g}, max change {elo['k']:g}/game")
            self._t_elo_data = elo
            self._draw_elo_graph()

        # Results, newest first
        t = self._t_results
        t.config(state="normal")
        t.delete("1.0", "end")
        self._clear_name_tips(t)
        if not snap["results"]:
            t.insert("end", "No games finished yet", "dim")
        for k, e in enumerate(snap["results"]):
            if k:
                t.insert("end", "\n")
            t.insert("end", f"R{e['round']:<3}", "dim")
            if e["type"] == "bye":
                self._insert_name(t, e["name"], 14)
                t.insert("end", " ")
                t.insert("end", "bye (+1)", "dim")
                continue
            res = e["result"].replace("1/2", "½")
            self._insert_name(t, e["white"], 14)
            t.insert("end", " ")
            t.insert("end", f"{res:^5}", "draw" if "½" in res else "win")
            t.insert("end", " ")
            self._insert_name(t, e["black"], 14)
            t.insert("end", " ")
            t.insert("end", e["reason"], "dim")
        t.config(state="disabled")
        t.yview_moveto(0.0)

    # ── Matches of one engine (click its row in the standings) ──

    def _open_engine_matches(self, name: str):
        snap = self._last_tournament_snap
        if not snap:
            return
        tk = self._tk
        BG = "#1a1a1a"
        row = next((r for r in snap["rows"] if r["name"] == name), None)
        if row is None:
            return
        elo = snap.get("elo")
        games = [e for e in reversed(snap["results"])   # oldest first
                 if (e["type"] == "bye" and e["name"] == name) or
                 (e["type"] == "game" and name in (e["white"], e["black"]))]

        win = tk.Toplevel(self.root)
        win.title(f"Matches — {name}")
        win.configure(bg=BG, padx=14, pady=12)
        win.transient(self.root)
        tk.Label(win, text=name, font=self._font(12, "bold"), fg="white", bg=BG,
                 anchor="w").pack(fill="x")
        info = (f"Rank {row['rank']} · {row['points']:g} pts · "
                f"+{row['wins']} ={row['draws']} -{row['losses']}")
        if elo:
            i = elo["names"].index(name)
            start, now = elo["history"][0][i], elo["history"][-1][i]
            info += (f" · Elo {now:.0f} (fixed)" if elo["fixed"][i] else
                     f" · Elo {now:.0f} ({now - start:+.0f} from {start:.0f})")
        tk.Label(win, text=info, font=self._font(9), fg="#aaaaaa", bg=BG,
                 anchor="w").pack(fill="x", pady=(0, 8))

        tf = tk.Frame(win, bg="#111111")
        tf.pack(fill="both", expand=True)
        t = tk.Text(tf, font=self._font(9), bg="#111111", fg="#cccccc", relief="flat",
                    wrap="none", padx=8, pady=6, highlightthickness=0, cursor="arrow",
                    height=min(22, len(games) + 3))
        sb = tk.Scrollbar(tf, command=t.yview)
        t.config(yscrollcommand=sb.set)
        if len(games) > 19:
            sb.pack(side="right", fill="y")
        t.pack(side="left", fill="both", expand=True)
        for tag, color in (("hdr", "#777777"), ("dim", "#666666"), ("win", "#88ff44"),
                           ("loss", "#ff7755"), ("draw", "#aaaaaa"), ("up", "#88ff44"),
                           ("down", "#ff7755"), ("now", "#ffcc44")):
            t.tag_config(tag, foreground=color)

        W = max([8] + [len(e["black"] if e.get("white") == name else e.get("white", ""))
                       for e in games if e["type"] == "game"])
        W = min(W, 24)
        hdr = f"{'Rnd':<4} {'Col':<4} {'Opponent':<{W}} {'Result':<7} {'Reason':<10}"
        if elo:
            hdr += f" {'Opp Elo':>7} {'Elo ±':>7} {'Elo':>5}"
        t.insert("end", hdr, "hdr")
        if not games:
            t.insert("end", "\nNo games finished yet", "dim")
        for e in games:
            t.insert("end", f"\n{'R' + str(e['round']):<4} ")
            if e["type"] == "bye":
                t.insert("end", f"{'':<4} {'—':<{W}} ", "dim")
                t.insert("end", f"{'bye':<7} {'+1 point':<10}", "dim")
                continue
            white = e["white"] == name
            opp = e["black"] if white else e["white"]
            opp = opp if len(opp) <= W else opp[:W - 1] + "…"
            res = e["result"]
            if res == "1/2-1/2":
                txt, tag = "Draw", "draw"
            elif (res == "1-0") == white:
                txt, tag = "Won", "win"
            else:
                txt, tag = "Lost", "loss"
            t.insert("end", f"{'W' if white else 'B':<4} {opp:<{W}} ")
            t.insert("end", f"{txt:<7}", tag)
            t.insert("end", f" {e['reason']:<10}", "dim")
            if elo and e.get("elo"):
                dw, db, rw, rb = e["elo"]
                d, mine, theirs = (dw, rw, rb) if white else (db, rb, rw)
                t.insert("end", f" {theirs:>7.0f} ")
                if abs(d) < 0.05:
                    t.insert("end", f"{'0':>7}", "dim")
                else:
                    t.insert("end", f"{d:>+7.1f}", "up" if d > 0 else "down")
                t.insert("end", f" {mine + d:>5.0f}")
        cur = snap.get("current")
        if cur and name in cur:
            opp = cur[1] if cur[0] == name else cur[0]
            t.insert("end", f"\n{'now':<4} {'W' if cur[0] == name else 'B':<4} "
                            f"{opp[:W]:<{W}} playing…", "now")
        t.config(state="disabled", width=len(hdr) + 1)
        if elo:
            tk.Label(win, text="Opp Elo: the opponent's rating before the game · "
                               "Elo: this engine's rating after it",
                     font=self._font(8), fg="#777777", bg=BG, anchor="w"
                     ).pack(fill="x", pady=(6, 0))
        tk.Button(win, text="Close", font=self._font(9), bg="#3a3a3a", fg="#aaaaaa",
                  relief="flat", padx=12, pady=4, activebackground="#555555",
                  activeforeground="white", cursor="hand2", command=win.destroy
                  ).pack(anchor="e", pady=(10, 0))
        win.bind("<Escape>", lambda e: win.destroy())
        t.see("end")
        self._center_dialog(win)
        win.focus_set()

    # ── Elo column and graph ──

    def _set_elo_mode(self, on: bool):
        """Widen the panel for the Elo column and show the Elo box below the
        standings while the shown tournament estimates Elo."""
        if on == self._t_elo:
            return
        self._t_elo = on
        if on:
            self._t_elo_box.pack(fill="x", padx=10, pady=(4, 0), before=self._t_recent_lbl)
            self._show_elo_graph(self._t_elo_graph_var.get())
        else:
            self._t_elo_box.pack_forget()
            self._t_elo_data = None
        self._update_min_size()
        self._layout()

    def _show_elo_graph(self, on: bool):
        if on:
            self._t_elo_cv.pack(fill="x", pady=(2, 0))
            self._draw_elo_graph()
        else:
            self._t_elo_cv.pack_forget()

    def _toggle_elo_graph(self):
        on = self._t_elo_graph_var.get()
        save_gui_settings({"elo_graph": on})
        self._show_elo_graph(on)

    def _elo_color(self, i: int):
        """(color, dash) of engine i's line."""
        n = len(self.ELO_COLORS)
        return self.ELO_COLORS[i % n], (() if i < n else (5, 3))

    def _draw_elo_graph(self):
        """Elo after each round (x) per engine, with a legend below."""
        c, e = self._t_elo_cv, self._t_elo_data
        if not e or not self._t_elo_graph_var.get():
            return
        W = c.winfo_width()
        if W < 60:
            return
        k = self._scale
        f = self._font(8)
        lh = f.metrics("linespace")
        names, hist = e["names"], e["history"]
        c.delete("all")

        # Legend layout: entries flow left to right, highest current Elo first
        # (colors stay with the engine)
        SW = round(16 * k)   # swatch length
        legend, x, y = [], 8, 0
        for i in sorted(range(len(names)), key=lambda i: (-hist[-1][i], i)):
            name = names[i]
            label = name[:16] + ("…" if len(name) > 16 else "") + ("*" if e["fixed"][i] else "")
            w = SW + 4 + f.measure(label) + 12
            if x + w > W - 4 and x > 8:
                x, y = 8, y + lh + 2
            legend.append((i, label, x, y))
            x += w
        leg_h = y + lh + 6

        ML, MR, MT = f.measure("0000") + 12, 10, round(10 * k)
        MB = lh + 8   # x labels
        PH = round(120 * k)
        H = MT + PH + MB + leg_h
        if int(c.cget("height")) != H:
            c.config(height=H)   # redrawn by <Configure>
        pw = max(10, W - ML - MR)
        vals = [v for row in hist for v in row]
        lo, hi = min(vals), max(vals)
        if hi - lo < 50:
            mid = (hi + lo) / 2
            lo, hi = mid - 25, mid + 25
        step = next((s for s in (10, 20, 25, 50, 100, 200, 250, 500, 1000)
                     if PH * s / (hi - lo) >= lh * 1.6), 2000)
        lo = (lo // step) * step
        hi = -(-hi // step) * step
        R = len(hist) - 1   # rounds played

        def gx(r):
            return ML + (pw * r / R if R else pw / 2)

        def gy(v):
            return MT + PH * (1 - (v - lo) / (hi - lo))

        self._elo_geom = (ML, pw, R, gx, gy)
        # Gridlines and y labels
        v = lo
        while v <= hi + 1e-9:
            y = gy(v)
            c.create_line(ML, y, ML + pw, y, fill="#333333", dash=(2, 3))
            c.create_text(ML - 5, y, text=f"{v:g}", fill="#9a9a9a", font=f, anchor="e")
            v += step
        # x labels: rounds, spaced at least ~3 digits apart
        xstep = next((s for s in (1, 2, 5, 10, 20, 50, 100, 200, 500)
                      if not R or pw * s / R >= f.measure("000") + 6), 1000)
        for r in range(0, R + 1, xstep):
            c.create_text(gx(r), MT + PH + 4, text=str(r), fill="#9a9a9a", font=f,
                          anchor="n")
        c.create_rectangle(ML, MT, ML + pw, MT + PH, outline="#3a3a3a")

        # One line per engine
        for i in range(len(names)):
            color, dash = self._elo_color(i)
            pts = [coord for r in range(R + 1) for coord in (gx(r), gy(hist[r][i]))]
            if R:
                c.create_line(*pts, fill=color, width=2, dash=dash)
            else:
                x0, y0 = pts
                c.create_oval(x0 - 4, y0 - 4, x0 + 4, y0 + 4, fill=color, outline="")

        # Legend (text in the text color; the swatch carries the identity)
        ly0 = MT + PH + MB
        for i, label, x, y in legend:
            color, dash = self._elo_color(i)
            yy = ly0 + y + lh / 2
            c.create_line(x, yy, x + SW, yy, fill=color, width=2, dash=dash)
            c.create_text(x + SW + 4, yy, text=label, fill="#bbbbbb", font=f, anchor="w")

    def _elo_hover(self, event):
        """Crosshair at the nearest round, with all ratings in a tooltip."""
        c, e = self._t_elo_cv, self._t_elo_data
        c.delete("hover")
        geom = getattr(self, "_elo_geom", None)
        if not e or not geom:
            return
        ML, pw, R, gx, gy = geom
        if not ML - 4 <= event.x <= ML + pw + 4:
            self._hide_tip()
            return
        r = round((event.x - ML) / pw * R) if R else 0
        r = max(0, min(R, r))
        x = gx(r)
        c.create_line(x, gy(max(v for v in e["history"][r])) - 6, x,
                      gy(min(v for v in e["history"][r])) + 6,
                      fill="#777777", tags="hover")
        for i, v in enumerate(e["history"][r]):
            color, _ = self._elo_color(i)
            y = gy(v)
            c.create_oval(x - 4, y - 4, x + 4, y + 4, fill=color, outline="#111111",
                          width=2, tags="hover")
        order = sorted(range(len(e["names"])), key=lambda i: -e["history"][r][i])
        w = max(len(n) for n in e["names"])
        lines = ["Start" if r == 0 else f"After round {r}"]
        lines += [f"{e['names'][i]:<{w}}  {e['history'][r][i]:>5.0f}"
                  + ("*" if e["fixed"][i] else "") for i in order]
        text = "\n".join(lines)
        tip = getattr(self, "_tip", None)
        if tip is not None and getattr(self, "_tip_text", None) == text:
            self._move_tip(event)
            return
        self._show_tip(event, text)
        self._tip_text = text

    # ── Tournament mode ──

    def enter_tournament_mode(self, paused: bool = False):
        """Switch buttons to tournament behaviour and start running (or wait
        for ▶ if `paused`). Main thread."""
        self._tournament_running = True
        self._tournament_done = False
        self._think_start  = None
        self._game_started = True
        self._game_over    = False
        if paused:
            self._resume_event.clear()
            self._play_btn.config(state="normal", text="▶", fg="#88ff44", cursor="hand2")
        else:
            self._resume_event.set()
            self._play_btn.config(state="normal", text="⏸", fg="#ffaa44", cursor="hand2")
        self._action_btn.config(state="normal", cursor="hand2")
        self._update_tourn_btn()
        self._t_close.config(fg="#444444", cursor="")
        self._bn.config(cursor="")
        self._wn.config(cursor="")
        self._update_action_btn()
        self._show_tournament_panel()
        self._t_title.config(text="Tournament")
        self._t_info.config(text="Starting engines…", fg="#aaaaaa")
        for t in (self._t_table, self._t_results):
            t.config(state="normal")
            t.delete("1.0", "end")
            t.config(state="disabled")

    def prepare_tournament_game(self, white_engine, black_engine,
                                white_time: Optional[float] = None,
                                black_time: Optional[float] = None):
        """Clear the board for the next tournament game. Main thread."""
        self.set_engines(white_engine, black_engine)
        self._update_engine_name(chess.WHITE, white_engine.name)
        self._update_engine_name(chess.BLACK, black_engine.name)
        self._think_start  = None
        self._game_over    = False
        self._game_started = True
        self._draw_board(chess.Board())
        self._draw_graph({})
        self._last_move_lbl.config(text="")
        self._moves_lbl.config(text="")
        for frame, nm, tm, t in [
            (self._wf, self._wn, self._wt, white_time),
            (self._bf, self._bn, self._bt, black_time),
        ]:
            for w in (frame, *frame.winfo_children()):
                w.config(bg=self.BG_IDLE)
            if t is not None:
                tm.config(text=fmt_time(t))
        self._update_action_btn()

    def show_tournament_done(self):
        """All games are played: the last game stays on screen and ■ becomes
        ✓, which ends the tournament. Main thread."""
        if not self._tournament_running:
            return
        self._tournament_done = True
        self._resume_event.clear()
        self._play_btn.config(text="▶", state="disabled", fg="#555555", cursor="")
        self._update_action_btn()
        self._update_tourn_btn()

    def show_tournament_extended(self):
        """A finished tournament got more rounds: ▶ plays on. Main thread."""
        if not (self._tournament_running and self._tournament_done):
            return
        self._tournament_done = False
        self._resume_event.clear()
        self._play_btn.config(text="▶", state="normal", fg="#88ff44", cursor="hand2")
        self._update_action_btn()
        self._update_tourn_btn()

    def exit_tournament_mode(self):
        """Back to normal buttons. The panel stays until closed with ✕. Main thread."""
        self._tournament_running = False
        self._tournament_done = False
        self._think_start = None
        self._update_tourn_btn()
        self._t_close.config(fg="#aaaaaa", cursor="hand2")
        self._update_action_btn()
