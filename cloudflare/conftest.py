import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import pytest  # noqa: E402

import cfdns  # noqa: E402


def pytest_addoption(parser):
    parser.addoption(
        "--dns-server",
        action="append",
        default=None,
        help="Resolver to query (repeatable). Default: 1.1.1.1 and 8.8.8.8",
    )


def pytest_generate_tests(metafunc):
    if "dns_server" in metafunc.fixturenames:
        servers = metafunc.config.getoption("dns_server") or ["1.1.1.1", "8.8.8.8"]
        metafunc.parametrize("dns_server", servers, scope="session")


@pytest.fixture(autouse=True)
def _require_dig():
    if not cfdns.shutil.which("dig"):
        pytest.skip("`dig` not installed")
