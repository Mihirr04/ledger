"""
Company profile registry.

v1 uses company-specific profiles rather than sector thresholds (see
CLAUDE.md). This registry is the single place that maps a profile id to its
threshold/pointer dict, so the API and the pipeline never need to know
about individual profile modules directly.

Real company profiles (actual covenant thresholds from actual term sheets)
are never committed: every profiles/*.py file except this one and
sample_co.py is gitignored (see .gitignore). Two ways for a real profile to
reach PROFILES without ever reaching the repo:

  - File-based (local dev): drop a profiles/<name>.py on disk, discovered
    below by filename convention. Nothing to configure.
  - Env-var-based (deployment): Render builds only from what's in the
    GitHub repo and has no persistent disk, so a gitignored file never
    reaches a deployed instance's filesystem. A LEDGER_PROFILE_<ID>
    environment variable holding the profile as a JSON blob, set directly
    in Render's dashboard, is the interim way to get a real profile onto a
    live deployment. Interim until PostgreSQL persistence (see CLAUDE.md's
    build plan) replaces both file- and env-var-based profiles with
    database-backed ones.

Discovery below is by filename/env-var-name convention, not a hardcoded
import, on purpose: this file must never hardcode a real company's name
into tracked source.
"""

import importlib
import json
import os
import pkgutil

from .sample_co import SAMPLE_CO_PROFILE

_ENV_PROFILE_PREFIX = "LEDGER_PROFILE_"


def _discover_local_profiles() -> dict:
    """Auto-register any other profiles/<name>.py present locally.

    A module is picked up if it exposes a module-level dict whose name
    ends in _PROFILE, the same convention SAMPLE_CO_PROFILE follows.
    """
    discovered = {}
    for module_info in pkgutil.iter_modules(__path__):
        if module_info.name == "sample_co":
            continue
        module = importlib.import_module(f".{module_info.name}", __name__)
        for attr_name, attr_value in vars(module).items():
            if attr_name.endswith("_PROFILE") and isinstance(attr_value, dict):
                discovered[module_info.name] = attr_value
                break
    return discovered


def _discover_env_profiles() -> dict:
    """Auto-register a profile from each LEDGER_PROFILE_<ID> env var.

    <ID> lowercased becomes the profile_id (LEDGER_PROFILE_BANANA_CLUB ->
    "banana_club"), mirroring the profiles/<name>.py filename convention so
    the same id works whether a profile arrived by file or by env var. The
    value must be a JSON object shaped like a *_PROFILE dict (see
    sample_co.py for the fields the ratio engine and API read).

    Malformed JSON fails loudly at import time rather than silently
    dropping the profile, consistent with this codebase's review-not-guess
    principle: a broken env var should surface immediately in Render's
    deploy logs, not as a profile quietly missing from the dropdown.
    """
    discovered = {}
    for env_name, raw_value in os.environ.items():
        if not env_name.startswith(_ENV_PROFILE_PREFIX):
            continue
        profile_id = env_name[len(_ENV_PROFILE_PREFIX):].lower()
        if not profile_id:
            continue
        try:
            parsed = json.loads(raw_value)
        except json.JSONDecodeError as e:
            raise ValueError(f"{env_name} is not valid JSON: {e}") from e
        if not isinstance(parsed, dict):
            raise ValueError(f"{env_name} must be a JSON object, got {type(parsed).__name__}")
        discovered[profile_id] = parsed
    return discovered


PROFILES: dict[str, dict] = {
    "sample_co": SAMPLE_CO_PROFILE,
    **_discover_local_profiles(),
    **_discover_env_profiles(),
}


def get_profile(profile_id: str) -> dict:
    if profile_id not in PROFILES:
        raise KeyError(profile_id)
    return PROFILES[profile_id]
