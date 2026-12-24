import os
import tempfile

# tests must not touch the user's stored results or cached runs
_tmp = tempfile.mkdtemp(prefix="quietfault-test-")
os.environ["QF_RESULTS"] = os.path.join(_tmp, "results")
os.environ["QF_CACHE"] = os.path.join(_tmp, "runs.sqlite")

import pytest  # noqa: E402

from quietfault.analysis import make_runner  # noqa: E402
from quietfault.devices import list_devices, load_device  # noqa: E402

DEVICES = list_devices()


@pytest.fixture(params=DEVICES)
def device(request):
    return load_device(request.param)


@pytest.fixture
def runner(device):
    r = make_runner(device, device.shipped)
    r.cache = None
    return r


@pytest.fixture(scope="session")
def tank():
    return load_device("tank")
