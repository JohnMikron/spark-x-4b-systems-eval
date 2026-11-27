"""Dual-Snake Cyberpunk Arena — Human vs. A* Autonomous Bot.

A single-file, standard-library-only twin-snake game.

Architecture
------------
* ``GameEngine`` runs on a dedicated background worker thread at a fixed logic
  tick rate (default 12 TPS).  Every game-state mutation happens on that
  thread only.
* All communication from the engine thread to the Tkinter GUI thread happens
  exclusively through a thread-safe ``queue.Queue``.  The engine thread never
  invokes Tkinter methods.
* Rendering is decoupled from logic: the GUI polls the snapshot queue on a
  ~60 FPS timer and redraws the canvas, keeping frame rendering buttery-smooth
  and independent of the logic tick rate.
* Only the Python standard library is used (tkinter, threading, queue, heapq,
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
    """A single cell position inside the arena grid (row, col)."""

    row: int
    col: int

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, GridPos):
            return NotImplemented
        return self.row == other.row and self.col == other.col

    def __hash__(self) -> int:
        return hash((self.row, self.col))

    def __repr__(self) -> str:
        return f"GridPos(row={self.row}, col={self.col})"

    def neighbour(self, dr: int, dc: int) -> "GridPos":
        """Return the cell one step in the given direction (dr=row delta, dc=col delta)."""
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


@dataclass
class GameSnapshot:
    """An immutable view of the game state produced by the engine worker thread."""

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
# A* Pathfinding Solver & Survival Search
# ---------------------------------------------------------------------------


@dataclass
class _AStarNode:
    """One entry of the A* priority queue."""

    pos: GridPos
    g: int
    h: int
    f: int

    def __lt__(self, other: "_AStarNode") -> bool:
        if self.f != other.f:
            return self.f < other.f
        if self.g != other.g:
            return self.g < other.g
        return (self.pos.row, self.pos.col) < (other.pos.row, other.pos.col)


class AStarSolver:
    """Admissible A* search using Manhattan distance heuristic."""

    def __init__(self, grid_size: int) -> None:
        self.grid_size = grid_size

    def heuristic(self, a: GridPos, b: GridPos) -> int:
        """Manhattan distance heuristic for grid movement."""
        return abs(a.row - b.row) + abs(a.col - b.col)

    def neighbours(self, pos: GridPos, blocked: Set[GridPos]) -> List[GridPos]:
        """Return the in-bounds, non-blocked orthogonal neighbours of ``pos``."""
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
        """Return an admissible A* path from ``start`` to ``target`` or ``None``."""
        if start == target:
            return [start]
        if start in blocked or target in blocked:
            return None

        open_set: List[_AStarNode] = []
        heapq.heappush(
            open_set,
            _AStarNode(pos=start, g=0, h=self.heuristic(start, target), f=0),
        )
        came_from: dict[GridPos, Optional[GridPos]] = {start: None}
        g_score: dict[GridPos, int] = {start: 0}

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
                heapq.heappush(
                    open_set,
                    _AStarNode(
                        pos=nb,
                        g=tentative_g,
                        h=self.heuristic(nb, target),
                        f=f,
                    ),
                )
        return None

    def longest_path(
        self, start: GridPos, blocked: Set[GridPos]
    ) -> Optional[List[GridPos]]:
        """Bounded DFS fallback that returns the longest simple path from start.

        Used when A* cannot reach the food due to obstacles.
        """
        if start in blocked:
            return None
        best: List[GridPos] = []
        best_len = 0
        max_nodes = 3000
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
# Game Engine (Background Worker Thread)
# ---------------------------------------------------------------------------


class GameEngine:
    """Runs the game loop on a dedicated thread at a fixed logic rate.

    The engine mutates game state exclusively on its worker thread and pushes
    snapshots to ``snapshot_queue`` for the Tkinter GUI thread to consume.
    """

    def __init__(
        self,
        grid_size: int = 30,
        tick_rate: float = 12.0,
        player_direction: Tuple[int, int] = (0, 1),
        ai_direction: Tuple[int, int] = (0, -1),
    ) -> None:
        self.grid_size = grid_size
        self.tick_rate = tick_rate
        self.tick_interval = 1.0 / tick_rate

        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self.snapshot_queue: "queue.Queue[GameSnapshot]" = queue.Queue()

        self._ai_solver = AStarSolver(grid_size)

        self._default_player_dir = player_direction
        self._default_ai_dir = ai_direction
        self._player_dir = player_direction
        self._ai_dir = ai_direction

        self._player_buffer: List[Tuple[int, int]] = []
        self._elapsed = 0.0
        self._state = "playing"
        self._winner: Optional[str] = None
        self._death_reason: Optional[str] = None

        center_row = self.grid_size // 2
        self._player = self._new_snake(
            player_direction, head=GridPos(center_row, 5)
        )
        self._ai = self._new_snake(
            ai_direction, head=GridPos(center_row, self.grid_size - 6)
        )
        self._food = self._spawn_food()

    # -- lifecycle ----------------------------------------------------------

    def start(self) -> None:
        """Start the background worker thread if not already running."""
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._run_worker, name="GameEngine-Worker", daemon=True
        )
        self._thread.start()

    def stop(self) -> None:
        """Stop the background worker thread and wait for completion."""
        self._stop_event.set()
        thread = self._thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=1.5)
        self._thread = None

    def reset(self) -> None:
        """Reset state cleanly and restart the game worker thread."""
        self.stop()
        self._ai_solver = AStarSolver(self.grid_size)
        self._player_buffer.clear()
        self._player_dir = self._default_player_dir
        self._ai_dir = self._default_ai_dir
        self._elapsed = 0.0
        self._state = "playing"
        self._winner = None
        self._death_reason = None

        center_row = self.grid_size // 2
        self._player = self._new_snake(
            self._default_player_dir, head=GridPos(center_row, 5)
        )
        self._ai = self._new_snake(
            self._default_ai_dir, head=GridPos(center_row, self.grid_size - 6)
        )
        self._food = self._spawn_food()
        self.start()

    # -- public API used by GUI thread --------------------------------------

    def player_set_direction(self, direction: Tuple[int, int]) -> None:
        """Buffer a player direction change with 180-degree suicide prevention."""
        if direction is None:
            return
        last_dir = (
            self._player_buffer[-1] if self._player_buffer else self._player_dir
        )
        # Reject 180-degree immediate reversal
        if direction[0] == -last_dir[0] and direction[1] == -last_dir[1]:
            return
        # Ignore redundant duplicate input
        if direction == last_dir:
            return
        # Allow at most 2 buffered inputs for instant responsiveness without input lag
        if len(self._player_buffer) < 2:
            self._player_buffer.append(direction)

    # -- worker loop --------------------------------------------------------

    def _run_worker(self) -> None:
        """Fixed-rate game loop running on background thread."""
        while not self._stop_event.is_set():
            try:
                self._step()
            except Exception:
                pass
            self._stop_event.wait(self.tick_interval)

    def _step(self) -> None:
        if self._state != "playing":
            return
        self._elapsed += self.tick_interval
        self._move_snakes()
        self._check_collisions()
        self._push_snapshot()

    # -- movement & AI planning ---------------------------------------------

    def _move_snakes(self) -> None:
        # 1. Update player direction from buffer if available
        if self._player_buffer:
            self._player_dir = self._player_buffer.pop(0)

        # 2. Plan AI direction
        if self._ai.alive:
            planned = self._ai_plan_move()
            if planned is not None:
                head = self._ai.head()
                self._ai_dir = (planned.row - head.row, planned.col - head.col)
            else:
                head = self._ai.head()
                blocked = self._blocked_for(self._ai)
                open_nbs = self._ai_solver.neighbours(head, blocked)
                if open_nbs:
                    for nb in open_nbs:
                        d = (nb.row - head.row, nb.col - head.col)
                        if (
                            d[0] != -self._ai_dir[0]
                            or d[1] != -self._ai_dir[1]
                        ):
                            self._ai_dir = d
                            break
                    else:
                        nb = open_nbs[0]
                        self._ai_dir = (nb.row - head.row, nb.col - head.col)

        # 3. Advance both snakes
        if self._player.alive:
            self._player = self._move_one(self._player, self._player_dir)
        if self._ai.alive:
            self._ai = self._move_one(self._ai, self._ai_dir)

        # 4. Check if food was consumed by either snake
        if self._player.head() == self._food or self._ai.head() == self._food:
            self._food = self._spawn_food()

    def _move_one(self, snake: Snake, direction: Tuple[int, int]) -> Snake:
        """Advance snake by 1 cell in direction. Grows if stepping on food."""
        new_head = snake.head().neighbour(direction[0], direction[1])
        if new_head == self._food:
            new_body = [new_head] + list(snake.body)
            new_score = snake.score + 1
        else:
            new_body = [new_head] + list(snake.body[:-1])
            new_score = snake.score
        return Snake(
            pos=new_head,
            direction=direction,
            body=new_body,
            score=new_score,
            alive=snake.alive,
        )

    def _ai_plan_move(self) -> Optional[GridPos]:
        """A* path to food, with tail-chasing and longest-path survival fallbacks."""
        if not self._ai.alive:
            return None
        blocked = self._blocked_for(self._ai)

        # Primary: A* path to food
        path = self._ai_solver.find_path(self._ai.head(), self._food, blocked)
        if path and len(path) >= 2:
            return path[1]

        # Fallback 1: Chase AI's own tail (freeing space as snake moves)
        if len(self._ai.body) > 2:
            tail = self._ai.body[-1]
            blocked_without_tail = set(blocked)
            blocked_without_tail.discard(tail)
            chase = self._ai_solver.find_path(
                self._ai.head(), tail, blocked_without_tail
            )
            if chase and len(chase) >= 2:
                return chase[1]

        # Fallback 2: Longest-path survival to avoid immediate traps
        longest = self._ai_solver.longest_path(self._ai.head(), blocked)
        if longest and len(longest) >= 2:
            return longest[1]

        return None

    def _blocked_for(self, snake: Snake) -> Set[GridPos]:
        """Cells a snake cannot enter: opponent body + own body (excluding tail)."""
        blocked: Set[GridPos] = set()
        for other in (self._player, self._ai):
            if other is not snake and other.alive:
                blocked.update(other.body)
        if len(snake.body) > 1:
            blocked.update(snake.body[:-1])
        return blocked

    # -- collisions & game rules --------------------------------------------

    def _check_collisions(self) -> None:
        if self._state != "playing":
            return

        p_head = self._player.head()
        ai_head = self._ai.head()

        # 1. Head-to-head collision -> Draw
        if p_head == ai_head:
            self._end_game("Head-to-head collision!", winner="Draw")
            return

        # 2. Wall collisions
        p_wall = not self._inside(p_head)
        ai_wall = not self._inside(ai_head)
        if p_wall and ai_wall:
            self._end_game("Both snakes hit the perimeter wall!", winner="Draw")
            return
        elif p_wall:
            self._end_game("Player crashed into the arena wall!", winner="AI")
            return
        elif ai_wall:
            self._end_game("AI crashed into the arena wall!", winner="Player")
            return

        # 3. Head-to-body collisions (opponent body)
        p_hit_ai = p_head in self._ai.body[1:]
        ai_hit_p = ai_head in self._player.body[1:]
        if p_hit_ai and ai_hit_p:
            self._end_game("Both snakes collided mutually!", winner="Draw")
            return
        elif p_hit_ai:
            self._end_game("Player crashed into AI body!", winner="AI")
            return
        elif ai_hit_p:
            self._end_game("AI crashed into Player body!", winner="Player")
            return

        # 4. Self-collisions (into own body)
        p_self = p_head in self._player.body[1:]
        ai_self = ai_head in self._ai.body[1:]
        if p_self and ai_self:
            self._end_game("Both snakes collided into own bodies!", winner="Draw")
            return
        elif p_self:
            self._end_game("Player crashed into own body!", winner="AI")
            return
        elif ai_self:
            self._end_game("AI crashed into own body!", winner="Player")
            return

    def _end_game(self, reason: str, winner: Optional[str] = None) -> None:
        if self._state != "playing":
            return
        self._state = "gameover"
        self._winner = winner
        self._death_reason = reason
        self._push_snapshot()

    def _inside(self, pos: GridPos) -> bool:
        return 0 <= pos.row < self.grid_size and 0 <= pos.col < self.grid_size

    # -- snapshots & food spawning ------------------------------------------

    def _push_snapshot(self) -> None:
        self.snapshot_queue.put(
            GameSnapshot(
                player=self._snapshot_snake(self._player),
                ai=self._snapshot_snake(self._ai),
                food=self._food,
                player_score=self._player.score,
                ai_score=self._ai.score,
                speed=int(self.tick_rate),
                elapsed=self._elapsed,
                state=self._state,
                winner=self._winner,
                death_reason=self._death_reason,
            )
        )

    def _snapshot_snake(self, snake: Snake) -> Snake:
        """Create an immutable copy of snake state for GUI consumption."""
        return Snake(
            pos=snake.pos,
            direction=snake.direction,
            body=list(snake.body),
            score=snake.score,
            alive=snake.alive,
        )

    def _new_snake(
        self, direction: Tuple[int, int], head: GridPos
    ) -> Snake:
        """Construct a fresh snake extending opposite to its initial heading."""
        body = [head]
        for i in range(1, 4):
            body.append(head.neighbour(-direction[0] * i, -direction[1] * i))
        return Snake(
            pos=head, direction=direction, body=body, score=0, alive=True
        )

    def _spawn_food(self) -> GridPos:
        occupied: Set[GridPos] = set()
        if self._player.alive:
            occupied.update(self._player.body)
        if self._ai.alive:
            occupied.update(self._ai.body)
        for _ in range(300):
            pos = GridPos(
                random.randrange(self.grid_size),
                random.randrange(self.grid_size),
            )
            if pos not in occupied:
                return pos
        return GridPos(self.grid_size // 2, self.grid_size // 2)


# ---------------------------------------------------------------------------
# Tkinter GUI (Decoupled 60 FPS Render Loop)
# ---------------------------------------------------------------------------


class SnakeArenaGUI:
    """Cyberpunk Arena GUI with 60 FPS timer decoupling and floating modal overlay."""

    def __init__(self, root: tk.Tk, engine: GameEngine) -> None:
        self.root = root
        self.engine = engine
        self._cell = 20  # 20 pixels per cell on a 30x30 grid -> 600x600 arena

        arena_px = self.engine.grid_size * self._cell

        # 1. Top HUD Bar
        self._hud = tk.Frame(root, bg="#070a0f", height=45)
        self._hud.pack(side=tk.TOP, fill=tk.X)
        self._hud.pack_propagate(False)

        self._player_label = tk.Label(
            self._hud,
            text="PLAYER: 0",
            bg="#070a0f",
            fg="#39ff9e",
            font=("Consolas", 12, "bold"),
        )
        self._player_label.pack(side=tk.LEFT, padx=(16, 16))

        self._ai_label = tk.Label(
            self._hud,
            text="AI BOT: 0",
            bg="#070a0f",
            fg="#35d6ff",
            font=("Consolas", 12, "bold"),
        )
        self._ai_label.pack(side=tk.LEFT, padx=(0, 16))

        self._speed_label = tk.Label(
            self._hud,
            text="SPEED: 12 TPS",
            bg="#070a0f",
            fg="#ffd23f",
            font=("Consolas", 11, "bold"),
        )
        self._speed_label.pack(side=tk.LEFT, padx=(0, 16))

        self._time_label = tk.Label(
            self._hud,
            text="TIME: 0.0s",
            bg="#070a0f",
            fg="#8fa3b8",
            font=("Consolas", 11),
        )
        self._time_label.pack(side=tk.RIGHT, padx=(0, 16))

        # 2. Main Game Canvas
        self._canvas = tk.Canvas(
            root,
            width=arena_px,
            height=arena_px,
            bg="#05060a",
            highlightthickness=0,
            bd=0,
        )
        self._canvas.pack(side=tk.TOP, fill=tk.BOTH, expand=True)

        # 3. Floating Cyberpunk Modal Overlay
        self._overlay = tk.Frame(
            root,
            bg="#090d14",
            bd=2,
            relief=tk.SOLID,
            highlightbackground="#35d6ff",
            highlightthickness=1,
            padx=32,
            pady=24,
        )
        self._overlay_title = tk.Label(
            self._overlay,
            text="DUAL-SNAKE CYBERPUNK",
            bg="#090d14",
            fg="#35d6ff",
            font=("Consolas", 16, "bold"),
        )
        self._overlay_title.pack(pady=(0, 8))

        self._winner_label = tk.Label(
            self._overlay,
            text="",
            bg="#090d14",
            fg="#39ff9e",
            font=("Consolas", 14, "bold"),
        )
        self._winner_label.pack(pady=4)

        self._reason_label = tk.Label(
            self._overlay,
            text="",
            bg="#090d14",
            fg="#ff5370",
            font=("Consolas", 11),
        )
        self._reason_label.pack(pady=(4, 16))

        self._play_again = tk.Button(
            self._overlay,
            text="REMATCH [SPACE / R]",
            bg="#0e2a38",
            fg="#39ff9e",
            activebackground="#1b4d63",
            activeforeground="#7dffc4",
            font=("Consolas", 12, "bold"),
            relief=tk.FLAT,
            padx=16,
            pady=8,
            cursor="hand2",
            command=self._on_play_again,
        )
        self._play_again.pack()

        self._hide_overlay()
        self._bind_keys()
        self._start_engine()
        self._poll()

    # -- controls & lifecycle ----------------------------------------------

    def _bind_keys(self) -> None:
        """Bind keyboard controls (Arrow keys, WASD, Space/R for restart)."""
        key_mappings = {
            # Up (row - 1, col 0)
            "<Up>": (-1, 0),
            "w": (-1, 0),
            "W": (-1, 0),
            # Down (row + 1, col 0)
            "<Down>": (1, 0),
            "s": (1, 0),
            "S": (1, 0),
            # Left (row 0, col - 1)
            "<Left>": (0, -1),
            "a": (0, -1),
            "A": (0, -1),
            # Right (row 0, col + 1)
            "<Right>": (0, 1),
            "d": (0, 1),
            "D": (0, 1),
        }
        for key_seq, direction in key_mappings.items():
            self.root.bind(
                key_seq,
                lambda event, d=direction: self.engine.player_set_direction(d),
            )

        # Quick restart bindings
        self.root.bind("<space>", lambda event: self._on_play_again())
        self.root.bind("r", lambda event: self._on_play_again())
        self.root.bind("R", lambda event: self._on_play_again())

    def _start_engine(self) -> None:
        self.engine.start()

    def _poll(self) -> None:
        """Drain snapshot queue and render the latest frame on a ~60 FPS timer."""
        latest_snapshot: Optional[GameSnapshot] = None
        while True:
            try:
                latest_snapshot = self.engine.snapshot_queue.get_nowait()
            except queue.Empty:
                break
        if latest_snapshot is not None:
            self._render(latest_snapshot)
        self.root.after(16, self._poll)

    # -- rendering ---------------------------------------------------------

    def _render(self, snapshot: GameSnapshot) -> None:
        self._canvas.delete("all")
        self._draw_grid()
        self._draw_food(snapshot.food)

        if snapshot.player.alive:
            self._draw_snake(snapshot.player, is_player=True)
        if snapshot.ai.alive:
            self._draw_snake(snapshot.ai, is_player=False)

        self._update_hud(snapshot)

        if snapshot.state == "gameover":
            self._show_overlay(snapshot)
        else:
            self._hide_overlay()

    def _draw_grid(self) -> None:
        """Render the neon grid matrix and arena perimeter."""
        total = self.engine.grid_size * self._cell
        for i in range(self.engine.grid_size + 1):
            coord = i * self._cell
            self._canvas.create_line(
                0, coord, total, coord, fill="#0a1017", width=1
            )
            self._canvas.create_line(
                coord, 0, coord, total, fill="#0a1017", width=1
            )
        self._canvas.create_rectangle(
            0, 0, total, total, outline="#1b3248", width=2
        )

    def _draw_food(self, pos: GridPos) -> None:
        """Draw cyberpunk energy cell (food) with a neon diamond core."""
        x0 = pos.col * self._cell + 2
        y0 = pos.row * self._cell + 2
        x1 = x0 + self._cell - 4
        y1 = y0 + self._cell - 4
        cx = (x0 + x1) / 2
        cy = (y0 + y1) / 2

        # Glowing diamond shape
        self._canvas.create_polygon(
            cx,
            y0 - 1,
            x1 + 1,
            cy,
            cx,
            y1 + 1,
            x0 - 1,
            cy,
            fill="#ffd23f",
            outline="#ff8c00",
            width=2,
        )

    def _draw_snake(self, snake: Snake, is_player: bool) -> None:
        """Render snake segments with distinct head highlighting and neon palette."""
        body_color = "#39ff9e" if is_player else "#35d6ff"
        head_color = "#9affcb" if is_player else "#a8f0ff"
        outline_color = "#042018" if is_player else "#051e2b"

        for i, seg in enumerate(snake.body):
            x0 = seg.col * self._cell + 1
            y0 = seg.row * self._cell + 1
            x1 = x0 + self._cell - 2
            y1 = y0 + self._cell - 2
            fill = head_color if i == 0 else body_color

            self._canvas.create_rectangle(
                x0,
                y0,
                x1,
                y1,
                fill=fill,
                outline=outline_color,
                width=1,
            )

    # -- HUD & overlay controls --------------------------------------------

    def _update_hud(self, snapshot: GameSnapshot) -> None:
        self._player_label.configure(
            text=f"PLAYER: {snapshot.player_score}"
        )
        self._ai_label.configure(text=f"AI BOT: {snapshot.ai_score}")
        self._speed_label.configure(text=f"SPEED: {snapshot.speed} TPS")
        self._time_label.configure(text=f"TIME: {snapshot.elapsed:.1f}s")

    def _show_overlay(self, snapshot: GameSnapshot) -> None:
        self._overlay_title.configure(text="SYSTEM OVERRIDE: GAME OVER")
        if snapshot.winner:
            w_text = f"WINNER: {snapshot.winner.upper()}"
        else:
            w_text = "MATCH DRAW"
        self._winner_label.configure(text=w_text)
        self._reason_label.configure(text=str(snapshot.death_reason or ""))
        self._overlay.place(relx=0.5, rely=0.5, anchor=tk.CENTER)

    def _hide_overlay(self) -> None:
        self._overlay.place_forget()

    def _on_play_again(self) -> None:
        self._hide_overlay()
        self.engine.reset()


# ---------------------------------------------------------------------------
# Entry Point
# ---------------------------------------------------------------------------


def main() -> None:
    root = tk.Tk()
    root.title("Dual-Snake Cyberpunk Arena")
    root.configure(bg="#05060a")
    root.resizable(False, False)

    engine = GameEngine(grid_size=30, tick_rate=12.0)
    SnakeArenaGUI(root, engine)

    def on_close() -> None:
        engine.stop()
        root.destroy()

    root.protocol("WM_DELETE_WINDOW", on_close)

    try:
        root.mainloop()
    finally:
        engine.stop()


if __name__ == "__main__":
    main()
