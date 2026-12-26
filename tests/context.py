"""Lets the tests find the program and the launcher, from any starting folder."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "app"), str(ROOT / "launcher")]
