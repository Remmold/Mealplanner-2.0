"""Single source of truth for which LLM the app's pydantic-ai agents run on.

Claude Opus 5.5 rejects forced tool use (`tool_choice: any`), which is how
pydantic-ai's default ToolOutput returns structured results — so every agent
with an output_type wraps it in `structured()` (PromptedOutput: the schema goes
in the prompt, pydantic validates the JSON reply and retries on failure).
"""

import os
from pathlib import Path

from dotenv import load_dotenv
from pydantic_ai import PromptedOutput
from pydantic_ai.models.anthropic import AnthropicModel, AnthropicModelSettings

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

MODEL_NAME = os.getenv("LLM_MODEL", "claude-opus-5-5").removeprefix("anthropic:")

# Opus 5.5 always thinks, and thinking counts against max_tokens — pydantic-ai's
# 4096 default can truncate a weekly plan mid-JSON.
MODEL = AnthropicModel(MODEL_NAME, settings=AnthropicModelSettings(max_tokens=16000))


def structured(output_type):
    return PromptedOutput(output_type)
