"""GUI mode: wires the main window to games and tournaments."""

import chess
import datetime
import os
import sys
import threading
from typing import Optional
from .engine import UCIEngine, restart_engine
from .formatting import fmt_duration
from .game import Game, print_summary
from .gui.board import load_piece_sprites
from .gui.splash import SplashWindow
from .gui.window import ChessGUI
from .settings import default_time_control, load_last_engines, load_time_settings, save_engine_history, save_last_engines, save_engine_info, save_time_settings, write_json_atomic
from .tournament import FORMAT_NAMES, Tournament, check_elo_config, named_save_path, new_autosave_path, tournament_name, CURRENT_TOURNAMENT_FILE, FINISHED_TOURNAMENT_FILE, TOURNAMENT_STATE_VERSION, load_tournament_file, remove_current_tournament


def run_gui(args):
    # ── GUI mode ──
    # Validate any paths given on the command line
    if args.white_engine and not os.path.isfile(args.white_engine):
        sys.exit(f"Error: engine not found (--w): {args.white_engine}")
    if args.black_engine and not os.path.isfile(args.black_engine):
        sys.exit(f"Error: engine not found (--b): {args.black_engine}")

    # Time control: saved GUI settings, overridden by --time / --increment
    tc = load_time_settings() or default_time_control()
    if args.time is not None or args.increment is not None:
        tc = default_time_control(
            args.time if args.time is not None else tc["white_time"],
            args.increment if args.increment is not None else tc["white_inc"],
        )

    state: dict = {
        "game": None, "thread": None, "stop": threading.Event(),
        "result": "*", "pgn": None,
        "white": None, "black": None,
        "game_launched": False,
        "tc": tc,
        "tournament": None,   # {"stop", "engines", "thread"} while one runs
    }

    # Command-line engines take precedence; otherwise restore last session's.
    # Engines are not started here: a game starts its engines when ▶ is pressed.
    last = load_last_engines()
    for key, cli_path in (("white", args.white_engine), ("black", args.black_engine)):
        path = cli_path or (last.get(key) if last.get(key) and os.path.isfile(last[key]) else None)
        if path:
            state[key] = UCIEngine(path, os.path.splitext(os.path.basename(path))[0])

    splash = SplashWindow.create()
    preloaded: dict = {}

    def _startup():
        if splash:
            splash.status = "Loading…"
        try:   # preload the graphics libraries the main window needs
            import PIL.Image, PIL.ImageTk, PIL.ImageDraw, PIL.ImageChops  # noqa: F401
        except ImportError:
            pass
        # The slow part of building the main window; done here so the
        # splash keeps animating
        preloaded["pieces"] = load_piece_sprites()

    if splash:
        try:
            splash.run(_startup)
        except BaseException:
            splash.close()
            raise
    else:
        _startup()

    engines_ready = state["white"] is not None and state["black"] is not None
    white_name = state["white"].name if state["white"] else "—"
    black_name = state["black"].name if state["black"] else "—"

    # The main window is built hidden while the splash stays up, then shown
    try:
        gui = ChessGUI(white_name, black_name, engines_ready=engines_ready,
                       root=splash.take_root() if splash else None,
                       pieces=preloaded.get("pieces"))
        if splash:
            gui.show()
    finally:
        if splash:
            splash.close()
    gui.set_engines(state["white"], state["black"])
    if args.white_engine or args.black_engine:
        # Remember command-line choices (don't overwrite on a failed restore)
        save_last_engines(state["white"], state["black"])

    def start_game():
        if state["white"] is None or state["black"] is None:
            return   # an engine is still loading or not selected
        state["game_launched"] = True
        stop = threading.Event()
        state["stop"] = stop
        tc = state["tc"]
        game = Game(state["white"], state["black"], tc["white_time"], tc["white_inc"],
                    gui, stop, resume_event=gui._resume_event,
                    black_time=tc["black_time"], black_increment=tc["black_inc"])
        state["game"] = game

        def run():
            state["result"], state["pgn"] = game.run()
            if game.crashed_engine is not None:
                replace_crashed_engine(game.crashed_engine)
            if game.failed_engine is not None:
                gui.update(call=lambda: drop_failed_engine(game.failed_engine, game.start_error))

        t = threading.Thread(target=run, daemon=True)
        state["thread"] = t
        t.start()

    def drop_failed_engine(eng: UCIEngine, error: str):
        """Main thread: an engine failed to start when the game began. Clear
        its seat so it is not shown as playing."""
        if state["tournament"] is not None:
            return
        for key, color in (("white", chess.WHITE), ("black", chess.BLACK)):
            if state[key] is eng:
                state[key] = None
                gui._update_engine_name(color, "—")
        gui.set_engines(state["white"], state["black"])
        gui._apply({"play_btn_enabled": False})
        gui.update(status=f"{eng.name} failed to start: {error} — click the name to pick an engine")

    def replace_crashed_engine(old: UCIEngine):
        """Game thread: restart an engine that stopped responding."""
        key = ("white" if state["white"] is old else
               "black" if state["black"] is old else None)
        if key is None:
            return   # already replaced (engine changed meanwhile)
        print(f"  {old.name} stopped responding — restarting it")
        gui.update(status=f"{old.name} stopped responding — restarting it…")
        try:
            new = restart_engine(old)
        except Exception as e:
            print(f"  {old.name}: restart failed ({e})")
            gui.update(status=f"{old.name} stopped responding and could not be restarted: {e}")
            return
        if state[key] is not old:   # replaced by the user meanwhile
            new.quit()
            return
        state[key] = new

        def _done():
            gui.set_engines(state["white"], state["black"])
            gui.update(status=f"{old.name} stopped responding and was restarted")
        gui.update(call=_done)

    def restart():
        state["stop"].set()
        gui.update(reset_play_btn=True)
        gui.reset()
        gui.root.after(300, start_game)

    def change_engine(color: chess.Color, new_path: str):
        """Main thread. The engine is loaded right away; until it has loaded,
        nobody is shown in its seat and ▶ is disabled, and the game that was
        set up (with the old engine) is discarded."""
        name = os.path.splitext(os.path.basename(new_path))[0]
        key = "white" if color == chess.WHITE else "black"
        token = object()   # a newer pick for the same seat wins
        state[f"loading_{key}"] = token
        old = state[key]
        state[key] = None
        state["stop"].set()   # the waiting game still has the old engine
        gui.set_engines(state["white"], state["black"])
        gui.reset()
        gui.reset_play_button()
        gui._apply({"play_btn_enabled": False})
        gui._update_engine_name(color, "—")
        gui.update(status=f"Starting {name}…")

        def _do_start():
            if old:
                old.quit()
            new_eng = UCIEngine(new_path, name)
            try:
                new_eng.start()
                err = None
            except Exception as e:
                err = e
            gui.update(call=lambda: _loaded(new_eng, err))

        def _loaded(new_eng: UCIEngine, err):
            if state.get(f"loading_{key}") is not token:
                new_eng.quit()   # replaced by a newer pick meanwhile
                return
            state[f"loading_{key}"] = None
            if err is not None:
                new_eng.quit()
                gui.update(status=f"{name} failed to start: {err}")
                return
            save_engine_history(new_path)
            state[key] = new_eng
            save_last_engines(state["white"], state["black"])
            if state["tournament"] is not None:
                return   # shown when the tournament ends (finish_tournament)
            gui.set_engines(state["white"], state["black"])
            gui._update_engine_name(color, name)
            if state["white"] is None:
                gui.update(status=f"{name} ready — click ♙ White name to select its engine")
            elif state["black"] is None:
                gui.update(status=f"{name} ready — click ♟ Black name to select its engine")
            elif state["tournament"] is None:
                gui._apply({"play_btn_enabled": True})
                start_game()   # waits for ▶
                gui.root.after(200, lambda: gui.update(status=f"{name} ready — press ▶ to start"))

        threading.Thread(target=_do_start, daemon=True).start()

    def swap_colors():
        state["white"], state["black"] = state["black"], state["white"]
        w_name = state["white"].name if state["white"] else "—"
        b_name = state["black"].name if state["black"] else "—"
        gui.set_engines(state["white"], state["black"])
        save_last_engines(state["white"], state["black"])
        gui.update(engine_changed=(chess.WHITE, w_name))
        gui.update(engine_changed=(chess.BLACK, b_name))
        restart()

    def apply_settings(new_tc: dict):
        state["tc"] = new_tc
        save_time_settings(new_tc)
        if gui.tournament_running:
            gui.update(status="Time control saved — applies to normal games")
        elif gui.game_in_progress:
            gui.update(status="Time control saved — applies from the next game")
        elif state["game_launched"]:
            restart()   # not started yet / game over: reload clocks now

    # ── Tournament mode ──
    # Tournament games use their own engine processes, so the White/Black
    # engines of normal mode stay loaded and come back when it ends.

    def start_tournament(cfg: dict):
        """cfg: a new tournament from the setup dialog ({"engines", "format",
        "count", "time", "inc"}), or {"resume": state} to continue a saved one.
        A tournament always starts paused: the first game waits for ▶."""
        if state["tournament"] is not None:
            return
        tour = {"stop": threading.Event(), "engines": [], "thread": None}
        state["tournament"] = tour
        state["stop"].set()          # stop any normal game
        gui.enter_tournament_mode(paused=True,
                                  name=tournament_name(cfg.get("resume") or cfg))
        t = threading.Thread(target=run_tournament, args=(cfg, tour), daemon=True)
        tour["thread"] = t
        t.start()

    def stop_tournament():
        tour = state["tournament"]
        if tour:
            tour["stop"].set()
            gui.update(status="Ending tournament…")

    def tournament_info() -> Optional[dict]:
        """Main thread: what the running tournament allows to change, for
        the Tournament dialog while paused. None while engines are starting."""
        tour = state["tournament"]
        ctl = tour and tour.get("ctl")
        if not ctl:
            return None
        with ctl["lock"]:
            t = ctl["tourney"]
            fresh = not t.games and not ctl["game_started"]
            min_c = 1 if fresh else t.min_count(ctl["round"])
            st = ctl["make_state"]()
            return {"fresh": fresh, "done": bool(tour.get("done")),
                    "format": t.fmt, "count": t.count,
                    "min_count": min_c, "auto_pause": tour["auto_pause"],
                    "engines": [e["path"] for e in st["engines"]],
                    "time": st["time"], "inc": st["inc"], "load_two": st["load_two"],
                    "names": [e["name"] for e in st["engines"]], "elo": t.elo,
                    "name": st["name"], "autosave": st["autosave"]}

    def edit_tournament(ch: dict):
        """Main thread: change rounds / matches, auto-pause and engine loading
        of the running tournament ({"count", "auto_pause", "load_two", "elo"})."""
        tour = state["tournament"]
        ctl = tour and tour.get("ctl")
        if not ctl:
            return
        tour["auto_pause"] = bool(ch.get("auto_pause", tour["auto_pause"]))
        # Takes effect from the next game: engines start when a game needs
        # them, and with load_two the others are unloaded before each game
        load_two = bool(ch.get("load_two", tour["load_two"]))
        if load_two and not tour["load_two"]:
            # Unload the engines that don't play the next game now (in the
            # background: quitting an engine can take a moment)
            with ctl["lock"]:
                cur = ctl["tourney"].current
            playing = {tour["engines"][i] for i in cur[1:]} if cur else set()
            idle = [eng for eng in tour["engines"] if eng not in playing]
            threading.Thread(target=lambda: [eng.quit() for eng in idle],
                             daemon=True).start()
        tour["load_two"] = load_two
        with ctl["lock"]:
            t = ctl["tourney"]
            if "count" in ch and int(ch["count"]) != t.count:
                t.set_count(max(int(ch["count"]), t.min_count(ctl["round"])))
            if "elo" in ch:   # Elo is recomputed from all games played
                t.elo = check_elo_config(ch["elo"])
            # A finished tournament given more rounds plays on (see wait_finished)
            extended = bool(tour.get("done")) and t.total_rounds > ctl["round"] + 1
        ctl["autosave"]()
        if extended:
            gui.show_tournament_extended()
            gui.update(status="Tournament extended — press ▶ to play the next game")
        gui._render_tournament(ctl["snap"]("finished" if tour.get("done") and not extended
                                           else "running"))

    def restart_tournament(cfg: dict):
        """Main thread: replace a tournament that has not played a game yet
        with a new setup (cfg as for start_tournament)."""
        tour = state["tournament"]
        if not tour:
            start_tournament(cfg)
            return
        tour["restart_cfg"] = cfg
        tour["stop"].set()
        gui.update(status="Restarting tournament…")

    def run_tournament(cfg: dict, tour: dict):
        """Tournament thread. The state (engines, time control, pairings and
        results so far) is autosaved to CURRENT_TOURNAMENT_FILE whenever it
        changes, so an app that is closed mid-tournament resumes it on the
        next start; the game that was in progress is replayed."""
        stop = tour["stop"]
        if state["thread"]:
            state["thread"].join(timeout=5)   # let the normal game wind down
        resume = cfg.get("resume")
        if resume:
            eng_cfg = [(e["name"], e["path"]) for e in resume["engines"]]
            t_time, t_inc = resume["time"], resume["inc"]
            try:   # e.g. continued from a file: make sure a crash keeps it
                write_json_atomic(CURRENT_TOURNAMENT_FILE, resume)
            except OSError as e:
                print(f"  Could not autosave tournament: {e}")
        else:
            eng_cfg = cfg["engines"]
            t_time, t_inc = cfg["time"], cfg["inc"]
        auto_pause = bool((resume or cfg).get("auto_pause", False))
        # Load only the two engines of the current game (saves memory);
        # otherwise all engines are loaded up front
        load_two = bool((resume or cfg).get("load_two", False))
        tour["load_two"] = load_two
        tc_text = f"{fmt_duration(t_time)} + {t_inc:g}s"
        t_name = tournament_name(resume or cfg)
        # Kept up to date after every game, and never removed: the tournament
        # can always be continued from it (Continue from file…), also after a
        # crash. A resumed (or restarted) tournament keeps writing to its file.
        autosave_path = ((resume or cfg).get("autosave")
                         or (named_save_path(cfg["name"]) if cfg.get("name")
                             else new_autosave_path()))

        engines, failed = [], []
        for name, path in eng_cfg:
            if stop.is_set():
                break
            eng = UCIEngine(path, name)
            try:
                if load_two:
                    if not os.path.isfile(path):
                        raise RuntimeError(f"file not found: {path}")
                else:
                    gui.update(status=f"Tournament: starting {name}…")
                    eng.start()
                engines.append(eng)
                tour["engines"].append(eng)
                save_engine_history(path)
            except Exception as e:
                print(f"  {name}: failed to start ({e}) — left out of the tournament")
                gui.update(status=f"{name} failed to start — left out")
                failed.append(name)
                eng.quit()
                if resume:
                    break   # a resumed tournament needs all of its engines

        if len(engines) < 2 or stop.is_set() or (resume and failed):
            for eng in engines:
                eng.quit()
            if stop.is_set():
                msg = "Tournament stopped"
            elif resume:
                msg = f"Could not resume the tournament: {failed[0]} failed to start"
            else:
                msg = "Tournament aborted: fewer than 2 engines started"
            if resume and resume.get("autosave"):
                msg += f" — it is saved in {os.path.basename(resume['autosave'])}"
            gui.update(call=lambda: finish_tournament(None, msg))
            return

        if resume:
            tourney = Tournament.from_dict(resume["tournament"])
        else:
            tourney = Tournament([e.name for e in engines], cfg["format"], cfg["count"])
            tourney.elo = check_elo_config(cfg.get("elo"))
        fmt_name = FORMAT_NAMES[tourney.fmt]

        def result_text(final_snap: dict) -> str:
            """Who won; for an Elo estimate, the highest estimated engine."""
            rows = final_snap["rows"]
            if tourney.fmt == "elo":
                est = [r for r in rows if r["games"] and not r["elo_fixed"]]
                return (f"highest estimate: {est[0]['name']} ({est[0]['elo']})"
                        if est else "no games played")
            return "winner: " + ", ".join(r["name"] for r in rows if r["rank"] == 1)

        def update_engine_elos():
            """Elo estimate: write each estimated engine's Elo to its engine
            info, so it is its known Elo from now on (fixed engines keep theirs)."""
            if tourney.fmt != "elo":
                return
            with lock:
                ratings = tourney.elo_history()[-1]
                fixed = tourney.elo_fixed()
                played = {i for g in tourney.games for i in (g["white"], g["black"])}
            for i in played:
                if not fixed[i]:
                    try:
                        save_engine_info(engines[i].path, {"elo": int(round(ratings[i]))})
                    except OSError as e:
                        print(f"  Could not save the Elo of {engines[i].name}: {e}")

        tour["auto_pause"] = auto_pause
        lock = threading.RLock()   # guards tourney against edits from the GUI

        def make_state() -> dict:
            with lock:
                return {"kind": "chess_player tournament",
                        "version": TOURNAMENT_STATE_VERSION, "name": t_name,
                        "saved": datetime.datetime.now().isoformat(timespec="seconds"),
                        "engines": [{"name": e.name, "path": os.path.abspath(e.path)}
                                    for e in engines],
                        "time": t_time, "inc": t_inc, "auto_pause": tour["auto_pause"],
                        "load_two": tour["load_two"], "autosave": autosave_path,
                        "tournament": tourney.to_dict()}

        def autosave():
            st = make_state()
            try:
                write_json_atomic(CURRENT_TOURNAMENT_FILE, st)
            except OSError as e:
                print(f"  Could not autosave tournament: {e}")
            try:
                os.makedirs(os.path.dirname(autosave_path), exist_ok=True)
                write_json_atomic(autosave_path, st)
            except OSError as e:
                print(f"  Could not autosave tournament to {autosave_path}: {e}")

        def snap(status: str = "running") -> dict:
            with lock:
                return tourney.snapshot(status, tc_text)

        # For editing from the GUI while paused (see edit_tournament)
        ctl = {"lock": lock, "tourney": tourney, "round": 0, "game_started": False,
               "make_state": make_state, "autosave": autosave, "snap": snap}
        tour["ctl"] = ctl

        autosave()
        print(f"Tournament is autosaved after every game to {autosave_path}")
        gui.update(tournament=snap())

        def wait_resume() -> bool:
            """Block while paused. False if the tournament was stopped."""
            if not gui._resume_event.is_set() and not stop.is_set():
                gui.update(status="Tournament paused — press ▶ to play the next game")
            while not gui._resume_event.wait(timeout=0.1):
                if stop.is_set():
                    return False
            return not stop.is_set()

        def wait_finished() -> bool:
            """All rounds are played: keep the last game and the standings on
            screen until the user ends the tournament (✓) or extends it with
            more rounds (♛ Tournament). True if it was extended."""
            final_snap = snap("finished")
            msg = f"{t_name} finished — {result_text(final_snap)}"
            print(f"\n{msg}")
            for r in final_snap["rows"]:
                print(f"  {r['rank']:>2}. {r['name']:<24} {r['points']:>5g} pts"
                      f"   SB {r['sb']:.2f}   (+{r['wins']} ={r['draws']} -{r['losses']})")
            tour["done"] = True
            gui.update(call=gui.show_tournament_done, tournament=final_snap,
                       status=msg + " — press ✓ to end it, or extend it with ♛ Tournament")
            while not stop.wait(timeout=0.1):
                with lock:
                    if tourney.total_rounds > rnd:
                        tour["done"] = False
                        return True
            return False

        rnd = 0
        finished = False
        while not stop.is_set():
            with lock:
                # The number of rounds may change while paused
                more = rnd < tourney.total_rounds
            if not more:
                if wait_finished():
                    continue   # extended: play the new rounds
                finished = True   # ended with ✓
                break
            with lock:
                ctl["round"] = rnd
                pairs, bye = tourney.pairings(rnd)
                if bye is not None and tourney.fmt == "swiss" and not tourney.has_bye(rnd):
                    tourney.record_bye(rnd, bye)
            autosave()   # fixes this round's pairings
            if tourney.fmt == "swiss":
                # Play the bottom boards first, so the leaders meet last
                pairs = pairs[::-1]
            for wi, bi in pairs:
                if tourney.has_game(rnd, wi, bi):
                    continue   # played before the tournament was resumed
                we, be = engines[wi], engines[bi]
                if tour["load_two"]:
                    # Unload the engines that don't play this game; the
                    # game loads its two when it starts
                    for eng in engines:
                        if eng is not we and eng is not be:
                            eng.quit()
                tourney.current = (rnd, wi, bi)
                ready = threading.Event()

                def _prep(we=we, be=be, ready=ready):
                    gui.prepare_tournament_game(we, be, t_time, t_time)
                    ready.set()

                # Show the next pairing right away, also while paused
                gui.update(call=_prep, tournament=snap())
                ready.wait(timeout=5)
                if tour["auto_pause"] and gui._resume_event.is_set():
                    gui._resume_event.clear()
                    gui.update(call=gui.show_paused)
                if not wait_resume():
                    tourney.current = None
                    break
                ctl["game_started"] = True
                print(f"\n=== Tournament round {rnd + 1}, game {len(tourney.games) + 1}"
                      f"/{tourney.total_games}: {we.name} vs {be.name} ===")
                game = Game(we, be, t_time, t_inc, gui, stop,
                            resume_event=gui._resume_event,
                            event=f"{fmt_name} tournament", round_=str(rnd + 1))
                result, _pgn = game.run()
                tourney.current = None
                if game.failed_engine is not None and not stop.is_set():
                    # Could not be loaded for this game: it loses by forfeit
                    result = "0-1" if game.failed_engine is we else "1-0"
                    game.reason = "failed to start"
                    gui.update(status=f"{game.failed_engine.name} failed to start — "
                                      f"loses the game by forfeit")
                crashed = game.crashed_engine
                if crashed is not None and not stop.is_set():
                    # Restart it so it can play its remaining games
                    print(f"  {crashed.name} stopped responding — restarting it")
                    gui.update(status=f"{crashed.name} stopped responding — restarting it…")
                    try:
                        new = restart_engine(crashed)
                        engines[engines.index(crashed)] = new
                        tour["engines"][tour["engines"].index(crashed)] = new
                        print(f"  {crashed.name}: restarted")
                    except Exception as e:
                        print(f"  {crashed.name}: restart failed ({e})")
                        gui.update(status=f"{crashed.name} could not be restarted: {e}")
                if stop.is_set() or result == "*":
                    break
                with lock:
                    tourney.record(rnd, wi, bi, result, game.reason)
                autosave()
                update_engine_elos()
                gui.update(tournament=snap())
                # Short pause so the final position and result can be seen
                if stop.wait(timeout=2.5):
                    break
            rnd += 1

        for eng in engines:
            eng.quit()
        final_snap = snap("finished" if finished else "stopped")
        if finished:
            msg = f"{t_name} finished — {result_text(final_snap)}"
        else:
            msg = f"{t_name} stopped"
        msg += f" — saved in {os.path.basename(autosave_path)}"
        gui.update(call=lambda: finish_tournament(msg))

    def finish_tournament(msg: str):
        """Main thread: leave tournament mode, close the tournament panel and
        set up a normal game again. The tournament is already saved."""
        tour = state["tournament"]
        state["tournament"] = None
        gui.exit_tournament_mode()
        if tour and tour.get("restart_cfg"):
            # Set up again before the first game: start the new tournament
            remove_current_tournament()
            start_tournament(tour["restart_cfg"])
            return
        gui._close_tournament_panel()
        w, b = state["white"], state["black"]
        gui.set_engines(w, b)
        gui._update_engine_name(chess.WHITE, w.name if w else "—")
        gui._update_engine_name(chess.BLACK, b.name if b else "—")
        gui.reset()
        # Apply directly (not via the queue) so the next game starts paused
        gui._apply({"play_btn_enabled": bool(w and b)})
        gui.reset_play_button()
        # The tournament is over (finished, or stopped by the user): don't resume it
        remove_current_tournament()
        if w and b:
            start_game()
            # start_game's first status update says "Press ▶"; show the result instead
            gui.root.after(1500, lambda: gui.update(status=msg))
        else:
            gui.update(status=msg + " — click the player names to select engines")

    gui.set_tournament_callbacks(start_tournament, stop_tournament,
                                 tournament_info, edit_tournament, restart_tournament)
    try:   # left by older versions, which could extend a finished tournament
        os.remove(FINISHED_TOURNAMENT_FILE)
    except OSError:
        pass

    gui.set_settings_callbacks(lambda: state["tc"], apply_settings)
    gui.set_restart_callback(restart)
    gui.set_swap_callback(swap_colors)
    gui.set_change_engine_callback(change_engine)

    # A tournament that was running when the app was closed: resume it
    resume_state = None
    if os.path.exists(CURRENT_TOURNAMENT_FILE):
        try:
            resume_state = load_tournament_file(CURRENT_TOURNAMENT_FILE, check_engines=False)
        except ValueError as e:
            print(f"Ignoring saved tournament: {e}")
            try:
                os.replace(CURRENT_TOURNAMENT_FILE, CURRENT_TOURNAMENT_FILE + ".invalid")
            except OSError:
                pass

    if resume_state:
        print("Resuming the tournament from the last session")
        gui.root.after(300, lambda: start_tournament({"resume": resume_state}))
    elif engines_ready:
        start_game()
    # else: user must select engines via the GUI before ▶ is enabled

    gui.root.mainloop()

    state["stop"].set()
    if state["thread"]:
        state["thread"].join(timeout=5)
    tour = state["tournament"]
    if tour:
        tour["stop"].set()
        tour["thread"].join(timeout=5)
        for eng in tour["engines"]:
            eng.quit()

    if state["white"]:
        state["white"].quit()
    if state["black"]:
        state["black"].quit()

    if args.pgn and state["pgn"]:
        with open(args.pgn, "w") as fh:
            print(state["pgn"], file=fh)
        print(f"PGN saved -> {args.pgn}")

    if state["white"] and state["black"]:
        print_summary(state["result"], state["white"], state["black"])
