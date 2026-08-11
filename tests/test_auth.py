"""
Smoke test for the shared-credential HTTP Basic auth gate.

Confirms the gate is a no-op when LEDGER_USERNAME/LEDGER_PASSWORD aren't
set (the state every other test file in this repo runs under, and local
dev by default), and that it actually blocks unauthenticated/incorrect
requests once both are set. Restores the environment afterward so this
doesn't leak into any test run alongside it in the same process.
"""

import base64
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from fastapi.testclient import TestClient

from src.api.main import app

client = TestClient(app)


def _basic_header(username: str, password: str) -> dict:
    token = base64.b64encode(f"{username}:{password}".encode()).decode()
    return {"Authorization": f"Basic {token}"}


def check_auth_disabled_by_default():
    assert "LEDGER_USERNAME" not in os.environ
    assert "LEDGER_PASSWORD" not in os.environ

    resp = client.get("/profiles")
    assert resp.status_code == 200, resp.text
    print("Auth-disabled-by-default check passed.")


def check_auth_enforced_when_configured():
    original_user = os.environ.get("LEDGER_USERNAME")
    original_pass = os.environ.get("LEDGER_PASSWORD")
    os.environ["LEDGER_USERNAME"] = "analyst"
    os.environ["LEDGER_PASSWORD"] = "s3cret"

    try:
        no_auth = client.get("/profiles")
        assert no_auth.status_code == 401, no_auth.text

        wrong_auth = client.get("/profiles", headers=_basic_header("analyst", "wrong"))
        assert wrong_auth.status_code == 401, wrong_auth.text

        right_auth = client.get("/profiles", headers=_basic_header("analyst", "s3cret"))
        assert right_auth.status_code == 200, right_auth.text
    finally:
        for key, value in (("LEDGER_USERNAME", original_user), ("LEDGER_PASSWORD", original_pass)):
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    print("Auth-enforced-when-configured check passed.")


def main():
    check_auth_disabled_by_default()
    check_auth_enforced_when_configured()
    print("\nAll auth checks passed.")


if __name__ == "__main__":
    main()
