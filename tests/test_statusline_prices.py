"""The rebuild estimate uses the 1-hour cache write price of each model."""
import re
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "config/claude/statusline-command.sh"
BLOCK = re.search(r"^# 1h-write price.*?^esac$", SCRIPT.read_text(), re.S | re.M).group(0)


@pytest.mark.parametrize("model, tokens, price", [
    ("claude-opus-5-6", 367_000, 8), ("claude-opus-5-5", 1, 8), ("claude-opus-5", 1, 10),
    ("claude-fable-5-2", 1, 16), ("claude-fable-5-1", 1, 20), ("claude-sonnet-5-6", 1, 4),
    ("claude-haiku-5-5", 100_000, 0.2), ("claude-haiku-5-5", 100_001, 1), ("claude-haiku-4-5", 1, 2),
])
def test_the_price_of_a_model(model, tokens, price):
    script = f'model_id={model}; pc_rebuild={tokens}\n{BLOCK}\necho "$wprice"'
    out = subprocess.run(["bash", "-c", script], capture_output=True, text=True, check=True).stdout
    assert float(out) == price
