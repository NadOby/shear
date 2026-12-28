"""Keep mutable host state outside the toolkit."""
from pathlib import Path

CODE = Path(__file__).resolve().parent
ROOT = CODE.parents[1]
DATA = ROOT / ".local" / "loop"
