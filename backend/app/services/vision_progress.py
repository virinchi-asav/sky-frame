"""
Vision-based site-progress detection (checklist P2).

BUILD.md's original plan named `llama-3.2-90b-vision-preview` for this --
confirmed live (this session) that model and its smaller sibling have both
been decommissioned by Groq, with no vision-capable model in Groq's own
current model catalog under that lineup. `qwen/qwen3.6-27b`, a Groq-hosted
model NOT labeled vision-capable in Groq's own docs, was confirmed live to
accept image input and produce grounded, accurate descriptions of a real
test image, and to support FORCED tool-calling together with an image input
-- which is what this module relies on, so the output is a structured
number this app can use directly rather than text this app would have to
parse and hope stayed on-format.

Same standing rule as pace_prediction.py: never trust free-text output for
a number the rest of the app depends on -- here there's no arithmetic to
delegate to a deterministic tool (there's nothing to compute, only a scene
to read), so the forced tool call itself is what keeps this reliable.
"""

from __future__ import annotations

import base64
import json
import mimetypes
import os
from dataclasses import dataclass
from pathlib import Path

VISION_MODEL = "qwen/qwen3.6-27b"  # chosen over the otherwise-identical qwen/qwen3.8-27b
# after a live side-by-side on the same test image: qwen3.6-27b correctly recognized an
# inapplicable photo (a UI screenshot, not an actual site photo) and reported 0% with that
# reasoning instead of confidently inventing a plausible-sounding percentage -- the more
# trustworthy failure mode for a number this app logs as a real progress record.

SYSTEM_PROMPT = """You are looking at a single site photo of an industrial
shed/godown under construction. Estimate how far along the OVERALL build is,
as a fraction from 0.0 (nothing built) to 1.0 (fully finished), based on
what's actually visible: bare footings/columns only is early (under 0.3),
brick walls going up or complete is mid-way (0.3-0.65), the walls closed in
with cladding sheeting is late (0.65-0.85), and a finished roof means
essentially done (0.85-1.0).

If the image is not actually a construction site photo (e.g. a drawing, a
rendering, an unrelated picture), say so plainly in your reasoning and
return 0.0 -- never guess a plausible-sounding number for an image you
can't actually assess.

Always respond by calling submit_progress_estimate exactly once."""

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "submit_progress_estimate",
            "description": "Report the estimated construction completion fraction visible in the photo.",
            "parameters": {
                "type": "object",
                "properties": {
                    "completed_fraction": {
                        "type": "number",
                        "description": "0.0 (nothing built) to 1.0 (fully finished).",
                    },
                    "reasoning": {
                        "type": "string",
                        "description": "One or two sentences on what's visible and why that fraction.",
                    },
                },
                "required": ["completed_fraction", "reasoning"],
            },
        },
    }
]


@dataclass
class VisionProgressEstimate:
    completed_fraction: float
    reasoning: str


def _default_client():
    """Lazily import + construct the real Groq client, matching
    pace_prediction.py's _default_client -- importing this module shouldn't
    require a live GROQ_API_KEY unless it's actually used."""
    from groq import Groq

    api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        raise RuntimeError(
            "GROQ_API_KEY is not set. Set it in the environment (see BUILD.md Section 9) "
            "before calling estimate_progress_from_photo, or pass an explicit `client`."
        )
    return Groq(api_key=api_key)


def _to_data_url(image_path: str) -> str:
    mime, _ = mimetypes.guess_type(image_path)
    mime = mime or "image/jpeg"
    data = Path(image_path).read_bytes()
    return f"data:{mime};base64,{base64.b64encode(data).decode()}"


def estimate_progress_from_photo(
    image_path: str, client=None, model: str = VISION_MODEL
) -> VisionProgressEstimate:
    """Sends the photo to the vision model and returns its completed_fraction
    estimate + reasoning, forced through a tool call. Raises RuntimeError if
    the model somehow doesn't call the tool (Groq's forced tool_choice makes
    this the exception, not the normal path -- see pace_prediction.py's
    MAX_TOOL_ROUNDS comment for the general shape of this failure mode)."""
    client = client or _default_client()
    data_url = _to_data_url(image_path)

    response = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": "Estimate the construction completion fraction shown here."},
                    {"type": "image_url", "image_url": {"url": data_url}},
                ],
            },
        ],
        tools=TOOLS,
        tool_choice={"type": "function", "function": {"name": "submit_progress_estimate"}},
    )
    tool_calls = response.choices[0].message.tool_calls
    if not tool_calls:
        raise RuntimeError("Vision model did not call submit_progress_estimate")

    args = json.loads(tool_calls[0].function.arguments)
    fraction = max(0.0, min(1.0, float(args["completed_fraction"])))
    return VisionProgressEstimate(completed_fraction=fraction, reasoning=args["reasoning"])
