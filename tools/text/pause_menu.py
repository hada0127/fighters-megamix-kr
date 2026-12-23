"""Expected Writes of the code of the four-line pause box (pause_menu.src); its picture comes from insert.py."""
import hashlib
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'tools/pausecmd'), str(ROOT / 'tools/asm')]
import sh2asm  # noqa: E402
import sh2enc  # noqa: E402

EXE, EXE_BASE = '1ST_READ.DAT', 0x06004000


def code():
    """[(address, bytes)] of the changed places."""
    listing, _ = sh2enc.assemble((ROOT / 'tools/text/pause_menu.src').read_text().splitlines())
    return sh2asm.assemble('\n'.join(listing))


def writes(files):
    out = []
    for address, data in code():
        at = address - EXE_BASE
        out.append({'writer': 'korean', 'file': EXE, 'offset': at, 'data': data,
                    'expect_sha256': hashlib.sha256(files[EXE][at:at + len(data)]).hexdigest()})
    return out
