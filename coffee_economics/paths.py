"""Repository paths independent of the caller's working directory."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / 'config'
SEEDS = ROOT / 'seeds'
REPORTS = ROOT / 'reports'
DATA = ROOT / 'data'
SITE = ROOT.parent / 'mindful-math' / 'coffee'
