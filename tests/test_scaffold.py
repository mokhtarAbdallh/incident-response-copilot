"""Phase 0 smoke tests: the package layout imports and settings load with sane defaults."""

import importlib
import re
from pathlib import Path

import pytest

from irc.common.config import Settings

ROOT = Path(__file__).resolve().parents[1]

PACKAGES = [
    "irc.common",
    "irc.agents.triage",
    "irc.agents.anomaly",
    "irc.agents.runbook",
    "irc.agents.remediation",
    "irc.mcp_servers.metrics",
    "irc.mcp_servers.runbooks",
    "irc.ml",
]


@pytest.mark.parametrize("name", PACKAGES)
def test_package_imports(name: str) -> None:
    importlib.import_module(name)


def test_settings_defaults_build_database_url() -> None:
    # _env_file=None: ignore any local .env so the test is deterministic.
    s = Settings(_env_file=None)
    assert s.database_url == "postgresql://irc:irc@localhost:5432/irc"
    assert s.llm_provider in {"anthropic", "bedrock"}


def test_secrets_not_leaked_in_repr() -> None:
    s = Settings(_env_file=None, anthropic_api_key="sk-test-not-real")
    assert "sk-test-not-real" not in repr(s)


def test_env_example_covers_every_setting() -> None:
    """Guard against config drift: every Settings field must be documented in .env.example.

    TODO(you): implement this test.
      1. Read ROOT / ".env.example" and collect the variable names (lines like KEY=value,
         ignoring blank lines and # comments). The `re` module is imported if you want it.
      2. Get the field names from Settings.model_fields (they are lowercase; env vars are
         UPPERCASE; pydantic-settings matches them case-insensitively).
      3. Assert that no field is missing from .env.example, and make the failure message
         name the missing ones.
    Then delete the pytest.skip line below and run `make test`.
    """
    pytest.skip("TODO(you): Phase 0 exercise, see docstring")
    _ = (re, ROOT)  # keeps ruff quiet about unused imports until you implement it
