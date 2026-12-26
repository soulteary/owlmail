"""Shared boundary for the fixed SIM-01 rehearsal. No target input is accepted."""
from hashlib import sha256
import json

import check


# Hash the parsed inventory so formatting and newline style are immaterial.
FIXTURE_SHA256 = "110013995a8613588a6dc3686b9e093c99d22e13f9d7cb86b6fde237e6e5527b"


def require_mock(data):
    code, inventory = check.inspect(data)
    if (code or inventory["status"] != "mock_consistent"
            or sha256(json.dumps(data, sort_keys=True).encode()).hexdigest() != FIXTURE_SHA256):
        raise ValueError("Expected the original SIM-Orchard / SIM-01 mock inventory")
