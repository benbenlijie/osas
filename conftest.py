"""Never query the user's real model catalog from browser regression tests."""

import pytest
import catalog812


@pytest.fixture(autouse=True)
def offline_catalog(request, monkeypatch):
    if request.module.__name__ != "test_panel812":
        monkeypatch.setattr(catalog812, "discover", lambda engine: dict(models=[], source="offline fixture"))
