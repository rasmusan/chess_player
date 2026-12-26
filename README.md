# Chess Player

A Windows desktop app that plays games and tournaments between UCI chess engines, for engine development and testing. It shows the board, clocks and per-move graphs, adjudicates every result, and saves each game as PGN.

- [Build and install](#build-and-install)
- [Run from source](#run-from-source)
- [Using the app](#using-the-app)
  - [Tournaments](#tournaments)
- [Where files are kept](#where-files-are-kept)
- [Command line](#command-line)
- [Project layout](#project-layout)

## Build and install

You need:

- Python 3.9+ on PATH
- Inno Setup 6: `winget install JRSoftware.InnoSetup`

From the repository folder, run:

```bat
build -Install
```

This builds the app and installs it for your user (no admin rights needed) in `%LOCALAPPDATA%\Programs\ChessPlayer\`, with a Start menu entry *Chess Player*. If the app is running, the installer closes it first. A new install upgrades the old one in place. Uninstall it from *Settings → Apps*.

| Command | What it does |
|---|---|
| `build` | Build `dist\ChessPlayer\` and the installer `dist\installer\ChessPlayerSetup-<version>.exe` |
| `build -Install` | …and install it |
| `build -Bump minor -Install` | Raise the version first (`major` / `minor` / `patch`), then build and install |
| `build -NoInstaller` | Only build `dist\ChessPlayer\ChessPlayer.exe` (Inno Setup not needed) |
| `build -Clean` | Rebuild from scratch, if a build behaves strangely |

The first build creates a virtualenv in `.venv-build` and installs the dependencies into it, so it takes longer. Later builds take about half a minute. The version is `__version__` in `chess_player/__init__.py`.

## Run from source

```bat
pip install -r requirements.txt
python -m chess_player
```

## Using the app

**Engines.** Click a player's name above or below the board to pick its engine. Engines are not included with the app. Any UCI engine `.exe` works. Engines used or added before are offered again (until removed), and the last White and Black engines are loaded on the next start. **Info…** (or a right-click on an engine) shows its name, path and author, and its Elo, which is either *Fixed* (a value you set; a reference in Elo tournaments) or *Evaluated* (the estimate from Elo tournaments and the number of games it is based on; read-only, *Clear* forgets it). The two values are kept apart: switching to *Fixed* starts from the estimate, and changing the fixed Elo leaves the estimate alone. **New profile…** there saves the engine with its own UCI options under a new name, e.g. Stockfish limited to 1500 Elo (*Limit strength*, for engines that support `UCI_LimitStrength` / `UCI_Elo`). A profile can also set a *Search limit* (a fixed depth, number of nodes or time per move) that replaces the clock for that engine: it then moves at once and plays at the same strength at any time control, which makes a weak engine a quick, steady opponent (its Elo is not known from the limit; set it as a fixed Elo once measured). A profile appears in the engine lists like any engine, and its limited Elo is its known Elo. Profiles are edited or deleted from their own *Info…*; other engines are taken off the lists with *Remove* there (the file stays).

**Playing.** ▶ starts or pauses the game and ■ stops it. When no game is running, that button becomes ⇆ and swaps colors. The panel of the side to move is highlighted, and next to each clock are the opponent's pieces that player is up (the net difference per piece type). A long engine name is shortened when they need the room; hover it for the full name. **☰** opens an engine's log window, with its UCI traffic and options.

**Stepping through a game.** When a game has finished, step through it with ← / → (Home / End for the start and the end), the step buttons (⏮ ◀ ▶ ⏭) in the button bar, the mouse wheel over the board, or a click on a graph. The board, the clocks and a marker on the graphs follow. **📂** → *Finished game* opens a saved game (a PGN from the game logs, see *Where files are kept*) and steps through it the same way, with its players, clocks and evals; ▶ (or picking an engine) goes back to your own game.

**Graphs.** The panel next to the board shows *Eval*, *Depth* and/or *Nodes* per move. Toggle them at the top of the panel.

**Section sizes.** Drag the dividers between the board, the graphs, the Elo graph and the tournament panel to change their widths, and the one between the standings and the recent results to change their heights. A divider only moves space between the two sections next to it. The board stays square, so it gets no larger than the window's height allows. Sizes are remembered. Double-click a divider to reset it, or right-click it to reset them all (also in ⚙).

**Settings (⚙).** Time and increment, the same for both engines or different per engine, the font size, and a reset of the section sizes.

**Results.** A game ends on checkmate, stalemate, threefold repetition, the 50-move rule, insufficient material, a lost clock, an illegal move or no move. An engine that uses more time for a move than it has left loses on time (0.1 s of overtime is allowed, in total, not per move); the increment is added only after a move made in time. For an illegal, malformed or missing move, the log shows the engine's UCI exchange for that move and the PGN's Reason names the move (or the `bestmove` line it sent). An engine that crashes or hangs is restarted after the game.

### Tournaments

Click **♛** (Tournament):

- **Engines:** select 2 or more (*Add all* / *Remove all*, or *Add engine…* from disk). The ••• right of an engine (or a right-click) opens its *Info…*.
- **Format:** *Round robin* (number of rounds, each engine meets every other once per round) *Swiss* (matches per engine; in each round, engines with similar scores meet, and the bottom boards play first), *Elo All* (matches per engine) or *Elo Single* (matches per opponent). In *Elo All* every estimated engine plays every round, and they keep the same number of games (one apart at most); one that falls behind, e.g. added late, catches up first, the others waiting. The same two engines don't meet in two rounds in a row unless they have no one else to play. Fixed engines play as opponents of estimated ones, never each other, and need no games of their own: two estimated engines rated alike meet often, even if fixed engines then sit out. When someone has to sit out, fixed engines take their turn like the others, but never catch up on games they missed. In *Elo Single* one engine (*Engine to rate*, one whose Elo isn't fixed) plays every other engine the set number of times, one game per round, with alternating colors; with *Fix Elo of others* (on by default) only its Elo is estimated, and the others keep theirs (an unknown one counts as the start Elo); turned off, each of the others is fixed or estimated by its own *Fixed* setting, as in *Elo All*. In *Elo All*, with a *Pairing: max ΔElo* each estimated engine meets the engines within that range of its estimate, equal ratings most often and those at the limit a tenth as often (the small drawing next to the setting); one with no engine in range plays the nearest rated.
- **Time / increment** for all games, and **Pause before each match**. Only the two engines of the current game are loaded at a time.
- **Estimate Elo:** adds an Elo column to the standings. Engines with a known Elo (set with *Info…*) start there; the rest start at the *Start Elo*. After each game a rating changes by at most the *Max ΔElo per game*: the *initial* value for an engine whose Elo is based on no games, going linearly to the *settled* value after the *Settled after* number of games, so new engines find their level quickly. Two equally rated engines with the same max trade half of it. When the tournament ends each estimated engine's Elo and its game count are saved to its info. Engines with a *Fixed* Elo (marked `*`) anchor the estimate and keep their Elo. *Ignore games lost on time* leaves those games out of the Elo (they still count as played). The **Elo** button in the graph panel (next to Eval / Depth / Nodes) plots each engine's Elo per round, below the other graphs; turn those off to see it larger, or click ⇥ in its title to give it a full-height column of its own right of the other graphs (the window grows by that column; ⇤ moves it back). Click an engine in the standings for its matches and the Elo it gained or lost in each. Elo can also be switched on or changed during a tournament: the new settings (including *Ignore games lost on time*) apply to the games still to come, and each game played keeps the Elo change it got when it ended. When an Elo tournament is resumed, an engine whose saved Elo has changed since (rated in another tournament meanwhile) continues from the saved Elo and game count; the Elo graph shows that as a step, marked with a ring, at the start of the round. While a game is running, a white and a black dot at the graph's right edge mark the two engines playing it.

A tournament starts paused with the first pairing on the board. Press ▶ to play. The panel on the right shows the standings (points, then Sonneborn-Berger; in the Elo formats by Elo, without points) and the results.

While the tournament is paused, **♛** (Tournament) still works. Before the first game you can change everything, including the engines. After that you can only change the number of rounds / matches, the auto-pause and the Elo estimate (**Apply**). **Stop** ends the tournament.

When all games are played, the last game stays on the board with its graphs and the engines stay loaded, and ■ becomes **✓**. To extend the tournament, raise the rounds / matches in **♛** (Tournament) and press **Apply**. **✓** (or **Stop** in the dialog) ends it, after asking whether to save it to a file. The engines can be changed again after that. An ended tournament can still be extended later: open the dialog with the same engines and format, raise the rounds / matches, and keep *Extend the finished tournament* checked.

The running tournament is saved after every game. If the app is closed or crashes, it resumes on the next start from the last completed game. It is also kept up to date in `tournamentsutosave_<date>-<time>.json`, which is never deleted, so you can always continue it with **📂** → *Tournament* (or **📂** in the tournament setup). Stopping it with **■** asks whether to save it to a file of your choice.

## Where files are kept

The installed app keeps its data in `%APPDATA%\chess_player\`. When run from source, it uses the repository folder.

- `games\`: every finished game as PGN, with each engine's eval and clock per move
- `tournaments\`: saved tournaments
- `chess_player.log`: output of the installed app
- `engine_profiles\`: engine profiles
- `.*.json`: settings, engine history and tournament state

## Command line

The installed `chess_player_cli.exe` (or `python -m chess_player`) takes options to preselect engines and time control, or to run a single game without a window:

```bat
chess_player_cli --w engine1.exe --b engine2.exe --time 120 --increment 2
chess_player_cli --w engine1.exe --b engine2.exe --nogui --pgn game.pgn
```

Run `chess_player_cli --help` for all options.

## Project layout

| Path | Contents |
|---|---|
| `chess_player/` | The app: `engine.py` (UCI), `game.py`, `tournament.py`, `settings.py`, `app.py` (GUI wiring), `cli.py` |
| `chess_player/gui/` | Main window (`window.py`) and its parts: board, graph, dialogs, tournament panel |
| `chess_player/assets/` | Piece images and the app icon |
| `tests/` | Unit tests: `python -m unittest` |
| `packaging/` | PyInstaller spec and Inno Setup script. The installer's `AppId` must never change, or upgrades install side by side |
| `build.cmd`, `build.ps1` | Build script |
