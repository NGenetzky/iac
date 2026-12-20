import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import pytest  # noqa: E402

import owrt  # noqa: E402


def pytest_addoption(parser):
    parser.addoption(
        "--host",
        action="append",
        default=None,
        help="SSH destination of the router (repeatable). Default: flint",
    )


def pytest_generate_tests(metafunc):
    if "host" in metafunc.fixturenames:
        hosts = metafunc.config.getoption("host") or ["flint"]
        metafunc.parametrize("host", hosts, scope="session")


@pytest.fixture(autouse=True)
def _reachable(request):
    host = request.node.callspec.params.get("host") if hasattr(request.node, "callspec") else None
    if host is None:
        return
    try:
        owrt.run(host, "true", timeout=20)
    except (owrt.SSHError, owrt.subprocess.TimeoutExpired) as e:
        pytest.skip(f"cannot ssh to {host}: {e}")
