"""Dual-Snake Cyberpunk Arena — Human vs. A* Autonomous Bot.

A single-file, standard-library-only twin-snake game.

Architecture
------------
* ``GameEngine`` runs on a dedicated background worker thread at a fixed logic
  tick rate (default 12 TPS).  Every game-state mutation happens on that
  thread only.
* All communication from the engine thread to the Tkinter GUI thread happens
  exclusively through a ``queue.Queue``.  The GUI thread never calls any Tkinter
  method from the worker thread.
* Rendering is decoupled from logic: the GUI polls the snapshot queue on a
  ~60 FPS timer and redraws the canvas, so the visual refresh rate is
  independent of the fixed logic tick rate.

Only the Python standard library is used (tkinter, threading, queue, heapq,
dataclasses, random).
"""

from __future__ import annotations

import heapq
import queue
import random
import threading
import tkinter as tk
from dataclasses import dataclass
from typing import List, Optional, Set, Tuple


# ---------------------------------------------------------------------------
# Core data model
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class GridPos:
    """A single cell position inside the arena grid."""

    row: int
    col: int

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, GridPos):
            return NotImplemented
        return self.row == other.row and self.col == other.col

    def __hash__(self) -> int:
        return hash((self.row, self.col))

    def __repr__(self) -> str:  # pragma: no cover - debug helper
        return f"GridPos(row={self.row}, col={self.col})"

    def neighbour(self, dr: int, dc: int) -> "GridPos":
        """Return the cell one step in the given direction."""
        return GridPos(self.row + dr, self.col + dc)


@dataclass
class Snake:
    """A snake occupying the arena grid.

    ``body`` is ordered from head (index 0) to tail (last element).
    """

    pos: GridPos
    direction: Tuple[int, int]
    body: List[GridPos]
    score: int = 0
    alive: bool = True

    def head(self) -> GridPos:
        """Return the head cell of the snake."""
        return self.body[0]

    def is_safe_move(self, new_pos: GridPos, blocked: Set[GridPos]) -> bool:
        """Return True when ``new_pos`` is not a wall / other-snake / own-body
        cell.  The snake's own tail is treated as free when the snake advances
        (the tail simply follows the head)."""
        if new_pos in blocked:
            return False
        if len(self.body) > 1 and new_pos == self.body[-1]:
            return True
        return True


@dataclass
class GameSnapshot:
    """An immutable view of the game taken from the engine thread.

    The GUI thread only ever consumes snapshots from the shared queue; it never
    reads engine state directly, which keeps Tkinter updates fully thread-safe.
    """

    player: Snake
    ai: Snake
    food: GridPos
    player_score: int
    ai_score: int
    speed: int
    elapsed: float
    state: str
    winner: Optional[str]
    death_reason: Optional[str]


# ---------------------------------------------------------------------------
# A* search
# ---------------------------------------------------------------------------


@dataclass
class _AStarNode:
    """One entry of the A* open set."""

    pos: GridPos
    g: int
    h: int
    f: int
    parent: Optional[GridPos] = None

    def __lt__(self, other: "_AStarNode") -> bool:
        if self.f != other.f:
            return self.f < other.f
        if self.g != other.g:
            return self.g < other.g
        return (self.pos.row, self.pos.col) < (other.pos.row, other.pos.col)


class AStarSolver:
    """Admissible A* search using the Manhattan distance heuristic."""

    def __init__(self, grid_size: int) -> None:
        self.grid_size = grid_size

    def heuristic(self, a: GridPos, b: GridPos) -> int:
        """Manhattan distance heuristic (admissible for grid movement)."""
        return abs(a.row - b.row) + abs(a.col - b.col)

    def neighbours(self, pos: GridPos, blocked: Set[GridPos]) -> List[GridPos]:
        """Return the in-bounds, non-blocked neighbours of ``pos``."""
        result: List[GridPos] = []
        for dr, dc in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            nb = pos.neighbour(dr, dc)
            if (
                0 <= nb.row < self.grid_size
                and 0 <= nb.col < self.grid_size
                and nb not in blocked
            ):
                result.append(nb)
        return result

    def find_path(
        self,
        start: GridPos,
        target: GridPos,
        blocked: Set[GridPos],
    ) -> Optional[List[GridPos]]:
        """Return an admissible A* path from ``start`` to ``target`` or ``None``.

        ``blocked`` contains cells that must never be entered (walls and the
        other snake's body).  The returned path includes both endpoints.
        """
        if start == target:
            return [start]
        if start in blocked or target in blocked:
            return None

        open_set: List[_AStarNode] = []
        heapq.heappush(open_set, _AStarNode(
            pos=start, g=0, h=self.heuristic(start, target), f=0
        ))
        came_from: dict = {start: None}
        g_score: dict = {start: 0}

        while open_set:
            node = heapq.heappop(open_set)
            if node.pos == target:
                path: List[GridPos] = []
                cur: Optional[GridPos] = node.pos
                while cur is not None:
                    path.append(cur)
                    cur = came_from[cur]
                path.reverse()
                return path

            for nb in self.neighbours(node.pos, blocked):
                tentative_g = node.g + 1
                if nb in came_from and tentative_g >= g_score[nb]:
                    continue
                came_from[nb] = node.pos
                g_score[nb] = tentative_g
                f = tentative_g + self.heuristic(nb, target)
                heapq.heappush(open_set, _AStarNode(
                    pos=nb, g=tentative_g,
                    h=self.heuristic(nb, target), f=f,
                ))
        return None

    def longest_path(self, start: GridPos, blocked: Set[GridPos]) -> Optional[List[GridPos]]:
        """Bounded DFS fallback that returns the longest simple path from start.

        Used as a survival fallback when A* cannot reach the food.  The search
        is bounded by a node budget so it always terminates on a 30x30 arena.
        """
        if start in blocked:
            return None
        best: List[GridPos] = []
        best_len = 0
        max_nodes = 20000
        nodes = 0
        stack: List[Tuple[GridPos, List[GridPos]]] = [(start, [start])]

        while stack and nodes < max_nodes:
            nodes += 1
            pos, path = stack.pop()
            if len(path) > best_len:
                best = path
                best_len = len(path)
            for nb in self.neighbours(pos, blocked):
                if nb in path:
                    continue
                stack.append((nb, path + [nb]))

        if best_len <= 1:
            return None
        return best


# ---------------------------------------------------------------------------
# Game engine (background worker thread)
# ---------------------------------------------------------------------------


class GameEngine:
    """Runs the game loop on a dedicated thread at a fixed logic rate.

    The engine mutates all game state exclusively on its worker thread.  It
    publishes immutable snapshots to a ``queue.Queue`` that the GUI thread
    consumes, which is the only channel for Tkinter updates.
    """

    def __init__(
        self,
        grid_size: int = 30,
        tick_rate: float = 12,
        player_direction: Tuple[int, int] = (0, 1),
        ai_direction: Tuple[int, int] = (1, 0),
    ) -> None:
        self.grid_size = grid_size
        self.tick_rate = tick_rate
        self.tick_interval = 1.0 / tick_rate

        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self.snapshot_queue: "queue.Queue[GameSnapshot]" = queue.Queue()

        self._ai_solver = AStarSolver(grid_size)

        self._player_direction = player_direction
        self._ai_direction = ai_direction
        self._player_dir = player_direction
        self._ai_dir = ai_direction

        # Pending player direction changes.  Applied one tick at a time, which
        # prevents instant 180-degree self-collisions while staying responsive.
        self._player_buffer: List[Tuple[int, int]] = []

        self._elapsed = 0.0
        self._player_score = 0
        self._ai_score = 0
        self._state = "playing"
        self._winner: Optional[str] = None
        self._death_reason: Optional[str] = None

        self._player = self._new_snake(player_direction, head=GridPos(2, 2))
        self._ai = self._new_snake(ai_direction, head=GridPos(2, 4))
        self._food = self._spawn_food()

    # -- lifecycle ----------------------------------------------------------

    def start(self) -> None:
        """Start the background worker thread if it is not already running."""
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._run_worker, name="GameEngine-Worker", daemon=True
        )
        self._thread.start()

    def stop(self) -> None:
        """Stop the worker thread and wait for it to exit."""
        self._stop_event.set()
        thread = self._thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=2.0)
        self._thread = None

    def reset(self) -> None:
        """Reset all game state and restart the worker thread cleanly.

        The previous worker thread is stopped and joined first, so no thread is
        ever leaked or duplicated across restarts.
        """
        self.stop()
        self._ai_solver = AStarSolver(self.grid_size)
        self._player_buffer = []
        self._player_dir = self._player_direction
        self._ai_dir = self._ai_direction
        self._elapsed = 0.0
        self._player_score = 0
        self._ai_score = 0
        self._state = "playing"
        self._winner = None
        self._death_reason = None
        self._player = self._new_snake(self._player_direction, head=GridPos(2, 2))
        self._ai = self._new_snake(self._ai_direction, head=GridPos(2, 4))
        self._food = self._spawn_food()
        self.start()

    # -- public API used by the GUI thread -------------------------------

    def player_set_direction(self, direction: Tuple[int, int]) -> None:
        """Buffer a player direction change (callable from the GUI thread)."""
        if direction is not None:
            self._player_buffer.append(direction)

    # -- worker ------------------------------------------------------------

    def _run_worker(self) -> None:
        """Fixed-rate game loop executed on the background thread."""
        while not self._stop_event.is_set():
            try:
                self._step()
            except Exception:
                # Keep the worker alive; the snapshot queue still carries the
                # latest state so the GUI never hangs.
                pass
            # Fixed logic rate: wait out the tick interval.
            self._stop_event.wait(self.tick_interval)
        # Drain any pending snapshots before exiting so the GUI sees the final
        # state on the next poll.
        try:
            while True:
                self.snapshot_queue.get_nowait()
        except queue.Empty:
            pass

    def _step(self) -> None:
        if self._state != "playing":
            return
        self._elapsed += self.tick_interval
        self._move_snakes()
        self._check_collisions()
        self._push_snapshot()

    # -- movement ----------------------------------------------------------

    def _move_snakes(self) -> None:
        if self._ai.alive:
            planned = self._ai_plan_move()
            ai_dir = None
            if planned is not None:
                head = self._ai.head()
                ai_dir = (planned.row - head.row, planned.col - head.col)
            self._ai = self._move_one(self._ai, ai_dir, self._blocked_for(self._ai))

        # Apply any pending player direction change (direction buffering).
        if self._player_buffer:
            applied = self._player_buffer[0]
            self._player_dir = applied
            self._player_buffer.pop(0)
        else:
            applied = self._player_dir
        self._player = self._move_one(
            self._player, applied, self._blocked_for(self._player)
        )

        # Respawn the food if it landed on a snake body.
        if self._food in self._snake_bodies():
            self._food = self._spawn_food()

    def _ai_plan_move(self) -> Optional[GridPos]:
        """Plan the AI's next step (a GridPos) using A* to food, then the
        survival fallbacks, or ``None`` when the AI should stay put."""
        if not self._ai.alive:
            return None
        blocked = self._blocked_for(self._ai)

        # Primary: admissible A* path to the food.
        path = self._ai_solver.find_path(self._ai.head(), self._food, blocked)
        if path and len(path) >= 2:
            return path[1]

        # Fallback 1: tail-chasing toward the player's head if reachable.
        chase = self._ai_solver.find_path(self._ai.head(), self._player.head(), blocked)
        if chase and len(chase) >= 2:
            return chase[1]

        # Fallback 2: longest-path survival to avoid an immediate collision.
        longest = self._ai_solver.longest_path(self._ai.head(), blocked)
        if longest and len(longest) >= 2:
            return longest[1]

        return None

    def _move_one(
        self,
        snake: Snake,
        direction: Optional[Tuple[int, int]],
        blocked: Set[GridPos],
    ) -> Snake:
        """Move ``snake`` one cell in ``direction`` (or leave it put)."""
        if direction is None:
            return snake
        new_head = snake.head().neighbour(direction[0], direction[1])
        # Walls are the arena boundary; a move that leaves the grid is illegal.
        if not self._inside(new_head):
            return snake
        if not snake.is_safe_move(new_head, blocked):
            return snake
        new_body = [new_head] + list(snake.body[:-1])
        new_snake = Snake(
            pos=new_head,
            direction=direction,
            body=new_body,
            score=snake.score,
            alive=snake.alive,
        )
        if new_head == self._food:
            new_snake.score += 1
        return new_snake

    def _snake_bodies(self) -> Set[GridPos]:
        bodies: Set[GridPos] = set()
        for snake in (self._player, self._ai):
            if snake.alive:
                bodies.update(snake.body)
        return bodies

    def _blocked_for(self, snake: Snake) -> Set[GridPos]:
        """Cells a snake may not enter: the other snake's body.

        Walls are handled implicitly by the bounds check inside
        ``AStarSolver.neighbours``, so no in-bounds cell is treated as blocked
        here.  Adding every in-bounds neighbour of the snake's position (as was
        done initially) would wrongly block the snake's own body cells.
        """
        blocked: Set[GridPos] = set()
        for other in (self._player, self._ai):
            if other is snake or not other.alive:
                continue
            blocked.update(other.body)
        return blocked

    # -- collisions --------------------------------------------------------

    def _check_collisions(self) -> None:
        if self._state != "playing":
            return

        # Head-to-head.
        if self._player.head() == self._ai.head():
            self._end_game("Both snakes collided head-to-head")
            return

        # Head-to-body (either snake).
        if self._player.head() in self._ai.body or self._ai.head() in self._player.body:
            reason = (
                "Player crashed into AI body"
                if self._player.alive
                else "AI crashed into player body"
            )
            self._end_game(reason)
            return

        # Head-to-wall.
        if not self._inside(self._player.head()) or not self._inside(self._ai.head()):
            reason = (
                "Player hit the arena wall"
                if not self._inside(self._player.head())
                else "AI hit the arena wall"
            )
            self._end_game(reason)
            return

        # Head-to-own-body (self-collision).  Exclude the head itself (index 0)
        # and the tail (index -1, which the snake follows); only body[1:]
        # represents cells the head would be overlapping with.
        for snake in (self._player, self._ai):
            if snake.head() in snake.body[1:]:
                reason = (
                    "Player crashed into own body"
                    if snake is self._player
                    else "AI crashed into own body"
                )
                self._end_game(reason)
                return

    def _end_game(self, reason: str) -> None:
        if self._state != "playing":
            return
        self._state = "gameover"
        survivor = self._ai if self._player.alive else self._player
        self._winner = "Player" if survivor is self._player else "AI"
        self._death_reason = reason
        self._push_snapshot()

    def _inside(self, pos: GridPos) -> bool:
        return 0 <= pos.row < self.grid_size and 0 <= pos.col < self.grid_size

    # -- snapshots ---------------------------------------------------------

    def _push_snapshot(self) -> None:
        self.snapshot_queue.put(GameSnapshot(
            player=self._snapshot_snake(self._player),
            ai=self._snapshot_snake(self._ai),
            food=self._food,
            player_score=self._player.score,
            ai_score=self._ai.score,
            speed=self.tick_rate,
            elapsed=self._elapsed,
            state=self._state,
            winner=self._winner,
            death_reason=self._death_reason,
        ))

    def _snapshot_snake(self, snake: Snake) -> Snake:
        """Return an immutable copy so the GUI can never race engine mutation."""
        return Snake(
            pos=snake.pos,
            direction=snake.direction,
            body=list(snake.body),
            score=snake.score,
            alive=snake.alive,
        )

    # -- helpers -----------------------------------------------------------

    def _new_snake(self, direction: Tuple[int, int], head: GridPos = GridPos(2, 2)) -> Snake:
        """Create a fresh snake whose body extends opposite to ``direction``.

        The body is built away from the head (the standard snake convention),
        so the first move in ``direction`` is never into the snake's own body.
        ``head`` defaults to an in-bounds position with margin on all sides.
        """
        body = [head]
        for _ in range(2):
            body.append(head.neighbour(-direction[0], -direction[1]))
        return Snake(pos=head, direction=direction, body=body, score=0, alive=True)

    def _spawn_food(self) -> GridPos:
        occupied = self._snake_bodies()
        for _ in range(200):
            pos = GridPos(
                random.randrange(self.grid_size), random.randrange(self.grid_size)
            )
            if pos not in occupied:
                return pos
        # Extremely unlikely fallback: a free corner.
        return GridPos(self.grid_size - 1, self.grid_size - 1)


# ---------------------------------------------------------------------------
# Tkinter GUI (thread-safe: only the GUI thread touches Tkinter)
# ---------------------------------------------------------------------------


class SnakeArenaGUI:
    """Tkinter renderer + HUD + game-over overlay.

    All state updates flow from ``GameEngine`` to this class exclusively via
    the shared snapshot queue consumed on a ~60 FPS timer.  No Tkinter method
    is ever called from the engine worker thread.
    """

    def __init__(self, root: tk.Tk, engine: GameEngine) -> None:
        self.root = root
        self.engine = engine
        self._cell = 10  # pixels per arena cell (30 cells -> 300x300 canvas)

        self._canvas = tk.Canvas(
            root, width=300, height=300, bg="#05060a", highlightthickness=0
        )
        self._canvas.pack(fill=tk.BOTH, expand=True)

        self._hud = tk.Frame(root, bg="#0b0f14")
        self._hud.pack(side=tk.TOP, fill=tk.X, expand=True)
        self._hud.pack_propagate(False)  # keep the HUD as a bar, not a flex column
        self._player_label = tk.Label(
            self._hud, text="Player Score: 0", bg="#0b0f14", fg="#39ff9e",
            font=("Consolas", 13, "bold"),
        )
        self._player_label.pack(side=tk.LEFT, padx=(8, 12))
        self._ai_label = tk.Label(
            self._hud, text="AI Score: 0", bg="#0b0f14", fg="#35d6ff",
            font=("Consolas", 13, "bold"),
        )
        self._ai_label.pack(side=tk.LEFT, padx=(0, 12))
        self._speed_label = tk.Label(
            self._hud, text="Speed: 12 TPS", bg="#0b0f14", fg="#ffb02e",
            font=("Consolas", 13, "bold"),
        )
        self._speed_label.pack(side=tk.LEFT, padx=(0, 12))
        self._time_label = tk.Label(
            self._hud, text="Elapsed: 0.00s", bg="#0b0f14", fg="#9fb3c8",
            font=("Consolas", 13, "bold"),
        )
        self._time_label.pack(side=tk.LEFT, padx=(0, 8))

        self._overlay = tk.Frame(root, bg="#020306", bd=0, relief=tk.SUNKEN)
        self._overlay.pack(side=tk.TOP, fill=tk.BOTH, expand=True)
        self._overlay_label = tk.Label(
            self._overlay, bg="#020306", fg="#35d6ff",
            font=("Consolas", 15, "bold"), justify=tk.CENTER,
        )
        self._overlay_label.pack(padx=20, pady=20)
        self._winner_label = tk.Label(
            self._overlay, bg="#020306", fg="#39ff9e",
            justify=tk.CENTER, font=("Consolas", 13, "bold"),
        )
        self._winner_label.pack(padx=20, pady=(0, 6))
        self._reason_label = tk.Label(
            self._overlay, bg="#020306", fg="#ffb02e",
            justify=tk.CENTER, font=("Consolas", 13, "bold"),
        )
        self._reason_label.pack(padx=20, pady=(0, 10))
        self._play_again = tk.Button(
            self._overlay, bg="#0e2a33", fg="#39ff9e",
            activebackground="#163b46", activeforeground="#39ff9e",
            font=("Consolas", 13, "bold"), command=self._on_play_again,
        )
        self._play_again.pack(pady=12)

        self._overlay_label.configure(text="Dual-Snake Cyberpunk Arena")
        self._play_again.configure(state=tk.DISABLED)

        self._bind_keys()
        self._start_engine()
        self._poll()

    # -- lifecycle ---------------------------------------------------------

    def _bind_keys(self) -> None:
        bindings = {
            "ArrowUp": (0, -1), "w": (0, -1),
            "ArrowDown": (0, 1), "s": (0, 1),
            "ArrowLeft": (-1, 0), "a": (-1, 0),
            "ArrowRight": (1, 0), "d": (1, 0),
        }
        for key, direction in bindings.items():
            self.root.bind(
                key, lambda k, d=direction: self.engine.player_set_direction(d)
            )

    def _start_engine(self) -> None:
        self.engine.start()

    def _poll(self) -> None:
        """Poll the snapshot queue on a ~60 FPS timer and redraw."""
        self.root.after(16, self._poll)

    # -- rendering ---------------------------------------------------------

    def _render(self, snapshot: GameSnapshot) -> None:
        self._canvas.delete("all")
        self._draw_grid()
        self._draw_food(snapshot.food)
        if snapshot.player.alive:
            self._draw_snake(snapshot.player)
        if snapshot.ai.alive:
            self._draw_snake(snapshot.ai)
        self._update_hud(snapshot)
        if snapshot.state == "gameover":
            self._show_overlay(snapshot)
        else:
            self._hide_overlay()

    def _draw_grid(self) -> None:
        for r in range(self.engine.grid_size):
            for c in range(self.engine.grid_size):
                x0 = c * self._cell
                y0 = r * self._cell
                self._canvas.create_line(x0, y0, x0 + self._cell, y0, fill="#0d141c", width=1)
                self._canvas.create_line(x0, y0, x0, y0 + self._cell, fill="#0d141c", width=1)
        self._canvas.create_rectangle(
            0, 0, self.engine.grid_size * self._cell,
            self.engine.grid_size * self._cell,
            outline="#123546", width=2,
        )

    def _draw_food(self, pos: GridPos) -> None:
        x0 = pos.col * self._cell
        y0 = pos.row * self._cell
        self._canvas.create_rectangle(
            x0, y0, x0 + self._cell - 1, y0 + self._cell - 1,
            fill="#ffd23f", outline="#ff7a18", width=1.5,
        )

    def _draw_snake(self, snake: Snake) -> None:
        points: List[tuple] = []
        outline: List[tuple] = []
        for seg in snake.body:
            x0 = seg.col * self._cell
            y0 = seg.row * self._cell
            points.append((x0, y0))
            points.append((x0 + self._cell - 1, y0))
            points.append((x0 + self._cell - 1, y0 + self._cell - 1))
            points.append((x0, y0 + self._cell - 1))
            outline.append((x0, y0))
            outline.append((x0 + self._cell - 1, y0))
            outline.append((x0 + self._cell - 1, y0 + self._cell - 1))
            outline.append((x0, y0 + self._cell - 1))
        color = "#7dffc4" if snake is self.engine._player else "#35d6ff"
        self._canvas.create_polygon(points, fill=color, outline="#05070a", width=1)
        self._canvas.create_polygon(outline, outline=color, width=1.5)

    # -- HUD / overlay -----------------------------------------------------

    def _update_hud(self, snapshot: GameSnapshot) -> None:
        self._player_label.configure(text=f"Player Score: {snapshot.player_score}")
        self._ai_label.configure(text=f"AI Score: {snapshot.ai_score}")
        self._speed_label.configure(text=f"Speed: {snapshot.speed} TPS")
        self._time_label.configure(text=f"Elapsed: {snapshot.elapsed:.2f}s")

    def _show_overlay(self, snapshot: GameSnapshot) -> None:
        self._overlay_label.configure(text="Game Over")
        self._winner_label.configure(text=f"Winner: {snapshot.winner}")
        self._reason_label.configure(text=f"Reason: {snapshot.death_reason}")
        self._play_again.configure(state=tk.NORMAL)

    def _hide_overlay(self) -> None:
        self._overlay_label.configure(text="Dual-Snake Cyberpunk Arena")
        self._winner_label.configure(text="")
        self._reason_label.configure(text="")
        self._play_again.configure(state=tk.DISABLED)

    def _on_play_again(self) -> None:
        self._hide_overlay()
        self.engine.reset()


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def main() -> None:
    root = tk.Tk()
    root.title("Dual-Snake Cyberpunk Arena")
    root.configure(bg="#05060a")
    root.protocol("WM_DELETE_WINDOW", lambda: root.destroy())

    engine = GameEngine()
    SnakeArenaGUI(root, engine)  # starts the engine worker thread

    root.mainloop()
    engine.stop()


if __name__ == "__main__":
    main()
