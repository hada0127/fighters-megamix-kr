"""Expected Writes of the pausecmd component, made at build time from the original disc files (build.py calls it)."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools/pausecmd'))
import mkwrites  # noqa: E402


def generate(files):
    return mkwrites.writes(files)
