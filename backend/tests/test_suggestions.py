"""Validates the AI suggestions generator (Section 5.10) against a fake Groq client."""

import json

import pytest

from app.services.suggestions import generate_suggestions
from tests.fake_groq import FakeGroqClient, FakeMessage, FakeResponse, FakeToolCall


def test_generate_suggestions_returns_parsed_list():
    response = FakeResponse(
        FakeMessage(
            None,
            [
                FakeToolCall(
                    "call_1",
                    "submit_suggestions",
                    {
                        "suggestions": [
                            "Add 2 more masons to cut 6 days off the schedule.",
                            "Switch to a 1:4 cement:sand ratio to reduce cement cost.",
                        ]
                    },
                )
            ],
        )
    )
    client = FakeGroqClient([response])

    suggestions = generate_suggestions(
        days_required=30,
        team_size=4,
        completion_date="2026-10-01",
        narrative_summary="On track.",
        client=client,
    )

    assert len(suggestions) == 2
    assert "masons" in suggestions[0]
    assert client.chat.completions.calls == 1
    # forced tool_choice, not left to "auto"
    assert client.chat.completions.last_kwargs["tool_choice"]["function"]["name"] == "submit_suggestions"


def test_generate_suggestions_includes_building_context_in_the_prompt():
    response = FakeResponse(
        FakeMessage(None, [FakeToolCall("call_1", "submit_suggestions", {
            "suggestions": ["Split crews between the two gable ends.", "Add a second mason team."],
        })])
    )
    client = FakeGroqClient([response])
    building_context = {"building_length_ft": 130.25, "total_bricks": 12760}

    generate_suggestions(
        days_required=30, team_size=4, completion_date="2026-10-01", narrative_summary="On track.",
        building_context=building_context, client=client,
    )

    sent_user_message = json.loads(client.chat.completions.last_kwargs["messages"][1]["content"])
    assert sent_user_message["building"] == building_context


def test_generate_suggestions_rejects_too_few():
    response = FakeResponse(
        FakeMessage(None, [FakeToolCall("call_1", "submit_suggestions", {"suggestions": ["only one"]})])
    )
    client = FakeGroqClient([response])

    with pytest.raises(RuntimeError, match="Expected 2-4"):
        generate_suggestions(30, 4, "2026-10-01", "On track.", client=client)


def test_generate_suggestions_raises_if_no_tool_call():
    response = FakeResponse(FakeMessage("I'd rather just chat.", None))
    client = FakeGroqClient([response])

    with pytest.raises(RuntimeError, match="did not call submit_suggestions"):
        generate_suggestions(30, 4, "2026-10-01", "On track.", client=client)


def test_generate_suggestions_requires_api_key_when_no_client_given(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="GROQ_API_KEY"):
        generate_suggestions(30, 4, "2026-10-01", "On track.")
