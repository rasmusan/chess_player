"""Stepping through a game: the one that just finished (while paused), or one
opened from a game log (PGN)."""

import os
from typing import Optional

import chess
import chess.pgn

from ..formatting import fmt_time, parse_eval
from ..game import GAMES_DIR


def _start_times(headers) -> tuple:
    """(White's, Black's) start time in seconds from the PGN headers, or None."""
    def secs(tc):
        try:
            return float(str(tc).split("+")[0])
        except (TypeError, ValueError):
            return None
    both = secs(headers.get("TimeControl"))
    return (secs(headers.get("WhiteTimeControl")) or both,
            secs(headers.get("BlackTimeControl")) or both)


def _eval_history(nodes: list, boards: list) -> dict:
    """Graph data from the evals in the move comments (as Game writes them):
    metric -> (White's values, Black's values), one entry per ply."""
    w, b = [], []
    for i, node in enumerate(nodes[1:], start=1):
        v = parse_eval(node.comment.strip().split()[0]) if node.comment.strip() else None
        white = boards[i - 1].turn == chess.WHITE
        if v is not None and not white:
            v = -v   # stored from the mover's point of view
        (w if white else b).append(v)
        (b if white else w).append(None)
    return {"eval": (w, b)}


class ReviewMixin:
    # ── Review: step through a finished or saved game ──

    def _build_review_controls(self, bar, after):
        """Step buttons (shown while reviewing) and 📂 (open a tournament or game)."""
        tk = self._tk
        self._review: Optional[dict] = None
        NB = dict(font=self._font(11, family="Segoe UI Symbol", fixed=True), fg="#cccccc",
                  bg="#3a3a3a", activebackground="#555555", activeforeground="white",
                  relief="flat", padx=6, pady=4, cursor="hand2")
        self._open_game_btn = tk.Button(
            bar, text="📂", font=self._font(14, family="Segoe UI Symbol", fixed=True),
            fg="#cccccc", bg="#3a3a3a", activebackground="#555555",
            activeforeground="white", disabledforeground="#555555",
            relief="flat", padx=10, pady=4, cursor="hand2", command=self._open_file_dialog)
        self._add_tooltip(self._open_game_btn, "Open")
        self._open_game_btn.pack(side="left", fill="y", padx=(0, 12), after=after)
        nav = tk.Frame(bar, bg=bar.cget("bg"))
        self._review_nav = nav
        self._review_nav_after = self._open_game_btn
        for text, step, tip in (("⏮", "first", "Start"), ("◀", -1, "Back"),
                                ("▶", 1, "Forward"), ("⏭", "last", "End")):
            b = tk.Button(nav, text=text, command=lambda s=step: self._review_step(s), **NB)
            b.pack(side="left", fill="y", padx=(0, 2))
            self._add_tooltip(b, tip)
        self._gcv.bind("<Button-1>", self._review_graph_click, add="+")

    def _update_open_game_btn(self):
        ok = not self._tournament_running and not self.game_in_progress
        self._open_game_btn.config(state="normal" if ok else "disabled",
                                   cursor="hand2" if ok else "")

    def start_review(self, game: chess.pgn.Game, path: Optional[str] = None):
        """Step through `game`: the game that just ended (path None; only
        while it is over), or one opened from the file `path`. Main thread."""
        if self._tournament_running:
            return
        if path is None and not self._game_over:
            return   # a new game was set up meanwhile
        if self._review:
            self._exit_review()
        nodes = [game, *game.mainline()]
        boards = [game.board()]
        for node in nodes[1:]:
            b = boards[-1].copy(stack=False)
            b.push(node.move)
            boards.append(b)
        h = game.headers
        rv = {"game": game, "nodes": nodes, "boards": boards, "path": path,
              "start": _start_times(h)}
        if path:
            # Shown instead of the current game until review ends: keep its view
            rv["saved"] = {
                "board": (self._cur_board, self._cur_last),
                "clocks": (self._wt.cget("text"), self._bt.cget("text")),
                "status": self._status.cget("text"),
                "move": self._last_move_lbl.cget("text"),
                "graph": self._graph_hist,
            }
            self._set_name_label(self._wn, h.get("White", "?"), True)
            self._set_name_label(self._bn, h.get("Black", "?"), False)
            self._set_active_panel(None)
            self._draw_graph(_eval_history(nodes, boards))
            result = h.get("Result", "*")
            why = h.get("Reason") or h.get("Termination") or ""
            date = h.get("Date", "").replace("?", "").strip(".")
            self._status.config(text=" · ".join(x for x in (
                os.path.basename(path), date, result + (f" ({why})" if why else "")) if x))
        self._review = rv
        self._review_nav.pack(side="left", fill="y", padx=(0, 12), after=self._review_nav_after)
        for key, step in (("<Left>", -1), ("<Right>", 1), ("<Home>", "first"),
                          ("<End>", "last"), ("<Up>", "first"), ("<Down>", "last")):
            self.root.bind(key, lambda e, s=step: self._review_step(s))
        self._canvas.bind("<MouseWheel>",
                          lambda e: self._review_step(-1 if e.delta > 0 else 1))
        self._review_show(len(nodes) - 1)

    def _exit_review(self):
        """Leave review; a game opened from a file gives the view back."""
        rv, self._review = self._review, None
        if not rv:
            return
        self._review_nav.pack_forget()
        for key in ("<Left>", "<Right>", "<Home>", "<End>", "<Up>", "<Down>"):
            self.root.unbind(key)
        self._canvas.unbind("<MouseWheel>")
        saved = rv.get("saved")
        if saved:
            self._set_name_label(self._wn, self.white_name, True)
            self._set_name_label(self._bn, self.black_name, False)
            self._draw_board(*saved["board"])
            self._wt.config(text=saved["clocks"][0])
            self._bt.config(text=saved["clocks"][1])
            self._status.config(text=saved["status"])
            self._last_move_lbl.config(text=saved["move"])
            self._graph_hist = saved["graph"]
        self._draw_graph()   # without the position marker

    def _review_step(self, step):
        rv = self._review
        if not rv:
            return
        last = len(rv["nodes"]) - 1
        ply = (0 if step == "first" else last if step == "last" else
               max(0, min(last, rv["ply"] + step)))
        if ply != rv["ply"]:
            self._review_show(ply)

    def _review_show(self, ply: int):
        """Show the position after `ply` half-moves."""
        rv = self._review
        rv["ply"] = ply
        nodes, boards = rv["nodes"], rv["boards"]
        move = nodes[ply].move if ply else None
        self._draw_board(boards[ply], move)
        # Clocks: each side's time after its last move so far
        clocks = list(rv["start"])
        for i in range(1, ply + 1):
            clk = nodes[i].clock()
            if clk is not None:
                clocks[0 if boards[i - 1].turn == chess.WHITE else 1] = clk
        for lbl, t in ((self._wt, clocks[0]), (self._bt, clocks[1])):
            lbl.config(text="--:--.-" if t is None else fmt_time(t))
        if move:
            before = boards[ply - 1]
            num = before.fullmove_number
            dots = "." if before.turn == chess.WHITE else "..."
            self._last_move_lbl.config(text=f"{num}{dots} {before.san(move)}")
        else:
            self._last_move_lbl.config(text="start")
        self._draw_graph()

    def _review_marker(self) -> Optional[int]:
        """Graph index of the shown position (None: not reviewing / start)."""
        rv = self._review
        return rv["ply"] - 1 if rv and rv["ply"] else None

    def _review_graph_click(self, e):
        """Click on a graph: show the position after that move."""
        rv, geom = self._review, getattr(self, "_metric_geom", None)
        if not rv or not geom:
            return
        ml, pw, n = geom
        if n < 2 or not ml - 10 <= e.x <= ml + pw + 10:
            return
        i = round((e.x - ml) / pw * (n - 1))
        self._review_show(max(0, min(len(rv["nodes"]) - 1, i + 1)))

    def _open_file_dialog(self):
        """📂: ask what to open, a tournament (to continue it) or a finished game."""
        if self._tournament_running or self.game_in_progress:
            return
        tk, BG = self._tk, "#1a1a1a"
        win = tk.Toplevel(self.root)
        win.title("Open")
        win.configure(bg=BG, padx=24, pady=18)
        win.resizable(False, False)
        win.transient(self.root)
        tk.Label(win, text="What do you want to open?", font=self._font(10),
                 fg="#cccccc", bg=BG).pack(pady=(4, 14))
        bf = tk.Frame(win, bg=BG)
        bf.pack()

        def _choose(open_file):
            win.destroy()
            open_file()

        BTN = dict(font=self._font(9), bg="#3a3a3a", relief="flat", padx=12, pady=4,
                   activebackground="#555555", cursor="hand2")
        first = tk.Button(bf, text="Tournament", fg="#ffcc44", activeforeground="#ffdd66",
                          command=lambda: _choose(self._open_tournament_file), **BTN)
        first.pack(side="left", padx=(0, 8))
        tk.Button(bf, text="Finished game", fg="#cccccc", activeforeground="white",
                  command=lambda: _choose(self._open_game_file), **BTN
                  ).pack(side="left", padx=(0, 8))
        tk.Button(bf, text="Cancel", fg="#888888", activeforeground="white",
                  command=win.destroy, **BTN).pack(side="left")
        win.bind("<Escape>", lambda e: win.destroy())
        self._center_dialog(win)
        win.grab_set()
        first.focus_set()

    def _open_game_file(self):
        """Open a game log and step through it."""
        if self._tournament_running or self.game_in_progress:
            return
        from tkinter import filedialog
        os.makedirs(GAMES_DIR, exist_ok=True)
        path = filedialog.askopenfilename(
            title="Open game", initialdir=GAMES_DIR, parent=self.root,
            filetypes=[("PGN game", "*.pgn"), ("All files", "*.*")])
        if not path:
            return
        try:
            with open(path, encoding="utf-8-sig", errors="replace") as f:
                game = chess.pgn.read_game(f)
        except OSError as e:
            self._status.config(text=f"Could not open {os.path.basename(path)}: {e}")
            return
        if game is None or game.errors or not any(True for _ in game.mainline()):
            self._status.config(text=f"No game with moves in {os.path.basename(path)}")
            return
        if self._tournament_running or self.game_in_progress:
            return   # started while the file dialog was open
        self.start_review(game, path=path)
