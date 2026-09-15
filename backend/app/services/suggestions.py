"""
Phase 7 / Section 5.10 — AI Suggestions Generator.

Given the current pace prediction + constraints, asks Groq to reason over
trade-offs (team size vs. deadline vs. budget) and returns 2-4 short
suggestion strings. Forced to answer via a tool call (not free text) so the
result is always a clean, parseable list -- no prose to scrape.
"""

from __future__ import annotations

import json
import os

GROQ_MODEL = "openai/gpt-oss-120b"  # see pace_prediction.py's GROQ_MODEL comment: the
# BUILD.md original pick has been retired from Groq's hosted lineup.
MIN_SUGGESTIONS = 2
MAX_SUGGESTIONS = 4

SYSTEM_PROMPT = f"""You are a construction pace advisor for an industrial
shed/godown structural drawing set (a 4-sided rectangular envelope, not a
room-based floor plan). Given the current pace prediction, constraints, and
a "building" object describing the real extracted structure (overall
length/width, wall levels, wall thickness, per-side wall schedule, and
material totals), suggest {MIN_SUGGESTIONS}-{MAX_SUGGESTIONS} short,
concrete, actionable trade-offs (e.g. team size vs. deadline vs. budget).

Ground every suggestion in the real numbers you were given -- e.g. reference
the actual brick count, the building's real length/width, or a specific
side of the 4-sided schedule when it's relevant (a long thin shed's two
long walls usually carry most of the brick count, so splitting crews
between the two gable ends can matter more than it would on a small square
building). Never suggest something that would read the same for a
completely different building.

Respond only by calling submit_suggestions with a list of
{MIN_SUGGESTIONS}-{MAX_SUGGESTIONS} short strings (each under 20 words)."""

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "submit_suggestions",
            "description": f"Submit {MIN_SUGGESTIONS}-{MAX_SUGGESTIONS} short suggestion strings.",
            "parameters": {
                "type": "object",
                "properties": {
                    "suggestions": {
                        "type": "array",
                        "items": {"type": "string"},
                        "minItems": MIN_SUGGESTIONS,
                        "maxItems": MAX_SUGGESTIONS,
                    }
                },
                "required": ["suggestions"],
            },
        },
    }
]


def _default_client():
    from groq import Groq

    api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        raise RuntimeError(
            "GROQ_API_KEY is not set. Set it in the environment (see BUILD.md Section 9) "
            "before calling generate_suggestions, or pass an explicit `client`."
        )
    return Groq(api_key=api_key)


def generate_suggestions(
    days_required: float,
    team_size: int,
    completion_date: str,
    narrative_summary: str,
    building_context: dict | None = None,
    client=None,
    model: str = GROQ_MODEL,
) -> list[str]:
    """`building_context` is the real extracted building (dimension analysis +
    per-side wall schedule + material totals from envelope_report.py), so
    suggestions are grounded in this specific structure rather than reading
    the same regardless of what was uploaded."""
    client = client or _default_client()

    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {
            "role": "user",
            "content": json.dumps(
                {
                    "days_required": days_required,
                    "team_size": team_size,
                    "completion_date": completion_date,
                    "narrative_summary": narrative_summary,
                    "building": building_context,
                }
            ),
        },
    ]

    response = client.chat.completions.create(
        model=model,
        messages=messages,
        tools=TOOLS,
        tool_choice={"type": "function", "function": {"name": "submit_suggestions"}},
    )
    choice = response.choices[0].message
    tool_calls = getattr(choice, "tool_calls", None)
    if not tool_calls:
        raise RuntimeError(f"Model did not call submit_suggestions; content was {choice.content!r}")

    args = json.loads(tool_calls[0].function.arguments)
    suggestions = args.get("suggestions", [])
    if not (MIN_SUGGESTIONS <= len(suggestions) <= MAX_SUGGESTIONS):
        raise RuntimeError(f"Expected {MIN_SUGGESTIONS}-{MAX_SUGGESTIONS} suggestions, got {len(suggestions)}")
    return suggestions
