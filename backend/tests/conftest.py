import os

# Agents are built at import time and the Anthropic provider insists on a key;
# no test calls the model, so a placeholder keeps them runnable without one.
os.environ.setdefault("ANTHROPIC_API_KEY", "test-placeholder")
# The MCP server builds its OAuth settings at import time and needs an absolute
# issuer URL; CI has no .env.
os.environ.setdefault("SUPABASE_URL", "https://auth.test.invalid")
