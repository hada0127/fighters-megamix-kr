"""Expected Writes of the korean component, made from text/, font/, data/styles and data/screens (no committed writes.toml)."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'tools', 'text'))
import insert  # noqa: E402
import pause_menu  # noqa: E402
import training_moves  # noqa: E402


def generate(files):
    """files = {disc file name: original bytes}; called by build.py."""
    return insert.writes(files) + training_moves.writes(files) + pause_menu.writes(files)
