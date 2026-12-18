"""I test importano solo api.py (nessuna dipendenza da Home Assistant)."""
import importlib.util
import pathlib
import sys

import pytest

API = pathlib.Path(__file__).parents[1] / "custom_components" / "axios_registro" / "api.py"


@pytest.fixture(scope="session")
def api():
    spec = importlib.util.spec_from_file_location("axios_api", API)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["axios_api"] = mod
    spec.loader.exec_module(mod)
    return mod
