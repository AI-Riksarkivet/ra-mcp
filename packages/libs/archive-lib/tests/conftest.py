"""Shared fixtures for archive-lib tests: real JSON-LD captured from data.riksarkivet.se."""

import json
from pathlib import Path

import pytest


FIXTURES = Path(__file__).resolve().parent / "fixtures"


def load_fixture(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


@pytest.fixture()
def volume_doc() -> dict:
    """Volume SE/RA/310187/1 (yGQHHgW0hQVANqVjuw6fZ1), digitised, part of fonds HIUNeBUQrH6d0002H087k3."""
    return load_fixture("volume.jsonld")


@pytest.fixture()
def fonds_doc() -> dict:
    """Fonds SE/RA/310187 (HIUNeBUQrH6d0002H087k3) with six volumes, creator and holding archive."""
    return load_fixture("fonds.jsonld")


@pytest.fixture()
def nested_fonds_doc() -> dict:
    """Fonds SE/RA/420422/01 (dKINeBUQrH6d0002H087k3), itself part of SE/RA/420422."""
    return load_fixture("fonds_with_parent.jsonld")


@pytest.fixture()
def agent_doc() -> dict:
    return load_fixture("agent.jsonld")
