#!/usr/bin/env python3
"""Run Coffee Economics from this checkout, using its local virtual environment."""

import os
from pathlib import Path
import sys

root = Path(__file__).resolve().parent
environment = root / 'venv'
python = environment / 'bin' / 'python'
if python.exists() and Path(sys.prefix).resolve() != environment.resolve():
    os.execv(str(python), [str(python), str(Path(__file__).resolve()), *sys.argv[1:]])

from coffee_economics.cli import main

if __name__ == '__main__':
    raise SystemExit(main())
