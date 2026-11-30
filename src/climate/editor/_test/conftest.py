"""Fixtures for the model editor tests"""

import os
import shutil

import pytest

from climate.editor.model import ClimateModel
from climate.editor.server import create_app

DATA = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "_test", "data")
"""The module's test data (the ported autotests and their weather files)"""

FILES = ["test_WA-Yakima-tmy3.glm", "WA-Yakima_Air_Terminal.tmy3", "test_csvreader_dst.glm", "weather_dst.csv",
    "tape.glm", "residential.glm"]
"""The files the editor tests copy"""

@pytest.fixture(name="folder")
def fixture_folder(tmp_path):
    """A temporary folder with copies of `FILES`"""
    for name in FILES:
        shutil.copy(os.path.join(DATA, name), tmp_path / name)
    return tmp_path

@pytest.fixture(name="yakima")
def fixture_yakima(folder):
    """Path of the copy of `test_WA-Yakima-tmy3.glm` (a climate object, a TMY3 file, recorders and asserts)"""
    return str(folder / "test_WA-Yakima-tmy3.glm")

@pytest.fixture(name="dst")
def fixture_dst(folder):
    """Path of the copy of `test_csvreader_dst.glm` (a csv_reader, a climate object, a house)"""
    return str(folder / "test_csvreader_dst.glm")

@pytest.fixture(name="client")
def fixture_client(yakima):
    """Flask test client on the Yakima model (no token)"""
    app = create_app(ClimateModel.load(yakima), yakima, shutdown=lambda: None)
    client = app.test_client()
    client.app = app
    return client

@pytest.fixture(name="post")
def fixture_post(client):
    """`post(path, body)`: a JSON POST with the editor header"""
    def post(path, body=None):
        return client.post(path, json=body or {}, headers={"X-Arras-Editor": "1"})
    return post
