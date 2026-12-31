import shutil

import pytest

MISSING_TOOLS = [name for name in ("fd", "fzf") if shutil.which(name) is None]


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line("markers", "needs_tools: runs the real fd and fzf")


def pytest_runtest_setup(item: pytest.Item) -> None:
    if MISSING_TOOLS and item.get_closest_marker("needs_tools"):
        pytest.skip(f"not installed: {', '.join(MISSING_TOOLS)}")
