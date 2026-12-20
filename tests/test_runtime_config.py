"""Runtime environment configuration must match documented behavior."""

import logging

import pytest

from src import server
from src.finviz_client.base import FinvizClient


@pytest.mark.parametrize(
    "value,expected",
    [
        ("DEBUG", logging.DEBUG),
        ("info", logging.INFO),
        ("Warning", logging.WARNING),
        ("", logging.INFO),
        ("NOT_A_LEVEL", logging.INFO),
        (None, logging.INFO),
    ],
)
def test_log_level_resolution(value, expected):
    assert server._resolve_log_level(value) == expected


@pytest.mark.parametrize(
    "value,expected",
    [
        (None, 0.6),
        ("100", 0.6),
        ("30", 2.0),
        ("0", 0.6),
        ("-5", 0.6),
        ("invalid", 0.6),
        ("nan", 0.6),
        ("inf", 0.6),
        ("-inf", 0.6),
        ("1e-320", 0.6),
        ("1e-12", 0.6),
    ],
)
def test_rate_limit_env_resolution(monkeypatch, value, expected):
    if value is None:
        monkeypatch.delenv("RATE_LIMIT_REQUESTS_PER_MINUTE", raising=False)
    else:
        monkeypatch.setenv("RATE_LIMIT_REQUESTS_PER_MINUTE", value)
    assert FinvizClient._rate_limit_delay_from_env() == pytest.approx(expected)
    assert FinvizClient(api_key="synthetic-key").rate_limit_delay == pytest.approx(
        expected
    )
