"""Central configuration. Every tunable constant lives here, named and documented,
so reviewers can see which numbers are assumptions and adjust them in one place."""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    openai_api_key: str = ""
    database_url: str = "postgresql://scripts:scripts@localhost:5433/scripts"

    # Models: strong writer for generation; cheap model for the high-volume
    # segment-level scoring (short inputs, called K times per segment); strong
    # model for whole-script judging — the calibration probe showed the mini
    # model cannot discriminate quality at ~25k-char script length. Judging the
    # generator's output with the same model risks self-preference; the anchored
    # rubric + damaged-script probe exist to catch that, and the probe result is
    # part of every eval report.
    generation_model: str = "gpt-4.1"
    judge_model: str = "gpt-4.1-mini"
    judge_model_script: str = "gpt-4.1"

    # --- Pedagogical constants, calibrated against the cue-card corpus
    # (1,237 real Scaler scripts: median teaching card ~5 min, quizzes ~60s). ---
    min_minutes_per_item: int = 6     # below this a topic can be mentioned, not taught
    max_minutes_per_item: int = 25    # above this, suggest splitting the item
    checkpoint_every_minutes: int = 20
    checkpoint_minutes: int = 1       # corpus quiz cards run ~60s
    opening_minutes: int = 5
    closing_minutes: int = 5
    min_duration: int = 15
    max_duration: int = 240

    # --- Pipeline behaviour ---
    candidates_default: int = 2       # best-of-N: K for normal segments
    candidates_high_stakes: int = 3   # K for opening + code-heavy segments
    enable_gate: bool = True          # Stage 3 quality gate (disable for fast dev runs)
    max_critique_rounds: int = 1

    # --- Eval tolerances ---
    timing_tolerance: float = 0.10    # script total vs brief duration
    ratio_tolerance_pp: int = 10      # content/code ratio, percentage points
    judge_pass_mean: float = 4.0      # go/no-go gate thresholds
    judge_min_dimension: float = 3.0


settings = Settings()
