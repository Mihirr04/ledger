"""
Shared-credential HTTP Basic auth gate.

Not a login system: one shared username/password for the whole team, since
this handles real financial data and will be reachable over the network
once deployed. Enforced only when LEDGER_USERNAME and LEDGER_PASSWORD are
both set in the environment; local dev and the test suite run with neither
set, so the gate is a no-op there. Any real deployment must set both, see
README.md's deploy section.
"""

import os
import secrets

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBasic, HTTPBasicCredentials

_security = HTTPBasic(auto_error=False)


def require_auth(credentials: HTTPBasicCredentials = Depends(_security)) -> None:
    expected_user = os.environ.get("LEDGER_USERNAME")
    expected_pass = os.environ.get("LEDGER_PASSWORD")

    if not expected_user or not expected_pass:
        return  # auth gate disabled: no shared credential configured

    valid = credentials is not None and (
        secrets.compare_digest(credentials.username, expected_user)
        and secrets.compare_digest(credentials.password, expected_pass)
    )
    if not valid:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials",
            headers={"WWW-Authenticate": "Basic"},
        )
