"""Load the team's existing guest-session wrapper without its desktop launcher."""

import runpy
from pathlib import Path

app = runpy.run_path(
    str(Path(__file__).with_name("portal-backend.py")), run_name="portal_backend"
)["app"]
