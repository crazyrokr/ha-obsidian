"""The open-url forwarder feature, end to end through the running container.

The chain exercised: xdg-open inside the container (the forwarder) POSTs to
the link daemon on the container loopback; the dashboard-facing endpoint on
the web port hands the queued URL back to the browser, exactly as HA ingress
would deliver it.

Every test follows the Given-When-Then structure.
"""

import json
import uuid

import pytest

from conftest import REPO_ROOT, wait_until


@pytest.mark.feature("open-url")
def test_open_url_forwarder_delivers_url_to_the_dashboard_endpoint(
    app_container, container_http
):
    url = f"https://example.com/e2e-{uuid.uuid4().hex}"
    # Given the link daemon is up behind the web server
    def daemon_up():
        try:
            return container_http("GET", "http://127.0.0.1:8091/api/open-url?wait=0")[
                "status"
            ] in (200, 204)
        except RuntimeError:
            return False

    assert wait_until(daemon_up, timeout=120)
    # When xdg-open inside the container forwards a link
    forwarded = app_container.exec(["/usr/local/bin/xdg-open", url])
    assert forwarded.returncode == 0, forwarded.stderr
    # Then the web port hands the same URL to the dashboard poller
    def delivered():
        response = app_container.get(3000, "/api/open-url?wait=5")
        return response.status == 200 and json.loads(response.body)["url"] == url

    assert wait_until(delivered, timeout=60)


@pytest.mark.feature("open-url")
def test_open_url_script_is_served(app_container):
    # Given the dashboard wiring injects the forwarder client script
    expected = (
        REPO_ROOT / "obsidian" / "root" / "opt" / "ha-open-url" / "open-url.js"
    ).read_bytes()
    # When the script path is requested on the web port
    response = app_container.get(3000, "/open-url.js")
    # Then the add-on's own script is served byte for byte
    assert response.status == 200
    assert response.body == expected
