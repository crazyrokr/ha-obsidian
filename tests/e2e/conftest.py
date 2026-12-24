"""Fixtures for the Obsidian add-on Docker e2e suite.

The suite runs the real add-on image against a reconstructed Supervisor
environment built by the ``ha-app-e2e`` harness: a fake-Supervisor companion
serves the add-on options under the hostname ``supervisor``, the ``map:``
mounts are backed by real host directories, and every declared port is
published on 127.0.0.1. The whole suite is skipped unless ``HA_APP_E2E=1``
(the harness gate), so CI must set it explicitly.
"""

import json
import subprocess
import tempfile
import time
import uuid
from pathlib import Path

import pytest

from ha_app_e2e import launch, remove_tree

pytest_plugins = ("ha_app_e2e.plugin",)

REPO_ROOT = Path(__file__).resolve().parents[2]
ADDON_DIR = REPO_ROOT / "obsidian"
CONFIG_PATH = ADDON_DIR / "config.yaml"
MANIFEST_PATH = Path(__file__).parent / "coverage-manifest.json"
IMAGE_TAG = "ha-obsidian:e2e"

# The add-on declares no `options:` in config.yaml, so this is exactly what
# the Supervisor would hand to the container.
ADDON_OPTIONS = {}


def pytest_configure(config):
    config.addinivalue_line(
        "markers", "feature(name): declared add-on feature exercised by this test"
    )
    config.addinivalue_line(
        "markers",
        "external_dep(name): external dependency reconstructed for this test",
    )


@pytest.fixture(autouse=True)
def record_coverage_markers(record_property, request):
    """Write feature/external_dep markers into the junit XML as properties.

    junit omits markers otherwise; the release runner's verify-e2e reads
    exactly these properties to prove every manifest key was covered by a
    passing test.
    """
    for marker in request.node.iter_markers("feature"):
        record_property("feature", marker.args[0])
    for marker in request.node.iter_markers("external_dep"):
        record_property("external_dep", marker.args[0])


def _base_image():
    for line in (ADDON_DIR / "Dockerfile").read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if stripped.upper().startswith("FROM "):
            return stripped.split()[1]
    raise RuntimeError("no FROM line found in the add-on Dockerfile")


# The harness starts its fake-Supervisor companion from the app image with
# `--entrypoint node`; the Obsidian base image ships no node, so the suite
# adds one inert layer that provides it. The add-on itself never runs node:
# every add-on layer is byte-identical to the published image, and the
# companion only serves the options JSON over HTTP.
_NODE_OVERLAY_DOCKERFILE = """\
FROM ha-obsidian:e2e-addon
RUN command -v node >/dev/null 2>&1 || (apt-get update \\
 && apt-get install -y --no-install-recommends nodejs \\
 && rm -rf /var/lib/apt/lists/*)
"""


@pytest.fixture(scope="session")
def addon_image():
    """Build the add-on image; the harness never builds, the suite must."""
    addon_tag = f"{IMAGE_TAG}-addon"
    result = subprocess.run(
        [
            "docker", "build", str(ADDON_DIR), "-t", addon_tag,
            "--build-arg", f"BUILD_FROM={_base_image()}",
        ],
        capture_output=True, text=True, timeout=1800,
    )
    if result.returncode != 0:
        pytest.fail(f"docker build failed:\n{result.stderr[-4000:]}")
    overlay_dir = Path(tempfile.mkdtemp())
    (overlay_dir / "Dockerfile").write_text(_NODE_OVERLAY_DOCKERFILE, encoding="utf-8")
    overlay = subprocess.run(
        ["docker", "build", str(overlay_dir), "-t", IMAGE_TAG],
        capture_output=True, text=True, timeout=1800,
    )
    if overlay.returncode != 0:
        pytest.fail(f"node overlay build failed:\n{overlay.stderr[-4000:]}")
    return IMAGE_TAG


@pytest.fixture(scope="session")
def app_container(addon_image, e2e_network, request):
    """The add-on container with its fake-Supervisor companion.

    The host directory behind /config (the app_config map) is created here
    and mode 0777 so the container's app user can write into it — the
    Supervisor chowns the real add-on config dir to the add-on user, and
    the harness cannot inject PUID/PGID into the container.
    """
    volume = Path(tempfile.mkdtemp())
    volume.chmod(0o777)

    def cleanup():
        remove_tree(volume, image=addon_image)

    request.addfinalizer(cleanup)
    return launch(
        addon_image, e2e_network, ADDON_OPTIONS, request.addfinalizer,
        ("3000", "3001", "8082"), volume=volume,
    )


@pytest.fixture(scope="session")
def share_mount(addon_image, e2e_network, request):
    """A second container of the same image with /share backed by a host dir.

    The harness launch() has no mount slot for /share, so the share map is
    reconstructed with a dedicated container; the mount itself is what the
    declared dependency guarantees, so full app readiness is not required —
    the fixture only waits until docker exec works.
    """
    share = Path(tempfile.mkdtemp())
    share.chmod(0o777)
    name = f"ha-app-e2e-share-{uuid.uuid4().hex}"

    def cleanup():
        subprocess.run(["docker", "rm", "-f", name], capture_output=True, timeout=60)
        remove_tree(share, image=addon_image)

    request.addfinalizer(cleanup)
    subprocess.run(
        [
            "docker", "run", "-d", "--name", name, "--network", e2e_network,
            "--tmpfs", "/tmp", "-v", f"{share}:/share", addon_image,
        ],
        capture_output=True, text=True, timeout=120, check=True,
    )
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        probe = subprocess.run(
            ["docker", "exec", name, "true"], capture_output=True, timeout=60
        )
        if probe.returncode == 0:
            break
        time.sleep(1)
    else:
        pytest.fail(f"share container {name} never became execable")
    return name, share


_IN_CONTAINER_HTTP = """
import json, sys, urllib.error, urllib.request

method, url, body = sys.argv[1], sys.argv[2], sys.argv[3]
data = body.encode() if body else None
headers = {"Content-Type": "application/json"} if data else {}
request = urllib.request.Request(url, data=data, method=method, headers=headers)
try:
    with urllib.request.urlopen(request, timeout=10) as response:
        print(json.dumps({"status": response.status,
                          "body": response.read().decode("utf-8", "replace")}))
except urllib.error.HTTPError as error:
    print(json.dumps({"status": error.code,
                      "body": error.read().decode("utf-8", "replace")}))
"""


@pytest.fixture(scope="session")
def container_http(app_container):
    """Issue an HTTP request from inside the app container (loopback-only services)."""

    def call(method, url, body=None):
        result = app_container.exec(
            ["python3", "-c", _IN_CONTAINER_HTTP, method, url, body or ""]
        )
        if result.returncode != 0:
            raise RuntimeError(
                f"in-container {method} {url} failed: {result.stderr[-2000:]}"
            )
        return json.loads(result.stdout)

    return call


def wait_until(predicate, timeout=60.0, interval=1.0):
    """Poll a predicate until it returns truthy; yield that value or the last one."""
    deadline = time.monotonic() + timeout
    while True:
        value = predicate()
        if value:
            return value
        if time.monotonic() >= deadline:
            return value
        time.sleep(interval)
