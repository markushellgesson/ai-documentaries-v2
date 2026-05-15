"""Tests for cost calculation methods in config.py."""
import pytest
from ai_docs.config import Settings


@pytest.fixture
def settings():
    return Settings(
        anthropic_api_key="test",
        elevenlabs_api_key="test",
        el_subscription_usd=22.0,
        el_monthly_credits=100_000,
        el_credits_per_char_v3=1.0,
        el_credits_per_char_turbo=0.5,
        el_credits_per_char_standard=1.0,
        el_overage_rate_per_1k=0.30,
        inworld_rate_max_per_1m=10.0,
        inworld_rate_mini_per_1m=5.0,
        claude_haiku_input_per_1m=0.80,
        claude_haiku_output_per_1m=4.0,
        claude_sonnet_input_per_1m=3.0,
        claude_sonnet_output_per_1m=15.0,
        claude_opus_input_per_1m=15.0,
        claude_opus_output_per_1m=75.0,
    )


# ── Claude cost ───────────────────────────────────────────────────────────────

def test_claude_haiku_input(settings):
    cost = settings.get_claude_cost("claude-haiku-4-5-20251001", 1_000_000, 0)
    assert cost == pytest.approx(0.80)


def test_claude_sonnet_output(settings):
    cost = settings.get_claude_cost("claude-sonnet-4-6", 0, 1_000_000)
    assert cost == pytest.approx(15.0)


def test_claude_opus_both(settings):
    cost = settings.get_claude_cost("claude-opus-4-7", 1_000_000, 1_000_000)
    assert cost == pytest.approx(15.0 + 75.0)


def test_claude_zero_tokens(settings):
    assert settings.get_claude_cost("claude-sonnet-4-6", 0, 0) == 0.0


# ── Inworld cost ──────────────────────────────────────────────────────────────

def test_inworld_max_model(settings):
    cost = settings.get_inworld_cost(1_000_000, "inworld-tts-1.5-max")
    assert cost == pytest.approx(10.0)


def test_inworld_mini_model(settings):
    cost = settings.get_inworld_cost(1_000_000, "inworld-tts-1.5-mini")
    assert cost == pytest.approx(5.0)


def test_inworld_zero_chars(settings):
    assert settings.get_inworld_cost(0, "inworld-tts-1.5-max") == 0.0


def test_inworld_half_million_chars(settings):
    cost = settings.get_inworld_cost(500_000, "inworld-tts-1.5-max")
    assert cost == pytest.approx(5.0)


# ── ElevenLabs cost ───────────────────────────────────────────────────────────

def test_elevenlabs_exactly_within_quota(settings):
    # 100k chars with v3 (1 credit/char) = 100k credits = full subscription
    cost = settings.get_elevenlabs_cost(100_000, "eleven_v3")
    assert cost == pytest.approx(22.0)


def test_elevenlabs_half_quota(settings):
    cost = settings.get_elevenlabs_cost(50_000, "eleven_v3")
    assert cost == pytest.approx(11.0)


def test_elevenlabs_overage(settings):
    # 100k within subscription + 1k overage chars = 1 credit overage = 0.0003 USD overage
    cost = settings.get_elevenlabs_cost(101_000, "eleven_v3")
    expected = 22.0 + (1_000 / 1000) * 0.30
    assert cost == pytest.approx(expected)


def test_elevenlabs_turbo_uses_half_credits(settings):
    # Turbo = 0.5 credits/char, so 100k chars = 50k credits = half subscription
    cost = settings.get_elevenlabs_cost(100_000, "eleven_turbo_v2")
    assert cost == pytest.approx(11.0)


def test_elevenlabs_zero_chars(settings):
    assert settings.get_elevenlabs_cost(0, "eleven_v3") == 0.0
