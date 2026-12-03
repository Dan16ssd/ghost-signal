"""Shared test setup: tests never call ElevenLabs (tests/test_eleven.py turns it on with a fake)."""
import pytest

from ghost_signal import eleven


@pytest.fixture(autouse=True)
def no_elevenlabs(monkeypatch, tmp_path):
    monkeypatch.setenv("ELEVENLABS_API_KEY", "")
    monkeypatch.setenv("GHOST_AUDIO_DIR", str(tmp_path / "audio"))
    monkeypatch.setattr(eleven, "synthesize", lambda text, lang: None)
