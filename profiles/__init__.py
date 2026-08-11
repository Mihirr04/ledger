"""
Company profile registry.

v1 uses company-specific profiles rather than sector thresholds (see
CLAUDE.md). This registry is the single place that maps a profile id to its
threshold/pointer dict, so the API and the pipeline never need to know
about individual profile modules directly.

Real company profiles (actual covenant thresholds from actual term sheets)
are never committed: every profiles/*.py file except this one and
sample_co.py is gitignored (see .gitignore), so a profile can exist
locally or in a deployment's filesystem without ever reaching the repo.
Discovery below is by filename and a naming convention, not a hardcoded
import, on purpose: this file must never hardcode a real company's name
into tracked source.
"""

import importlib
import pkgutil

from .sample_co import SAMPLE_CO_PROFILE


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


PROFILES: dict[str, dict] = {
    "sample_co": SAMPLE_CO_PROFILE,
    **_discover_local_profiles(),
}


def get_profile(profile_id: str) -> dict:
    if profile_id not in PROFILES:
        raise KeyError(profile_id)
    return PROFILES[profile_id]
