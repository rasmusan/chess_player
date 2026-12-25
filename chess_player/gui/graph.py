"""Graph panel next to the board: eval / depth / nodes per move, and the
tournament's Elo estimate per round (below the others, or in a column of its
own right of them)."""

from typing import Optional
from ..formatting import fmt_count
from ..game import GRAPH_METRICS
from ..settings import load_gui_settings, save_gui_settings




class GraphMixin:
    # ── Graph panel (eval / depth / nodes) ──

    GRAPH_TITLES = {"eval": "Evaluation", "depth": "Search depth",
                    "nodes": "Nodes searched (log)"}

    def _build_graph_selector(self, parent):
        tk  = self._tk
        bar = tk.Frame(parent, bg=self.GBG, pady=5)
        bar.pack(fill="x")
        tk.Label(bar, text="Show:", font=self._font(9), fg="#777777",
                 bg=self.GBG).pack(side="left", padx=(8, 4))
        self._graph_btns = {}
        for m, label in (("eval", "Eval"), ("depth", "Depth"), ("nodes", "Nodes"),
                         ("elo", "Elo")):
            b = tk.Label(bar, text=label, font=self._font(9, "bold"),
                         padx=8, pady=2, cursor="hand2")
            b.pack(side="left", padx=2)
            b.bind("<Button-1>", lambda e, m=m: self._toggle_graph_metric(m))
            self._graph_btns[m] = b
        # Elo is offered only while the shown tournament estimates Elo
        self._graph_btns["elo"].pack_forget()
        self._style_graph_btns()

    def _show_elo_graph_btn(self, on: bool):
        b = self._graph_btns["elo"]
        if on and not b.winfo_ismapped():
            b.pack(side="left", padx=2)
        elif not on:
            b.pack_forget()

    def _elo_graph_on(self) -> bool:
        return "elo" in self._graph_sel and bool(getattr(self, "_t_elo_data", None))

    def _bind_graph_hover(self, c):
        c.bind("<Motion>", self._elo_hover)
        c.bind("<Leave>", lambda e: (c.delete("hover"), self._hide_tip()))
        # ⇥ / ⇤ in the Elo graph's title: own column / back below the others
        c.tag_bind("elo_move", "<Button-1>", lambda e: self._toggle_elo_column())
        c.tag_bind("elo_move", "<Enter>", lambda e: c.config(cursor="hand2"))
        c.tag_bind("elo_move", "<Leave>", lambda e: c.config(cursor=""))

    # ── Elo graph column ──
    # Optionally the Elo graph gets a column of its own, right of the other
    # graphs, at full height. The window grows by the column's width when it
    # appears (and shrinks when it goes), so the other graphs keep theirs.

    def _build_elo_column(self, parent):
        tk = self._tk
        self._elo_column = bool(load_gui_settings().get("elo_graph_column", False))
        self._elo_col_shown = False
        self._ecol = tk.Frame(parent, bg=self.GBG)
        self._ecv = tk.Canvas(self._ecol, width=self.GW, bg=self.GBG, highlightthickness=0)
        self._ecv.pack(fill="both", expand=True)
        self._ecv.bind("<Configure>", lambda e: self._draw_elo_column())
        self._bind_graph_hover(self._ecv)

    def _ew(self) -> int:
        """Width of the Elo graph column (0 when not shown)."""
        return self._gw_min() if getattr(self, "_elo_col_shown", False) else 0

    def _toggle_elo_column(self):
        self._elo_column = not self._elo_column
        save_gui_settings({"elo_graph_column": self._elo_column})
        self._hide_tip()
        self._draw_graph()

    def _sync_elo_column(self):
        """Show the Elo column while the Elo graph is on and placed there."""
        if not hasattr(self, "_ecol"):
            return
        on = self._elo_column and self._elo_graph_on()
        if on == self._elo_col_shown:
            return
        self.root.update_idletasks()
        w, h = self.root.winfo_width(), self.root.winfo_height()
        zoomed = self.root.state() == "zoomed"
        delta = self._gw_min() if on else -self._ew()
        self._elo_col_shown = on
        self._update_min_size()
        if w > 1 and not zoomed:   # keep the other columns' widths
            self.root.geometry(f"{max(1, w + delta)}x{h}")
        if not on:
            self._ecol.place_forget()
            self._ecv.delete("all")
        self._layout()

    def _draw_elo_column(self):
        c = self._ecv
        c.delete("all")
        if not self._elo_col_shown:
            return
        W, H = c.winfo_width(), c.winfo_height()
        if W < 50 or H < 50:
            return
        # Line the card up with the graph cards (below their "Show:" bar)
        top = self._gcv.winfo_y()
        self._plot_elo(top, H - top, c, W)

    def _style_graph_btns(self):
        for m, b in self._graph_btns.items():
            on = m in self._graph_sel
            b.config(bg="#3a3a3a" if on else self.GBG,
                     fg="#ffffff" if on else "#666666")

    def _toggle_graph_metric(self, metric: str):
        if metric in self._graph_sel:
            shown = [m for m in GRAPH_METRICS if m in self._graph_sel]
            if self._elo_graph_on() and not self._elo_col_shown:
                shown.append("elo")
            if shown == [metric]:
                return   # keep at least one graph
            self._graph_sel.discard(metric)
        else:
            self._graph_sel.add(metric)
        self._style_graph_btns()
        save_gui_settings({"graph_metrics": [m for m in GRAPH_METRICS + ("elo",)
                                              if m in self._graph_sel]})
        self._draw_graph()

    def _draw_graph(self, hist: Optional[dict] = None):
        """
        hist: metric -> (white_values, black_values), parallel per-ply lists
        with None on the other side's plies and where the engine reported
        nothing. Evals are normalised to White's POV. hist=None redraws the
        last data (after toggling metrics or a resize).
        The selected metrics are stacked top to bottom (no legend: the
        series colors match the White/Black player names).
        """
        if hist is not None:
            self._graph_hist = hist
        self._sync_elo_column()
        c = self._gcv
        W = c.winfo_width()
        H = c.winfo_height()
        if H < 50 or W < 50:   # not mapped yet
            W, H = int(c.cget("width")), int(c.cget("height"))
        self._gw_now = W
        k = self._scale
        c.delete("all")
        c.create_rectangle(0, 0, W, H, fill=self.GBG, outline="")

        self._elo_geom = None
        metrics = [m for m in GRAPH_METRICS if m in self._graph_sel]
        elo = self._elo_graph_on() and not self._elo_col_shown
        if not metrics and not elo:
            metrics = ["eval"]
        cards = metrics + (["elo"] if elo else [])   # Elo always lowest
        GAP = round(12 * k)   # space between the graph cards
        sec = (H - GAP * (len(cards) - 1)) / len(cards)
        for j, m in enumerate(cards):
            if m == "elo":
                self._plot_elo(j * (sec + GAP), sec)
                continue
            w_vals, b_vals = self._graph_hist.get(m, ([], []))
            self._plot_metric(m, j * (sec + GAP), sec, w_vals, b_vals)
        if getattr(self, "_elo_col_shown", False):
            self._draw_elo_column()

    def _plot_metric(self, metric: str, top: float, height: float,
                     w_vals: list, b_vals: list):
        """
        eval:  y inverted (top = Black ahead), auto-scaled, at least ±1, capped ±10
        depth: linear from 0
        nodes: log10 scale
        """
        import math
        c = self._gcv
        k = self._scale
        INSET = 6   # card edge to window edge
        ML, MR, MT, MB = round(50 * k), 16, round(26 * k), 10
        pw = max(10, self._gw_now - ML - MR)
        y0 = top + MT
        ph = max(10.0, height - MT - MB)
        MIN_GAP = 18 * k   # min px between labelled gridlines

        # Each graph is a card of its own: lighter background, border, title bar
        c.create_rectangle(INSET, top, self._gw_now - INSET, top + height,
                           fill=self.GCARD, outline="#3a3a3a")
        c.create_text(INSET + 8, top + 12 * k, text=self.GRAPH_TITLES[metric],
                      fill="#bbbbbb", font=self._font(9, "bold"), anchor="w")

        vals = [v for v in list(w_vals) + list(b_vals) if v is not None]
        n = max(len(w_vals), len(b_vals), 1)

        def gx(i):
            return ML + (pw * i / (n - 1) if n > 1 else pw / 2)

        zero = None
        if metric == "eval":
            if vals:
                y_max = min(10.0, max(1.0, max(vals)))
                y_min = max(-10.0, min(-1.0, min(vals)))
            else:
                y_min, y_max = -1.0, 1.0

            def gy(v):
                v = max(y_min, min(y_max, float(v)))
                return y0 + ph * (v - y_min) / (y_max - y_min)

            step = next((s for s in (1, 2, 5) if ph * s / (y_max - y_min) >= MIN_GAP), 10)
            ticks = [(v, "0" if v == 0 else f"+{v}" if v > 0 else f"−{abs(v)}")
                     for v in range(-10, 11) if v % step == 0 and y_min <= v <= y_max]
            zero = 0
        elif metric == "depth":
            vals = [v for v in vals if v >= 0]
            top_v = max(vals) if vals else 10
            step = next((s for s in (1, 2, 5, 10, 20, 50)
                         if ph * s / max(top_v, 1) >= MIN_GAP), 100)
            y_max = max(step, -(-top_v // step) * step)   # round up to a step

            def gy(v):
                return y0 + ph * (1 - max(0, min(y_max, v)) / y_max)

            ticks = [(v, str(v)) for v in range(0, int(y_max) + 1, step)]
        else:   # nodes
            vals = [v for v in vals if v > 0]
            if vals:
                lo = math.floor(math.log10(min(vals)))
                hi = math.ceil(math.log10(max(vals)))
            else:
                lo, hi = 3, 6
            if hi <= lo:
                hi = lo + 1

            def gy(v):
                if v <= 0:
                    return y0 + ph
                return y0 + ph * (1 - (math.log10(v) - lo) / (hi - lo))

            every = next((k for k in range(1, 10) if ph * k / (hi - lo) >= MIN_GAP), 10)
            ticks = [(10 ** e, fmt_count(10 ** e)) for e in range(lo, hi + 1)
                     if (e - lo) % every == 0]

        for val, label in ticks:
            y = gy(val)
            is_zero = val == zero
            c.create_line(ML, y, ML + pw, y, fill="#888" if is_zero else "#666",
                          width=2 if is_zero else 1, dash=() if is_zero else (2, 3))
            c.create_text(ML - 5, y, text=label, fill="#9a9a9a",
                          font=self._font(9), anchor="e")

        c.create_rectangle(ML, y0, ML + pw, y0 + ph, outline="#4a4a4a", width=1)

        if not vals and n >= 2:
            # Moves have been played, but the engines never reported this value
            # (a game log keeps only the evals)
            from_file = bool(getattr(self, "_review", None) and self._review.get("path"))
            c.create_text(ML + pw / 2, y0 + ph / 2,
                          text="not in the game log" if from_file else "no data from engines",
                          fill="#666", font=self._font(9))

        for series, color in ((w_vals, self.C_W), (b_vals, self.C_B)):
            pts = [(i, v) for i, v in enumerate(series)
                   if v is not None and (metric != "nodes" or v > 0)]
            if len(pts) >= 2:
                coords = []
                for i, v in pts:
                    coords.extend([gx(i), gy(v)])
                c.create_line(*coords, fill=color, width=2, smooth=False)
            elif len(pts) == 1:
                x, y = gx(pts[0][0]), gy(pts[0][1])
                c.create_oval(x - 2, y - 2, x + 2, y + 2, fill=color, outline="")

        # Stepping through a game: where it is (a click jumps, see review.py)
        self._metric_geom = (ML, pw, n)
        mark = self._review_marker() if hasattr(self, "_review_marker") else None
        if mark is not None and mark < n:
            x = gx(mark)
            c.create_line(x, y0, x, y0 + ph, fill="#ffaa00", dash=(3, 2))

    # ── Elo graph (tournament with Elo estimate) ──

    def _plot_elo(self, top: float, height: float, c=None, W=None):
        """Elo after each round (x) per engine, as a card like the others, on
        canvas `c` (default: the graph column) `W` wide. No legend: hovering
        shows each engine's line style (_elo_hover). An engine that continued
        from its saved Elo when the tournament was resumed (rated elsewhere
        meanwhile) steps up or down at the start of that round, marked with
        a ring. The engines now playing get a white or black dot (their
        color) on their line at the right edge."""
        in_column = c is not None
        c, e = c or self._gcv, self._t_elo_data
        k = self._scale
        W = W or self._gw_now
        INSET = 6
        f = self._font(9)
        lh = f.metrics("linespace")
        names, hist = e["names"], e["history"]
        jumps = {(x, i): to for x, i, _, to in e.get("jumps") or []}
        c.create_rectangle(INSET, top, W - INSET, top + height,
                           fill=self.GCARD, outline="#3a3a3a")
        c.create_text(INSET + 8, top + 12 * k, text="Elo estimate (per round)",
                      fill="#bbbbbb", font=self._font(9, "bold"), anchor="w")
        # Move the graph: to a column of its own (⇥) or back below the others (⇤)
        c.create_text(W - INSET - 8, top + 12 * k, text="⇤" if in_column else "⇥",
                      fill="#999999", font=self._font(11, family="Segoe UI Symbol"),
                      anchor="e", tags="elo_move")

        ML, MR, MT = round(50 * k), 16, round(26 * k)
        MB = lh + 6   # x labels
        pw = max(10, W - ML - MR)
        y0 = top + MT
        ph = max(10.0, height - MT - MB - 6)
        vals = [v for row in hist for v in row] + list(jumps.values())
        lo, hi = min(vals), max(vals)
        if hi - lo < 50:
            mid = (hi + lo) / 2
            lo, hi = mid - 25, mid + 25
        # Grid lines about 2.2 text lines apart, but at least two of them in a
        # short graph
        gap = min(2.2 * lh, ph / 2.5)
        step = next((s for s in (10, 20, 25, 50, 100, 200, 250, 500, 1000)
                     if ph * s / (hi - lo) >= gap), 2000)
        lo = (lo // step) * step
        hi = -(-hi // step) * step
        R = len(hist) - 1   # rounds played

        def gx(r):
            return ML + (pw * r / R if R else pw / 2)

        def gy(v):
            return y0 + ph * (1 - (v - lo) / (hi - lo))

        self._elo_geom = (c, ML, y0, pw, ph, R, gx, gy)
        v = lo
        while v <= hi + 1e-9:
            yy = gy(v)
            c.create_line(ML, yy, ML + pw, yy, fill="#666", dash=(2, 3))
            c.create_text(ML - 5, yy, text=f"{v:g}", fill="#9a9a9a", font=f, anchor="e")
            v += step
        xstep = next((s for s in (1, 2, 5, 10, 20, 50, 100, 200, 500)
                      if not R or pw * s / R >= f.measure("000") + 6), 1000)
        for r in range(0, R + 1, xstep):
            c.create_text(gx(r), y0 + ph + 3, text=str(r), fill="#9a9a9a", font=f,
                          anchor="n")
        c.create_rectangle(ML, y0, ML + pw, y0 + ph, outline="#4a4a4a")

        for i in range(len(names)):
            color, dash = self._elo_color(i)
            pts = []
            for r in range(R + 1):
                pts += (gx(r), gy(hist[r][i]))
                if (r, i) in jumps:   # continues from its saved Elo
                    pts += (gx(r), gy(jumps[r, i]))
            if R:
                c.create_line(*pts, fill=color, width=2, dash=dash)
                for (r, j), to in jumps.items():
                    if j == i:
                        x, y = gx(r), gy(to)
                        c.create_oval(x - 5, y - 5, x + 5, y + 5, outline=color, width=2)
            else:
                c.create_oval(pts[0] - 4, pts[1] - 4, pts[0] + 4, pts[1] + 4,
                              fill=color, outline="")

        # The current game: a dot of each player's color at the right edge, on
        # its line (side by side if the two are about level)
        playing = e.get("playing")
        if playing:
            rd = max(3, round(4 * k))
            idx = {n: i for i, n in enumerate(names)}
            dots = [(idx[n], fill, edge) for n, fill, edge in
                    zip(playing, ("#ffffff", "#000000"), ("#000000", "#ffffff")) if n in idx]
            ys = [gy(hist[R][i]) for i, _, _ in dots]
            apart = len(ys) < 2 or abs(ys[0] - ys[1]) >= 2 * rd + 1
            for j, ((i, fill, edge), y) in enumerate(zip(dots, ys)):
                x = gx(R) + (0 if apart else (2 * j - 1) * (rd + 1))
                c.create_oval(x - rd, y - rd, x + rd, y + rd, fill=fill, outline=edge)

    def _elo_hover(self, event):
        """Crosshair at the nearest round of the Elo graph, with all ratings
        in a tooltip."""
        c, e = event.widget, getattr(self, "_t_elo_data", None)
        c.delete("hover")
        geom = getattr(self, "_elo_geom", None)
        if not e or not geom or geom[0] is not c:
            self._hide_tip()
            return
        _, ML, y0, pw, ph, R, gx, gy = geom
        if not (ML - 4 <= event.x <= ML + pw + 4 and y0 - 4 <= event.y <= y0 + ph + 4):
            self._hide_tip()
            return
        r = max(0, min(R, round((event.x - ML) / pw * R) if R else 0))
        x = gx(r)
        c.create_line(x, y0, x, y0 + ph, fill="#777777", tags="hover")
        for i, v in enumerate(e["history"][r]):
            color, _ = self._elo_color(i)
            y = gy(v)
            c.create_oval(x - 4, y - 4, x + 4, y + 4, fill=color, outline=self.GCARD,
                          width=2, tags="hover")
        order = sorted(range(len(e["names"])), key=lambda i: -e["history"][r][i])
        title = "Start" if r == 0 else f"After round {r}"
        if getattr(self, "_tip", None) is not None and getattr(self, "_tip_text", None) == title:
            self._move_tip(event)
            return
        jumps = {i: to for x, i, _, to in e.get("jumps") or [] if x == r}
        rows = [(*self._elo_color(i), e["names"][i],
                 f"{e['history'][r][i]:.0f}" + ("*" if e["fixed"][i] else "")
                 + (f" → {jumps[i]:.0f} (saved Elo)" if i in jumps else ""))
                for i in order]
        self._show_elo_tip(event, title, rows)
        self._tip_text = title

    def _show_elo_tip(self, event, title: str, rows: list):
        """Tooltip of the Elo graph, which has no legend: per engine (color,
        dash, name, rating), with a sample of its line in front."""
        self._hide_tip()
        tk, k = self._tk, self._scale
        f, fb = self._font(9), self._font(9, "bold")
        lh = f.metrics("linespace") + 2
        SW, PAD = round(22 * k), 6
        name_w = max(f.measure(n) for _, _, n, _ in rows)
        val_w = max(f.measure(v) for *_, v in rows)
        W = max(PAD + SW + 6 + name_w + 14 + val_w + PAD, fb.measure(title) + 2 * PAD)
        H = PAD + lh * (len(rows) + 1) + PAD - 2
        tip = tk.Toplevel(self.root)
        tip.overrideredirect(True)
        tip.attributes("-topmost", True)
        cv = tk.Canvas(tip, width=W, height=H, bg="#333333", highlightthickness=1,
                       highlightbackground="#777777")
        cv.pack()
        cv.create_text(PAD, PAD, text=title, font=fb, fill="#eeeeee", anchor="nw")
        for j, (color, dash, name, val) in enumerate(rows):
            y = PAD + lh * (j + 1) + lh / 2
            cv.create_line(PAD, y, PAD + SW, y, fill=color, width=2, dash=dash)
            cv.create_text(PAD + SW + 6, y, text=name, font=f, fill="#eeeeee", anchor="w")
            cv.create_text(W - PAD, y, text=val, font=f, fill="#eeeeee", anchor="e")
        self._tip = tip
        self._move_tip(event)
