"""Configuration settings for AI Documentaries pipeline."""

from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )

    # API keys
    anthropic_api_key: str = ""
    elevenlabs_api_key: str = ""
    inworld_api_key: str = ""
    suno_api_key: str = ""

    # ElevenLabs narrator voice settings
    narrator_voice_id: str = "TwvAWYCA1Nm2aK332UtT"
    narrator_stability: float = 0.40
    narrator_similarity_boost: float = 0.95
    narrator_style: float = 0.35
    narrator_speed: float = 1.0
    narrator_use_speaker_boost: bool = True

    # ElevenLabs character voice defaults
    char_stability: float = 0.50
    char_similarity_boost: float = 0.75
    char_style: float = 0.00
    char_use_speaker_boost: bool = True

    # Model selection
    claude_model: str = "claude-sonnet-4-6"
    elevenlabs_model: str = "eleven_v3"

    # Model routing per pipeline step (default: claude_model)
    step_model_research: str = "claude-sonnet-4-6"
    step_model_script: str = "claude-sonnet-4-6"
    step_model_validation: str = "claude-sonnet-4-6"
    step_model_factcheck: str = "claude-sonnet-4-6"
    step_model_voices: str = "claude-sonnet-4-6"
    step_model_sfx: str = "claude-sonnet-4-6"
    step_model_music: str = "claude-sonnet-4-6"
    step_model_coverimage: str = "claude-sonnet-4-6"

    # Inworld TTS
    inworld_model: str = "inworld-tts-1.5-max"
    inworld_narrator_voice_sv: str = ""
    inworld_narrator_voice_en: str = ""
    inworld_narrator_voice_de: str = ""
    inworld_narrator_voice_fr: str = ""
    inworld_narrator_voice_es: str = ""
    inworld_narrator_voice_it: str = ""
    inworld_narrator_voice_nl: str = ""
    inworld_narrator_voice_pl: str = ""

    # Research
    research_script: str = "~/.claude/research-toolkit/tools/research_cli.py"

    # Storage
    log_level: str = "INFO"
    db_path: str = "data/ai_docs.db"
    episodes_dir: str = "episodes/"
    music_dir: str = "music/"

    # Defaults
    default_language: str = "sv"
    default_target_minutes: int = 22
    max_tts_parallel: int = 5
    max_research_queries: int = 5

    # ElevenLabs pricing
    el_subscription_usd: float = 22.00
    el_monthly_credits: int = 100000
    el_credits_per_char_standard: float = 1.0
    el_credits_per_char_turbo: float = 0.5
    el_credits_per_char_v3: float = 1.0
    el_overage_rate_per_1k: float = 0.30
    el_credits_per_music: int = 0
    el_credits_per_sfx: int = 0

    # Inworld pricing
    inworld_rate_max_per_1m: float = 10.0
    inworld_rate_mini_per_1m: float = 5.0

    # Claude pricing (USD per 1M tokens)
    claude_opus_input_per_1m: float = 15.0
    claude_opus_output_per_1m: float = 75.0
    claude_sonnet_input_per_1m: float = 3.0
    claude_sonnet_output_per_1m: float = 15.0
    claude_haiku_input_per_1m: float = 0.80
    claude_haiku_output_per_1m: float = 4.0

    def get_claude_cost(self, model: str, input_tokens: int, output_tokens: int) -> float:
        """Calculate cost in USD for a Claude API call."""
        model_lower = model.lower()

        if "opus" in model_lower:
            input_price = self.claude_opus_input_per_1m
            output_price = self.claude_opus_output_per_1m
        elif "haiku" in model_lower:
            input_price = self.claude_haiku_input_per_1m
            output_price = self.claude_haiku_output_per_1m
        else:  # sonnet or default
            input_price = self.claude_sonnet_input_per_1m
            output_price = self.claude_sonnet_output_per_1m

        return (input_tokens * input_price + output_tokens * output_price) / 1_000_000

    def get_inworld_cost(self, characters: int, model: str) -> float:
        """Calculate cost in USD for Inworld TTS synthesis."""
        rate = self.inworld_rate_max_per_1m if "max" in model.lower() else self.inworld_rate_mini_per_1m
        return characters / 1_000_000 * rate

    def get_elevenlabs_cost(self, characters: int, model: str) -> float:
        """Calculate prorated ElevenLabs cost in USD for given character count."""
        if "v3" in model:
            credits_per_char = self.el_credits_per_char_v3
        elif "turbo" in model:
            credits_per_char = self.el_credits_per_char_turbo
        else:
            credits_per_char = self.el_credits_per_char_standard
        credits_used = characters * credits_per_char
        if self.el_monthly_credits <= 0:
            return 0.0
        if credits_used <= self.el_monthly_credits:
            return credits_used / self.el_monthly_credits * self.el_subscription_usd
        within = self.el_subscription_usd
        overage = (credits_used - self.el_monthly_credits) / 1000 * self.el_overage_rate_per_1k
        return within + overage

    def get_inworld_narrator_voice(self, language: str) -> str:
        """Return Inworld narrator voice ID for the given language code (e.g. 'sv', 'en')."""
        mapping = {
            "sv": self.inworld_narrator_voice_sv,
            "en": self.inworld_narrator_voice_en,
            "de": self.inworld_narrator_voice_de,
            "fr": self.inworld_narrator_voice_fr,
            "es": self.inworld_narrator_voice_es,
            "it": self.inworld_narrator_voice_it,
            "nl": self.inworld_narrator_voice_nl,
            "pl": self.inworld_narrator_voice_pl,
        }
        voice_id = mapping.get(language)
        if not voice_id:
            raise ValueError(
                f"No Inworld narrator voice configured for language '{language}'. "
                f"Set INWORLD_NARRATOR_VOICE_{language.upper()} in .env"
            )
        return voice_id


@lru_cache
def get_settings() -> Settings:
    """Return cached Settings instance."""
    return Settings()


def reload_settings() -> Settings:
    """Clear cache and reload settings from .env."""
    get_settings.cache_clear()
    return get_settings()
