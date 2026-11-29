import os

# Agents are built at import time and the Anthropic provider insists on a key;
# no test calls the model, so a placeholder keeps them runnable without one.
os.environ.setdefault("ANTHROPIC_API_KEY", "test-placeholder")
