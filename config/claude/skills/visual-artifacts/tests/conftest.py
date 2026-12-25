import pytest

from outside import Outside


def pytest_configure(config):
    config.addinivalue_line("markers", "slow: drives headless Chromium")


@pytest.fixture(scope="session", autouse=True)
def outside():
    """Each context made with `new_context`, as render_check makes them, takes
    outside files from one store. `browser.new_page()` in test_kit.py does not:
    its pages load nothing from outside."""
    try:
        from playwright.sync_api import Browser
    except ImportError:     # the tests that need no browser still run
        yield None
        return
    store, real = Outside(), Browser.new_context
    Browser.new_context = store.wrap(real)
    yield store
    Browser.new_context = real
