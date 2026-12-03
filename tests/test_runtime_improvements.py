from pathlib import Path
import sqlite3

import pytest

import configs.config as config_module
from configs.config import ConfigClass
from database import Database
from translations import translator as translator_module
from translations.translator import TranslationService


def _config_loader(monkeypatch, values):
    def fake_config(key, *args, **kwargs):
        if key in values:
            return values[key]
        if "default" in kwargs:
            return kwargs["default"]
        raise config_module.UndefinedValueError(key)

    monkeypatch.setattr(config_module, "config", fake_config)
    instance = object.__new__(ConfigClass)
    instance._loaded = False
    instance.BOT_TOKEN = None
    instance.BOT_TOKENS = []
    instance.BOT_TOKEN_CONFIG_ERRORS = []
    instance._load_remaining_config = lambda: None
    instance._load_config()
    return instance


def test_bot_token_slots_are_contiguous_and_ordered(monkeypatch):
    instance = _config_loader(monkeypatch, {
        "BOT_TOKEN": "primary",
        "BOT_TOKEN_1": "secondary",
        "BOT_TOKEN_2": "tertiary",
    })

    assert instance.BOT_TOKENS == ["primary", "secondary", "tertiary"]
    assert instance.BOT_TOKEN_CONFIG_ERRORS == []


def test_bot_token_gap_is_reported_without_compacting_slots(monkeypatch):
    instance = _config_loader(monkeypatch, {
        "BOT_TOKEN": "primary",
        "BOT_TOKEN_2": "tertiary",
    })

    assert instance.BOT_TOKENS == ["primary"]
    assert any("must be contiguous" in error for error in instance.BOT_TOKEN_CONFIG_ERRORS)


def test_legacy_comma_separated_token_env_is_rejected(monkeypatch):
    monkeypatch.setenv("BOT_TOKENS", "legacy-a,legacy-b")
    instance = _config_loader(monkeypatch, {
        "BOT_TOKEN": "primary",
        "BOT_TOKENS": "legacy-a,legacy-b",
    })

    assert instance.BOT_TOKENS == ["primary"]
    assert any("BOT_TOKENS is no longer supported" in error for error in instance.BOT_TOKEN_CONFIG_ERRORS)
    monkeypatch.delenv("BOT_TOKENS", raising=False)


@pytest.mark.asyncio
async def test_bot_user_counts_are_grouped_in_one_lookup(tmp_path: Path):
    db_path = tmp_path / "users.sqlite"
    with sqlite3.connect(db_path) as conn:
        conn.execute("CREATE TABLE bot_users (user_id INTEGER, bot_username TEXT)")
        conn.executemany(
            "INSERT INTO bot_users VALUES (?, ?)",
            [(1, "AlphaBot"), (2, "alphabot"), (3, "BetaBot"), (4, None), (5, "")],
        )

    counts = await Database(str(db_path)).get_user_counts_by_bot(["AlphaBot", "BetaBot", "ZeroBot"])

    assert counts == {"alphabot": 2, "betabot": 1, "zerobot": 0, "_untracked_": 2}


@pytest.mark.asyncio
async def test_translation_provider_throttle_opens_global_cooldown(monkeypatch):
    calls = []

    class ThrottledTranslator:
        def __init__(self, **kwargs):
            pass

        def translate(self, text):
            calls.append(text)
            raise RuntimeError("429 Too Many Requests")

    monkeypatch.setattr(translator_module, "GoogleTranslator", ThrottledTranslator)
    service = TranslationService(max_workers=1)
    service._min_request_interval = 0
    try:
        assert await service.translate("first", "fr") == "first"
        remaining = service.provider_cooldown_remaining()
        assert 299 <= remaining <= 300
        assert await service.translate("second", "fr") == "second"
        assert calls == ["first"]
    finally:
        service._executor.shutdown(wait=True)
