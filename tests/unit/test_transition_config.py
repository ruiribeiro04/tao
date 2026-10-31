from __future__ import annotations

import pytest
from pydantic import ValidationError

from top_anime_openings.models import OutputConfig


def test_output_config_default_transition_is_fade() -> None:
    output = OutputConfig()

    assert output.transition_mode == "fade"
    assert output.transition_duration == 0.5


def test_output_config_accepts_crossfade() -> None:
    output = OutputConfig(transition_mode="crossfade", transition_duration=0.5)

    assert output.transition_mode == "crossfade"
    assert output.transition_duration == 0.5


def test_output_config_rejects_negative_transition_duration() -> None:
    with pytest.raises(ValidationError, match="cannot be negative"):
        OutputConfig(transition_duration=-0.1)


def test_output_config_rejects_too_long_transition_duration() -> None:
    with pytest.raises(ValidationError, match="cannot exceed 5 seconds"):
        OutputConfig(transition_duration=6.0)
