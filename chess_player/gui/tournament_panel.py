"""Tournament panel (standings, results) and tournament mode of the window."""

import chess
from typing import Optional
from ..formatting import fmt_time



def name_widths(table_room: int, results_room: int, longest: int, table_rest: int,
                results_rest: int) -> tuple:
    """Characters for an engine name in (the standings, the results): as many
    as fit, up to the longest name. *_room: characters per line; *_rest: what
    the line holds besides its name (standings) or two names (results)."""
    def fit(n):
        return max(6, min(n, longest))
    return fit(table_room - table_rest), fit((results_room - results_rest) // 2)


class TournamentPanelMixin:
    # ── Tournament panel (right of the graph) ──

    TW   = 380         # tournament panel width (px) until it is fitted to its content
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

        # Elo data of the shown tournament, for the Elo graph in the graph panel
        self._t_elo_data = None
        self._t_auto_h = None  # height that fits the table (px)
        self._t_fit_w = None   # panel width that fits the table and results (px)

        # Divider between the standings and the results
        self._make_sash(p, "table").pack(fill="x", padx=10, pady=(3, 0))
        p.bind("<Configure>", self._on_tpanel_resize)
        self._t_names_shown = None   # name column widths last drawn (chars)
        self._t_names_job = None

        self._t_recent_lbl = tk.Label(p, text="Recent results", font=self._font(9, "bold"),
                                      fg="#777777", bg=BG, anchor="w")
        self._t_recent_lbl.pack(fill="x", padx=10, pady=(2, 2))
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
            self._grow_to_natural()
            self._layout()

    def _close_tournament_panel(self):
        if self._tournament_running or not self._tpanel_shown:
            return
        self._tpanel_shown = False
        self._last_tournament_snap = None
        self._set_elo_mode(False)
        self._update_min_size()
        self._layout()

    def _pawn_marker(self, white: bool, font=None, on_light: bool = False):
        """Small pawn image sized to the text of `font` (default: the standings
        font): solid white for White, black with a white outline for Black (so
        both read clearly on the dark background); on_light: White with a
        dark outline. None without PIL / pieces.png."""
        if not self._piece_src:
            return None
        h = max(8, (font or self._font(9)).metrics("linespace") - 1)
        key = (white, h, on_light)
        cache = self.__dict__.setdefault("_pawn_marks", {})
        if key in cache:
            return cache[key]
        from PIL import ImageTk
        from .board import piece_silhouette
        shape = self._piece_src[(chess.PAWN, True)].getchannel("A")
        img = piece_silhouette(shape, white, h - 2, on_light)   # 1 px margin for the outline
        cache[key] = ImageTk.PhotoImage(img)
        return cache[key]

    def _set_name_label(self, lbl, name: str, white: bool, font=None):
        """Show `name` with a White/Black pawn image (glyph without PIL).
        White's player panel is light: its pawn gets a dark outline."""
        on_light = lbl is getattr(self, "_wn", None)
        img = self._pawn_marker(white, font or self._font(13, "bold"), on_light)
        if img:
            lbl.config(text=f" {name}", image=img, compound="left")
            lbl._pawn_img = img   # keep a reference
        else:
            lbl.config(text=f"{'♙' if white else '♟'} {name}", image="")
        if hasattr(lbl, "_full_name"):   # a player panel's
            lbl._full_name = name
            lbl._full_text = lbl.cget("text")
            self._fit_player_name(lbl)

    def _fit_player_name(self, lbl):
        """Shorten the name in a player panel with '…' if it doesn't fit next
        to the clock and the captured pieces (hovering shows it in full)."""
        room = lbl.master.winfo_width()
        if room <= 1 or not lbl._full_name:   # not laid out yet
            return
        import tkinter.font as tkfont
        font = tkfont.Font(root=self.root, font=lbl.cget("font"))
        if lbl.cget("image"):
            room -= lbl._pawn_img.width()
        room -= 2 * sum(int(str(lbl.cget(o))) for o in ("padx", "bd", "highlightthickness")) + 2
        text = full = lbl._full_text
        n = len(full)
        while font.measure(text) > room and n > 2:
            n -= 1
            text = full[:n].rstrip() + "…"
        lbl._short = text != full
        if text != lbl.cget("text"):
            lbl.config(text=text)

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

    def _add_tooltip(self, w, text):
        """Tooltip above the button `w` after a short hover. text: a string, or
        a function returning it (for a button that changes)."""
        job = [None]

        def show(event):
            job[0] = None
            self._show_tip(event, text() if callable(text) else text)
            self._tip.update_idletasks()
            self._tip.geometry(f"+{w.winfo_rootx()}+"
                               f"{w.winfo_rooty() - self._tip.winfo_reqheight() - 4}")

        def enter(event):
            leave()
            job[0] = w.after(400, show, event)

        def leave(event=None):
            if job[0] is not None:
                w.after_cancel(job[0])
                job[0] = None
            self._hide_tip()

        w.bind("<Enter>", enter, add="+")
        w.bind("<Leave>", leave, add="+")
        w.bind("<Button-1>", leave, add="+")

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
        self._t_auto_h = int(min(px, cap)) + pad
        self._apply_table_height()

    def _render_tournament(self, snap: dict):
        """Draw a Tournament.snapshot() in the panel."""
        self._show_tournament_panel()
        self._last_tournament_snap = snap
        status, rows = snap["status"], snap["rows"]
        self._t_title.config(text=snap["title"])

        lines = [snap["progress"]]
        color = "#aaaaaa"
        if status == "starting":
            lines.append("Starting engines…")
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
        table_top = t.index("@0,0")   # stays scrolled where it is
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
        # The panel is fitted to its content with long names capped; the names
        # then use the width there is (more if the panel was made wider, or its
        # other part needs more). What doesn't fit is cut off, with a tooltip
        longest = max((len(r["name"]) for r in rows), default=6)
        cw = f_txt.measure("0")
        rest_t = len(" 99 99 99 99") + (len(" 99999*") if elo else len(" 999.5 999.99"))
        rest_r = len("R999" + " " + " 1-0 " + " " + " ") + max(
            (len(e["reason"]) for e in snap["results"] if e["type"] == "game"), default=0)
        self._t_names_args = (tab, cw, longest, rest_t, rest_r)
        self._fit_panel_width(tab + cw * (max(6, min(17, longest)) + rest_t),
                              cw * (2 * min(14, longest) + rest_r))
        nw_t, nw_r = self._t_names_shown = self._name_widths()
        # Elo estimate: ranked by Elo, so points and tie-break are left out
        hdr_rest = (f"{'Engine':<{nw_t}} {'G':>2} {'W':>2} {'D':>2} {'L':>2}"
                    + (f" {'Elo':>5}" if elo else f" {'Pts':>5} {'SB':>6}"))
        t.insert("end", f"{'#':>2}\t{hdr_rest}", "hdr")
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
            self._insert_name(t, r["name"], nw_t, tag)
            t.insert("end", f" {r['games']:>2} {r['wins']:>2} "
                            f"{r['draws']:>2} {r['losses']:>2}", tag)
            if not elo:
                t.insert("end", f" {r['points']:>5g} {r['sb']:>6.2f}", tag)
            else:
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
        t.yview(table_top)
        if elo:
            # with the engines now playing (white, black), marked in the graph
            self._t_elo_data = dict(elo, playing=snap["current"])
            self._draw_graph()

        # Results, newest last. Follow the newest (scrolled to the bottom)
        # unless the user scrolled up: then keep showing the same lines, until
        # they scroll back down to the bottom.
        t = self._t_results
        follow = t.yview()[1] >= 0.999
        top_line = t.index("@0,0")
        t.config(state="normal")
        t.delete("1.0", "end")
        self._clear_name_tips(t)
        if not snap["results"]:
            t.insert("end", "No games finished yet", "dim")
        for k, e in enumerate(reversed(snap["results"])):
            if k:
                t.insert("end", "\n")
            t.insert("end", f"R{e['round']:<3}", "dim")
            if e["type"] == "bye":
                self._insert_name(t, e["name"], nw_r)
                t.insert("end", " ")
                t.insert("end", "bye (+1)", "dim")
                continue
            res = e["result"].replace("1/2", "½")
            self._insert_name(t, e["white"], nw_r)
            t.insert("end", " ")
            t.insert("end", f"{res:^5}", "draw" if "½" in res else "win")
            t.insert("end", " ")
            self._insert_name(t, e["black"], nw_r)
            t.insert("end", " ")
            t.insert("end", e["reason"], "dim")
        t.config(state="disabled")
        if follow:
            t.yview_moveto(1.0)
            t.after_idle(lambda: t.yview_moveto(1.0))   # after a resize of the panel
        else:
            t.yview(top_line)

    def _name_widths(self) -> tuple:
        """name_widths() at the panel's current width."""
        tab, cw, longest, rest_t, rest_r = self._t_names_args
        cols = getattr(self, "_cols", None)
        w = (cols and cols[3]) or self._tw()
        room = w - self._t_side_pad()
        return name_widths((room - tab) // cw, (room - self._t_sb_w()) // cw,
                           longest, rest_t, rest_r)

    def _on_tpanel_resize(self, event=None):
        self._apply_table_height()
        # Not at once: a resize can happen while the panel is being drawn
        if self._t_names_shown and self._t_names_job is None:
            self._t_names_job = self.root.after(30, self._refit_names)

    def _refit_names(self):
        """Draw the panel again if its new width fits longer or shorter names."""
        self._t_names_job = None
        if (self._last_tournament_snap and self._tpanel_shown
                and self._name_widths() != self._t_names_shown):
            self._render_tournament(self._last_tournament_snap)

    def _t_side_pad(self) -> int:
        """The panel's width that isn't text: margins and the texts' padding."""
        return 2 * 10 + 2 * int(str(self._t_table.cget("padx"))) + 4

    def _t_sb_w(self) -> int:
        """Width kept free for the results' scrollbar."""
        return round(18 * self._scale)

    def _fit_panel_width(self, table_w: int, res_w: int):
        """Size the panel to its widest content: the standings or a results
        line (the results scrollbar's width is kept free)."""
        self._t_title.update_idletasks()   # its requested size after a new title
        title_w = self._t_title.winfo_reqwidth() + self._t_close.winfo_reqwidth() + 16
        w = max(max(table_w, res_w + self._t_sb_w()) + self._t_side_pad(), title_w + 2 * 10)
        if self._t_fit_w is None or abs(w - self._t_fit_w) > 1:
            self._t_fit_w = w
            self._update_min_size()
            self._layout()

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
        info = (f"Rank {row['rank']} · " + ("" if elo else f"{row['points']:g} pts · ")
                + f"+{row['wins']} ={row['draws']} -{row['losses']}")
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
        # Rnd · Col · Opponent · (Opp Elo) · Result · Reason · (Elo before · ± · after)
        hdr = f"{'Rnd':<4} {'Col':<4} {'Opponent':<{W}}"
        if elo:
            hdr += f" {'Opp Elo':>7}"
        hdr += f"  {'Result':<7} {'Reason':<10}"
        if elo:
            hdr += f" {'Elo bef':>7} {'+/-':>7} {'After':>6}"
        t.insert("end", hdr, "hdr")
        if not games:
            t.insert("end", "\nNo games finished yet", "dim")
        for e in games:
            t.insert("end", f"\n{'R' + str(e['round']):<4} ")
            if e["type"] == "bye":
                t.insert("end", f"{'':<4} {'—':<{W}}" + (f" {'':>7}" if elo else ""), "dim")
                t.insert("end", f"  {'bye':<7} {'+1 point':<10}", "dim")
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
            ch = None
            if elo and e.get("elo"):
                dw, db, rw, rb = e["elo"]
                ch = (dw, rw, rb) if white else (db, rb, rw)   # (±, mine, theirs)
            t.insert("end", f"{'W' if white else 'B':<4} {opp:<{W}}")
            if elo:
                t.insert("end", f" {ch[2]:>7.0f}" if ch else f" {'':>7}")
            t.insert("end", "  ")
            t.insert("end", f"{txt:<7}", tag)
            t.insert("end", f" {e['reason']:<10}", "dim")
            if ch:
                d, mine, _ = ch
                t.insert("end", f" {mine:>7.0f} ")
                if abs(d) < 0.05:
                    t.insert("end", f"{'0':>7}", "dim")
                else:
                    t.insert("end", f"{d:>+7.1f}", "up" if d > 0 else "down")
                t.insert("end", f" {mine + d:>6.0f}")
            elif elo:   # a loss on time, ignored for the Elo
                t.insert("end", f" {'':>7} {'ignored':>7}", "dim")
        cur = snap.get("current")
        if cur and name in cur:
            opp = cur[1] if cur[0] == name else cur[0]
            t.insert("end", f"\n{'now':<4} {'W' if cur[0] == name else 'B':<4} "
                            f"{opp[:W]:<{W}} playing…", "now")
        t.config(state="disabled", width=len(hdr) + 1)
        if elo:
            tk.Label(win, text="Opp Elo: the opponent's rating before the game · "
                               "Elo bef / After: this engine's rating before and after it",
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
        """While the shown tournament estimates Elo: offer the Elo graph."""
        if on == self._t_elo:
            return
        self._t_elo = on
        if not on:
            self._t_elo_data = None
        self._show_elo_graph_btn(on)
        self._update_min_size()
        self._layout()
        self._draw_graph()

    def _elo_color(self, i: int):
        """(color, dash) of engine i's line."""
        n = len(self.ELO_COLORS)
        return self.ELO_COLORS[i % n], (() if i < n else (5, 3))

    # ── Tournament mode ──

    def enter_tournament_mode(self, paused: bool = False, name: str = "Tournament"):
        """Switch buttons to tournament behaviour and start running (or wait
        for ▶ if `paused`). Main thread."""
        self._exit_review()
        self._tournament_running = True
        self.set_tournament_title(name)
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
        self._set_active_panel(None)
        for tm, t in ((self._wt, white_time), (self._bt, black_time)):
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
        """Back to normal buttons and title. Main thread."""
        self._tournament_running = False
        self.set_tournament_title(None)
        self._tournament_done = False
        self._think_start = None
        self._update_tourn_btn()
        self._t_close.config(fg="#aaaaaa", cursor="hand2")
        self._update_action_btn()
