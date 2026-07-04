"""
LegacyForge Bittensor Agent — RL Battleship Solver
Smart probability-heatmap shooter that significantly outperforms
the RandomShooter baseline. Ships are 2-5 cells long; we use
parity + probability density to prioritize shots.

Also exports a TorchScript-compatible model wrapper so it can be
loaded by launch_battleship_rl.py via torch.jit.

Usage (standalone test):
    python bittensor_battleship.py

Usage (as FastAPI server):
    python bittensor_battleship.py --serve --port 8001
"""

from __future__ import annotations
import random
import sys
from typing import Dict, List, Optional, Set, Tuple

import numpy as np

try:
    import torch
    import torch.nn as nn
    HAS_TORCH = True
except ImportError:
    HAS_TORCH = False

DEFAULT_SHIPS: Dict[str, int] = {
    "Carrier": 5,
    "Battleship": 4,
    "Cruiser": 3,
    "Submarine": 3,
    "Destroyer": 2,
}

class ProbabilityShooter:
    SIZE = 10

    def __init__(self, size: int = 10):
        self.size = size
        self.tried: Set[Tuple[int, int]] = set()
        self.hits: Set[Tuple[int, int]] = set()
        self.misses: Set[Tuple[int, int]] = set()
        self.sunk: Set[Tuple[int, int]] = set()
        self.remaining_ships: List[int] = sorted(DEFAULT_SHIPS.values(), reverse=True)
        self._prob: np.ndarray = self._build_prob()

    def next_shot(self, previous_result: Optional[Dict] = None) -> Tuple[int, int]:
        if previous_result:
            x, y = previous_result["x"], previous_result["y"]
            hit = previous_result.get("hit", False)
            sunk = previous_result.get("sunk")
            sunk_cells_raw = previous_result.get("sunk_cells")

            if hit:
                self.hits.add((x, y))
            else:
                self.misses.add((x, y))

            if sunk:
                if sunk_cells_raw:
                    for cell in sunk_cells_raw:
                        cx, cy = (cell[0], cell[1]) if isinstance(cell, (list, tuple)) else (cell["x"], cell["y"])
                        self.sunk.add((cx, cy))
                        self.hits.discard((cx, cy))
                else:
                    cluster = self._flood(x, y)
                    self.sunk |= cluster
                    self.hits -= cluster

                sunk_len = len(sunk_cells_raw) if sunk_cells_raw else len(self._flood(x, y) | {(x, y)})
                if sunk_len in self.remaining_ships:
                    self.remaining_ships.remove(sunk_len)

            self._prob = self._build_prob()

        active_hits = self.hits - self.sunk
        if active_hits:
            return self._target_shot(active_hits)
        else:
            return self._hunt_shot()

    def _hunt_shot(self) -> Tuple[int, int]:
        prob = self._prob.copy()
        for (x, y) in self.tried:
            prob[y, x] = -1.0

        best_score = -1.0
        best = None
        for y in range(self.size):
            for x in range(self.size):
                if (x, y) not in self.tried and (x + y) % 2 == 0:
                    if prob[y, x] > best_score:
                        best_score = prob[y, x]
                        best = (x, y)

        if best is None:
            idx = np.argmax(prob)
            best = (int(idx % self.size), int(idx // self.size))

        self.tried.add(best)
        return best

    def _target_shot(self, active_hits: Set[Tuple[int, int]]) -> Tuple[int, int]:
        candidates: List[Tuple[float, Tuple[int, int]]] = []
        for (hx, hy) in active_hits:
            for dx, dy in [(0, 1), (0, -1), (1, 0), (-1, 0)]:
                nx, ny = hx + dx, hy + dy
                if 0 <= nx < self.size and 0 <= ny < self.size and (nx, ny) not in self.tried:
                    candidates.append((self._prob[ny, nx], (nx, ny)))

        if not candidates:
            return self._hunt_shot()

        candidates.sort(reverse=True)
        chosen = candidates[0][1]
        self.tried.add(chosen)
        return chosen

    def _build_prob(self) -> np.ndarray:
        density = np.zeros((self.size, self.size), dtype=float)
        blocked = self.misses | self.sunk

        for length in self.remaining_ships:
            for y in range(self.size):
                for x in range(self.size - length + 1):
                    cells = {(x + i, y) for i in range(length)}
                    if not cells & blocked:
                        for cx, cy in cells:
                            density[cy, cx] += 1.0
            for x in range(self.size):
                for y in range(self.size - length + 1):
                    cells = {(x, y + i) for i in range(length)}
                    if not cells & blocked:
                        for cx, cy in cells:
                            density[cy, cx] += 1.0

        total = density.sum()
        if total > 0:
            density /= total
        return density

    def _flood(self, x: int, y: int) -> Set[Tuple[int, int]]:
        visited = set()
        stack = [(x, y)]
        while stack:
            cx, cy = stack.pop()
            if (cx, cy) in visited:
                continue
            if (cx, cy) in self.hits:
                visited.add((cx, cy))
                for dx, dy in [(0, 1), (0, -1), (1, 0), (-1, 0)]:
                    stack.append((cx + dx, cy + dy))
        return visited

if HAS_TORCH:
    class ProbabilityNet(nn.Module):
        def __init__(self, size: int = 10):
            super().__init__()
            self.size = size

        def forward(self, x: torch.Tensor) -> torch.Tensor:
            if x.dim() == 4:
                x = x.squeeze(0)
            tried_ch = x[0]
            hit_ch = x[1]
            sunk_ch = x[2]
            size = self.size
            parity = torch.zeros(size, size)
            for y in range(size):
                for xi in range(size):
                    if (xi + y) % 2 == 0:
                        parity[y, xi] = 0.1
            active_hits = hit_ch - sunk_ch
            rolled_up = torch.roll(active_hits, -1, dims=0)
            rolled_down = torch.roll(active_hits, 1, dims=0)
            rolled_left = torch.roll(active_hits, -1, dims=1)
            rolled_right = torch.roll(active_hits, 1, dims=1)
            adjacency = (rolled_up + rolled_down + rolled_left + rolled_right).clamp(0, 1)
            score = (
                adjacency * 10.0
                + (1.0 - tried_ch)
                - tried_ch * 99.0
                + parity
            )
            return score.flatten()

    def export_torchscript(path: str = "legacyforge_battleship.pt") -> str:
        model = ProbabilityNet()
        scripted = torch.jit.script(model)
        torch.jit.save(scripted, path)
        print(f"[Bittensor] TorchScript model saved to {path}")
        return path

def simulate_game(shooter_class, n_games: int = 200) -> Dict:
    from shared.competition.src.competition.rl_battleship.launch_battleship_rl import generate_board

    totals = []
    for _ in range(n_games):
        board = generate_board()
        shooter = shooter_class()
        ships = {ship.name: set(ship.cells) for ship in board.ships}
        ship_hits = {name: set() for name in ships}

        result = None
        for shot_num in range(1, 101):
            x, y = shooter.next_shot(result)
            hit = False
            sunk = None
            for name, cells in ships.items():
                if (x, y) in cells:
                    hit = True
                    ship_hits[name].add((x, y))
                    if ship_hits[name] == cells:
                        sunk = name
                    break
            result = {"x": x, "y": y, "hit": hit, "sunk": sunk}

            if all(ship_hits[n] == cells for n, cells in ships.items()):
                totals.append(shot_num)
                break

    return {
        "games": n_games,
        "avg_shots": round(sum(totals) / len(totals), 1),
        "min_shots": min(totals),
        "max_shots": max(totals),
    }

def make_server_app():
    from fastapi import FastAPI, HTTPException
    from pydantic import BaseModel

    app = FastAPI(title="LegacyForge Bittensor Battleship Agent")
    SESSIONS: Dict[str, Dict] = {}

    class BoardRequest(BaseModel):
        game_id: str
        size: int = 10
        ships_spec: Optional[Dict[str, int]] = None

    class ShotResult(BaseModel):
        x: int
        y: int
        hit: bool
        sunk: Optional[str] = None
        sunk_cells: Optional[List[List[int]]] = None

    class NextMoveRequest(BaseModel):
        game_id: str
        result: Optional[ShotResult] = None

    @app.get("/health")
    def health():
        return {"ok": True, "agent": "LegacyForge ProbabilityShooter"}

    @app.post("/board")
    def board(req: BoardRequest):
        if req.game_id not in SESSIONS:
            from shared.competition.src.competition.rl_battleship.launch_battleship_rl import generate_board
            b = generate_board(size=req.size, ships_spec=req.ships_spec)
            SESSIONS[req.game_id] = {
                "board": b,
                "shooter": ProbabilityShooter(size=req.size),
            }
        sess = SESSIONS[req.game_id]
        return {"game_id": req.game_id, "board": sess["board"].to_payload()}

    @app.post("/next-move")
    def next_move(req: NextMoveRequest):
        sess = SESSIONS.get(req.game_id)
        if sess is None:
            raise HTTPException(status_code=404, detail="Unknown game_id")
        prev = None
        if req.result:
            prev = req.result.model_dump()
        x, y = sess["shooter"].next_shot(prev)
        return {"x": x, "y": y}

    return app

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--serve", action="store_true", help="Run as FastAPI server")
    parser.add_argument("--port", type=int, default=8001)
    parser.add_argument("--export-model", action="store_true", help="Export TorchScript model")
    parser.add_argument("--test", action="store_true", help="Run local simulation benchmark")
    args = parser.parse_args()

    if args.export_model:
        if not HAS_TORCH:
            print("torch not installed, cannot export model")
            sys.exit(1)
        export_torchscript("legacyforge_battleship.pt")

    elif args.serve:
        import uvicorn
        app = make_server_app()
        uvicorn.run(app, host="0.0.0.0", port=args.port)

    elif args.test:
        print("Benchmarking ProbabilityShooter vs RandomShooter...")
        from shared.competition.src.competition.battleship.baseline import RandomShooter as RS

        class WrappedRandom:
            def __init__(self): self._r = RS(size=10)
            def next_shot(self, prev=None): return self._r.next_shot(prev)

        prob_result = simulate_game(ProbabilityShooter, n_games=300)
        rand_result = simulate_game(WrappedRandom, n_games=300)
        print(f"\nProbabilityShooter: avg {prob_result['avg_shots']} shots | min {prob_result['min_shots']} | max {prob_result['max_shots']}")
        print(f"RandomShooter: avg {rand_result['avg_shots']} shots | min {rand_result['min_shots']} | max {rand_result['max_shots']}")
        improvement = (rand_result['avg_shots'] - prob_result['avg_shots']) / rand_result['avg_shots'] * 100
        print(f"\nImprovement: {improvement:.1f}% fewer shots needed")

    else:
        print("LegacyForge Battleship Agent Quick Demo")
        shooter = ProbabilityShooter()
        print("Simulating 10 shots...")
        result = None
        for i in range(10):
            x, y = shooter.next_shot(result)
            hit = random.random() > 0.7
            result = {"x": x, "y": y, "hit": hit, "sunk": None}
            print(f"  Shot {i+1}: ({x},{y}) -> {'HIT' if hit else 'miss'}")
        print("\nDone. Run with --test to benchmark vs random baseline.")
        print("Run with --serve to start as FastAPI server (compatible with Apex).")
        print("Run with --export-model to export TorchScript .pt model.")
