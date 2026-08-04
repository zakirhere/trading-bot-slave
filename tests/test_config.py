import importlib

import pytest

from slave_bot import config


def test_account_type_defaults_and_validates(monkeypatch, tmp_path):
    original = config
    env_file = tmp_path / ".env.s1-zak-ira"
    env_file.write_text(
        "\n".join(
            [
                "TRADEBOT_ACCOUNT_ID=S1-ZAK-IRA",
                "TRADEBOT_ACCOUNT_TYPE=IRA",
                "SERVICE_PORT=8790",
            ]
        )
    )

    try:
        monkeypatch.setenv("TRADEBOT_ENV_FILE", str(env_file))
        reloaded = importlib.reload(original)
        assert reloaded.ACCOUNT_ID == "S1-ZAK-IRA"
        assert reloaded.ACCOUNT_TYPE == "IRA"
        assert reloaded.DB_FILE.name == "slave.sqlite"
        assert reloaded.STATE_FILE.name == "slave-state.json"

        env_file.write_text(
            "\n".join(
                [
                    "TRADEBOT_ACCOUNT_ID=S1-ZAK-IRA",
                    "TRADEBOT_ACCOUNT_TYPE=brokerage",
                    "SERVICE_PORT=8790",
                ]
            )
        )
        with pytest.raises(RuntimeError, match="TRADEBOT_ACCOUNT_TYPE"):
            importlib.reload(original)
    finally:
        monkeypatch.delenv("TRADEBOT_ENV_FILE", raising=False)
        importlib.reload(original)


def test_risk_overrides_can_only_tighten(monkeypatch, tmp_path):
    original = config
    env_file = tmp_path / ".env"
    env_file.write_text(
        "TRADEBOT_MAX_RISK_PER_TRADE_USD=100\n"
        "TRADEBOT_MAX_TOTAL_OPEN_RISK_USD=500\n"
        "TRADEBOT_MAX_CONCURRENT_POSITIONS=5\n"
    )
    try:
        monkeypatch.setenv("TRADEBOT_ENV_FILE", str(env_file))
        reloaded = importlib.reload(original)
        assert reloaded.MAX_RISK_PER_TRADE_USD == 100
        assert reloaded.MAX_TOTAL_OPEN_RISK_USD == 500
        assert reloaded.MAX_CONCURRENT_POSITIONS == 5

        env_file.write_text("TRADEBOT_MAX_RISK_PER_TRADE_USD=501\n")
        with pytest.raises(RuntimeError, match="hard maximum"):
            importlib.reload(original)
    finally:
        monkeypatch.delenv("TRADEBOT_ENV_FILE", raising=False)
        importlib.reload(original)


def test_s1_individual_paper_can_opt_into_account_specific_caps(monkeypatch, tmp_path):
    original = config
    env_file = tmp_path / ".env.s1-zak-individual"
    env_file.write_text(
        "TRADEBOT_ACCOUNT_ID=S1-ZAK-INDIVIDUAL\n"
        "TRADEBOT_LIVE=0\n"
        "ALPACA_BASE_URL=https://paper-api.alpaca.markets\n"
        "TRADEBOT_MAX_TOTAL_OPEN_RISK_USD=40000\n"
        "TRADEBOT_MAX_CONCURRENT_POSITIONS=150\n"
    )
    try:
        monkeypatch.setenv("TRADEBOT_ENV_FILE", str(env_file))
        reloaded = importlib.reload(original)
        assert reloaded.MAX_TOTAL_OPEN_RISK_USD == 40000
        assert reloaded.MAX_CONCURRENT_POSITIONS == 150
    finally:
        monkeypatch.delenv("TRADEBOT_ENV_FILE", raising=False)
        importlib.reload(original)


def test_s1_individual_paper_keeps_standard_caps_without_opt_in(monkeypatch, tmp_path):
    original = config
    env_file = tmp_path / ".env.s1-zak-individual"
    env_file.write_text(
        "TRADEBOT_ACCOUNT_ID=S1-ZAK-INDIVIDUAL\n"
        "TRADEBOT_LIVE=0\n"
        "ALPACA_BASE_URL=https://paper-api.alpaca.markets\n"
    )
    try:
        monkeypatch.setenv("TRADEBOT_ENV_FILE", str(env_file))
        reloaded = importlib.reload(original)
        assert reloaded.MAX_TOTAL_OPEN_RISK_USD == 10000
        assert reloaded.MAX_CONCURRENT_POSITIONS == 100
    finally:
        monkeypatch.delenv("TRADEBOT_ENV_FILE", raising=False)
        importlib.reload(original)


@pytest.mark.parametrize(
    ("account_id", "live", "base_url"),
    [
        ("S1-ZAK-IRA", "0", "https://paper-api.alpaca.markets"),
        ("S1-ZAK-INDIVIDUAL", "1", "https://api.alpaca.markets"),
    ],
)
def test_account_specific_caps_cannot_loosen_other_or_live_accounts(
    monkeypatch, tmp_path, account_id, live, base_url
):
    original = config
    env_file = tmp_path / ".env"
    env_file.write_text(
        f"TRADEBOT_ACCOUNT_ID={account_id}\n"
        f"TRADEBOT_LIVE={live}\n"
        f"ALPACA_BASE_URL={base_url}\n"
        "TRADEBOT_MAX_TOTAL_OPEN_RISK_USD=40000\n"
        "TRADEBOT_MAX_CONCURRENT_POSITIONS=150\n"
    )
    try:
        monkeypatch.setenv("TRADEBOT_ENV_FILE", str(env_file))
        with pytest.raises(RuntimeError, match="hard maximum"):
            importlib.reload(original)
    finally:
        monkeypatch.delenv("TRADEBOT_ENV_FILE", raising=False)
        importlib.reload(original)
