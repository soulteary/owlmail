"""Import only the local SIM-01 fixtures and the loopback candidate harness."""
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
MULTIUSER = HERE.parent
REPO = HERE.parents[2]
sys.path[:0] = [str(MULTIUSER / "candidate"), str(MULTIUSER / "preflight"), str(MULTIUSER)]

import check
from rehearsal_common import require_mock


def load():
    data = check.read(check.HERE / "mock.json")
    require_mock(data)
    return data
