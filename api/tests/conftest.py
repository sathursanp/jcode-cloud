from __future__ import annotations

import os
import sys
from pathlib import Path

# Keep the Discord handoff gateway and compat listener out of the test process.
os.environ["JCODE_HANDOFF_ENABLED"] = "0"
os.environ["JCODE_PUSH_WATCHER"] = "0"

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
