"""Rend le package `insa_assistant` importable quand un script est lancé depuis Convert/."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from insa_assistant.console import use_utf8  # noqa: E402

use_utf8()
