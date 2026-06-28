import sys
from pathlib import Path

# Make `agent_kit` importable when pytest is run from the lib root without an install.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
