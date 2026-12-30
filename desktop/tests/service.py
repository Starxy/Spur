"""Private desktop process for smoke tests. No credentials or native connections."""

import asyncio
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))

from spur.config import Paths
from spur import desktop
from spur.worker import Worker
from tests.simulator import SimulatedConnections, simulated_app

base = Path(sys.argv[1]).resolve()
os.environ["LOCALAPPDATA"] = str(base / "appdata")
paths = Paths(base / "store", base / "disabled", desktop=True)
worker = Worker(paths, SimulatedConnections(paths))
desktop.create_app = simulated_app
asyncio.run(desktop.serve(paths, sys.stdin.buffer, sys.stdout.buffer, worker=worker))
