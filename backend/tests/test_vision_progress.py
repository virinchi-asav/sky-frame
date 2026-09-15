"""Validates the vision-based progress-detection orchestration (checklist
P2) without a live API key or network call -- same fake-client pattern as
test_pace_prediction.py / test_suggestions.py."""

import pytest

from app.services.vision_progress import estimate_progress_from_photo
from tests.fake_groq import FakeGroqClient, FakeMessage, FakeResponse, FakeToolCall


def _scripted(fraction, reasoning):
    return FakeResponse(
        FakeMessage(
            content=None,
            tool_calls=[
                FakeToolCall("call-1", "submit_progress_estimate", {"completed_fraction": fraction, "reasoning": reasoning})
            ],
        )
    )


def test_estimate_progress_returns_the_models_fraction_and_reasoning(tmp_path):
    image = tmp_path / "site.jpg"
    image.write_bytes(b"\xff\xd8\xff\xe0fake-jpeg-bytes")

    client = FakeGroqClient([_scripted(0.42, "Walls are partially built, roof not started.")])
    result = estimate_progress_from_photo(str(image), client=client)

    assert result.completed_fraction == 0.42
    assert "Walls" in result.reasoning


def test_estimate_progress_clamps_an_out_of_range_fraction(tmp_path):
    image = tmp_path / "site.jpg"
    image.write_bytes(b"\xff\xd8\xff\xe0fake-jpeg-bytes")

    client = FakeGroqClient([_scripted(1.4, "overconfident guess")])
    result = estimate_progress_from_photo(str(image), client=client)
    assert result.completed_fraction == 1.0


def test_estimate_progress_sends_the_image_as_a_data_url(tmp_path):
    image = tmp_path / "site.png"
    image.write_bytes(b"\x89PNGfake-png-bytes")

    client = FakeGroqClient([_scripted(0.1, "just footings visible")])
    estimate_progress_from_photo(str(image), client=client)

    sent = client.chat.completions.last_kwargs
    user_content = sent["messages"][1]["content"]
    image_part = next(p for p in user_content if p["type"] == "image_url")
    assert image_part["image_url"]["url"].startswith("data:image/png;base64,")


def test_estimate_progress_forces_the_tool_choice(tmp_path):
    image = tmp_path / "site.jpg"
    image.write_bytes(b"\xff\xd8\xff\xe0fake-jpeg-bytes")

    client = FakeGroqClient([_scripted(0.5, "halfway")])
    estimate_progress_from_photo(str(image), client=client)

    sent = client.chat.completions.last_kwargs
    assert sent["tool_choice"] == {"type": "function", "function": {"name": "submit_progress_estimate"}}


def test_estimate_progress_raises_if_the_model_never_calls_the_tool(tmp_path):
    image = tmp_path / "site.jpg"
    image.write_bytes(b"\xff\xd8\xff\xe0fake-jpeg-bytes")

    client = FakeGroqClient([FakeResponse(FakeMessage(content="I refuse to use tools.", tool_calls=None))])
    with pytest.raises(RuntimeError):
        estimate_progress_from_photo(str(image), client=client)
