"""Layout of the window's sections (board, graphs, Elo graph, tournament
panel), with dividers to resize them."""

from typing import Optional
from ..settings import load_gui_settings, save_gui_settings


def column_widths(W: int, board_max: int, *, board: Optional[int], elo: int, tourn: int,
                  graph_min: int, board_floor: int, graph_floor: int, side_floor: int) -> tuple:
    """Widths (board, graph, elo, tourn) for a content area W wide.
    board: the width set by the user; None: the largest square that leaves
    the graphs graph_min. elo, tourn: the wanted widths, 0 = not shown. The
    graphs get what is left. When it doesn't all fit, the graphs give way
    first (to graph_floor), then the board, then the Elo graph and the
    tournament panel."""
    over = elo + tourn - (W - board_floor - graph_floor)
    if over > 0 and elo:
        cut = min(over, max(0, elo - side_floor))
        elo, over = elo - cut, over - cut
    if over > 0 and tourn:
        tourn -= min(over, max(0, tourn - side_floor))
    rest = W - elo - tourn
    b = rest - graph_min if board is None else min(board, rest - graph_floor)
    b = max(board_floor, min(b, board_max))
    return b, max(1, rest - b), elo, tourn


class PanesMixin:
    # ── Window layout ──
    # The content area is laid out by hand with place(). By default the board
    # takes the largest square that fits, the tournament panel fits its
    # content, the Elo graph column has a fixed width and the graphs get the
    # rest. Dragging a divider sets sizes in px, kept in self._pane_sizes
    # ("board", "graph", "elo", "tourn" widths and "table", the height of the
    # standings) and the GUI settings; a size not in there is the default.
    # A divider only moves width between the sections on either side of it.
    # "graph" is what a board without a set width leaves the graphs.

    PANES      = ("board", "graph", "elo", "tourn", "table")
    SASH       = 5           # divider thickness (px); fits in the graph cards' margin
    SASH_BG    = "#2e2e2e"
    SASH_HOVER = "#6a6a6a"
    BOARD_FLOOR, GRAPH_FLOOR, SIDE_FLOOR = 8 * 24, 120, 140   # smallest widths

    def _load_pane_sizes(self):
        saved = load_gui_settings().get("pane_sizes")
        saved = saved if isinstance(saved, dict) else {}
        self._pane_sizes = {k: v for k, v in saved.items()
                            if k in self.PANES and type(v) is int and v > 0}

    def _gw_min(self) -> int:
        return round(self.GW * self._scale)

    def _ew(self) -> int:
        """Wanted width of the Elo graph column (0 when not shown)."""
        if not getattr(self, "_elo_col_shown", False):
            return 0
        return self._pane_sizes.get("elo") or self._gw_min()

    def _tw(self) -> int:
        """Wanted width of the tournament panel (0 when not shown)."""
        if not self._tpanel_shown:
            return 0
        return (self._pane_sizes.get("tourn")
                or self._t_fit_w   # fitted to the standings and results
                or round(self.TW * self._scale))

    def _update_min_size(self):
        """Set the content's natural size (board at its default size) and the
        window's minimum size: the natural one, except that columns resized
        by the user may be squeezed, so the window never grows by a drag."""
        self.root.update_idletasks()
        base = 8 * self.SQ + self._gw_min()
        ew, tw = self._ew(), self._tw()
        floor = round(self.SIDE_FLOOR * self._scale)
        min_w = base
        for key, w in (("elo", ew), ("tourn", tw)):
            min_w += min(w, floor) if key in self._pane_sizes else w
        # Sizes set in a maximized window: don't ask for more than the screen
        want = 8 * self.SQ + self._pane_sizes.get("graph", self._gw_min()) + ew + tw
        natural = max(min_w, min(want, self.root.winfo_screenwidth() - 40))
        ph = self._bf.winfo_reqheight() + self._wf.winfo_reqheight()
        self._content.config(width=natural, height=8 * self.SQ + ph)
        self.root.update_idletasks()
        bars = [s.winfo_reqwidth() for s in self.root.pack_slaves() if s is not self._content]
        self.root.minsize(max([min_w] + bars), self.root.winfo_reqheight())

    def _grow_to_natural(self):
        """Widen the window to its natural width, if it is narrower."""
        w, need = self.root.winfo_width(), self.root.winfo_reqwidth()
        if self.root.state() == "normal" and 1 < w < need:
            self.root.geometry(f"{need}x{self.root.winfo_height()}")

    def _layout(self, event=None):
        c = self._content
        W, H = c.winfo_width(), c.winfo_height()
        if W < 50 or H < 50:
            return
        ph, k = self._bf.winfo_reqheight() + self._wf.winfo_reqheight(), self._scale
        ew, tw, gmin = self._ew(), self._tw(), self._gw_min()
        if "graph" in self._pane_sizes:
            # In a small window, wide graphs give way before the board does
            gmin = min(self._pane_sizes["graph"], max(gmin, W - ew - tw - 8 * self.SQ))
        bs, gw, ew, tw = self._cols = column_widths(
            W, H - ph, board=self._pane_sizes.get("board"), elo=ew, tourn=tw,
            graph_min=gmin, board_floor=self.BOARD_FLOOR,
            graph_floor=round(self.GRAPH_FLOOR * k), side_floor=round(self.SIDE_FLOOR * k))
        top = max(0, (H - ph - bs) // 2)
        self._left.place(x=0, y=top, width=bs, height=bs + ph)
        self._right.place(x=bs, y=0, width=gw, height=H)
        if ew:
            self._ecol.place(x=bs + gw, y=0, width=ew, height=H)
        if tw:
            self._tpanel.place(x=bs + gw + ew, y=0, width=tw, height=H)
        else:
            self._tpanel.place_forget()
        # The dividers lie over the empty margin at the sides of the graphs
        for key, x in (("board", bs), ("elo", ew and bs + gw - self.SASH),
                       ("tourn", tw and bs + gw + ew - self.SASH)):
            if x:
                self._sashes[key].place(x=x, y=0, width=self.SASH, height=H)
            else:
                self._sashes[key].place_forget()

    # ── Dividers ──

    def _build_sashes(self, content):
        """Dividers left of the graphs, the Elo graph and the tournament panel.
        Build after the sections, to be on top of them."""
        self._sashes = {key: self._make_sash(content, key)
                        for key in ("board", "elo", "tourn")}

    def _make_sash(self, parent, key: str):
        """The divider that sets the size `key`: drag it to resize, double-click
        to reset, right-click for a menu."""
        s = self._tk.Frame(parent, bg=self.SASH_BG, height=self.SASH,
                           cursor="sb_v_double_arrow" if key == "table"
                           else "sb_h_double_arrow")
        s.bind("<Enter>", lambda e: s.config(bg=self.SASH_HOVER))
        s.bind("<Leave>", lambda e: s.config(bg=self.SASH_BG))
        s.bind("<Button-1>", lambda e: self._sash_press(key, e))
        s.bind("<B1-Motion>", self._sash_drag)
        s.bind("<ButtonRelease-1>", self._sash_release)
        s.bind("<Double-Button-1>", lambda e: self._reset_sash(key))
        s.bind("<Button-3>", lambda e: self._sash_menu(key, e))
        return s

    def _sash_press(self, key: str, event):
        self._drag = {"key": key, "x": event.x_root, "y": event.y_root, "moved": False,
                      "cols": self._cols, "table": self._t_table_box.winfo_height()}

    def _sash_drag(self, event):
        d = getattr(self, "_drag", None)
        if not d:
            return
        key = d["key"]
        dx, dy = event.x_root - d["x"], event.y_root - d["y"]
        if not d["moved"]:
            if abs(dy if key == "table" else dx) < 3:
                return   # just a click
            d["moved"] = True
            if key != "table":
                # Sections squeezed by a small window keep the size they have
                # now, so that they don't change when another one makes room
                b, _, e, t = d["cols"]
                for k, w in (("board", b), ("elo", e), ("tourn", t)):
                    if w and k in self._pane_sizes:
                        self._pane_sizes[k] = w
                if (key == "elo" or key == "tourn" and not e) and b < 8 * self.SQ:
                    self._pane_sizes["board"] = b
            if self.root.state() == "normal":
                # From now on the window keeps its size, whatever its content asks for
                self.root.geometry(f"{self.root.winfo_width()}x{self.root.winfo_height()}")
        sizes = self._pane_sizes
        if key == "table":
            sizes["table"] = max(self._table_h_min(), d["table"] + dy)
            sizes["table"] = self._apply_table_height()
            return
        b, g, e, t = d["cols"]
        floor = round(self.SIDE_FLOOR * self._scale)
        lo = min(floor, e or t or floor)
        if key == "board":
            sizes["board"] = max(self.BOARD_FLOOR, b + dx)
        elif key == "tourn" and e:   # between the Elo graph and the tournament panel
            sizes["tourn"] = max(lo, min(e + t - lo, t - dx))
            sizes["elo"] = e + t - sizes["tourn"]
        else:   # between the graphs and what is right of them
            n = e or t
            most = max(n, n + g - round(self.GRAPH_FLOOR * self._scale))
            sizes[key] = max(lo, min(most, n - dx))
            sizes["graph"] = g + n - sizes[key]
        self._layout()
        if key == "board":   # what fitted, so that a later drag starts from what is shown
            sizes["board"] = self._cols[0]

    def _sash_release(self, event=None):
        d, self._drag = getattr(self, "_drag", None), None
        if d and d["moved"]:
            save_gui_settings({"pane_sizes": self._pane_sizes})
            self._update_min_size()

    def _reset_sash(self, key: str):
        """Default sizes for the sections the divider `key` resizes."""
        if key == "tourn" and self._ew():
            self._reset_panes("tourn", "elo")
        else:
            self._reset_panes(*((key,) if key == "table" else (key, "graph")))

    def _reset_panes(self, *keys):
        """Back to the default sizes: the given ones, or all."""
        self._drag = None
        for k in keys or self.PANES:
            self._pane_sizes.pop(k, None)
        save_gui_settings({"pane_sizes": self._pane_sizes})
        self._update_min_size()
        self._layout()
        self._apply_table_height()

    def _sash_menu(self, key: str, event):
        m = self._tk.Menu(self.root, tearoff=0)
        m.add_command(label="Reset this divider", command=lambda: self._reset_sash(key))
        m.add_command(label="Reset all section sizes", command=self._reset_panes)
        try:
            m.tk_popup(event.x_root, event.y_root)
        finally:
            m.grab_release()

    # ── Standings / recent results ──

    def _table_h_min(self) -> int:
        return 2 * self._font(9).metrics("linespace") + 8

    def _apply_table_height(self, event=None) -> Optional[int]:
        """Height of the standings: set by the user, else fitted to the rows;
        a few lines of the recent results always stay visible. Returns it."""
        h = self._pane_sizes.get("table") or self._t_auto_h
        if not h:
            return None
        H, box = self._tpanel.winfo_height(), self._t_table_box
        if H >= 50:
            below = (self._t_recent_lbl.winfo_reqheight() + self.SASH + 25
                     + 3 * self._font(9).metrics("linespace"))
            h = max(self._table_h_min(), min(h, H - box.winfo_y() - below))
        if h != int(box.cget("height")):
            res = self._t_results
            follow = res.yview()[1] >= 0.999
            box.config(height=h)
            if follow:   # keep showing the newest result
                res.update_idletasks()
                res.yview_moveto(1.0)
        return h
