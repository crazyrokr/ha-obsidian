"""The theme sync feature, end to end through the running container.

The chain exercised: POST /api/set-theme on the web port is proxied by the
web server to the theme daemon, which writes the vault's appearance file
under the mapped /config directory — the host directory behind the mount
shows the result.

Every test follows the Given-When-Then structure.
"""

import json
import urllib.error
import urllib.request

import pytest

from conftest import REPO_ROOT, wait_until


@pytest.mark.feature("theme-sync")
def test_theme_sync_applies_theme_into_the_mapped_config(app_container):
    # Given the web port proxies the theme daemon
    def theme_accepted():
        request = urllib.request.Request(
            f"http://127.0.0.1:{app_container.port(3000)}"
            "/api/set-theme?theme=moonstone",
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                return response.status, json.loads(response.read())
        except urllib.error.HTTPError:
            return None

    # When a theme is requested through the web port
    accepted = wait_until(theme_accepted, timeout=120)
    # Then the daemon accepts the theme
    assert accepted is not None, "theme API never answered through the web port"
    status, payload = accepted
    assert status == 200
    assert payload["status"] == "ok"
    # And the appearance file lands in the host directory behind /config
    appearance = app_container.volume / ".obsidian" / "appearance.json"

    def written():
        return (
            appearance.exists()
            and json.loads(appearance.read_text(encoding="utf-8")).get("theme")
            == "moonstone"
        )

    assert wait_until(written, timeout=30)


@pytest.mark.feature("theme-sync")
def test_theme_script_is_served(app_container):
    # Given the dashboard wiring injects the theme sync client script
    expected = (
        REPO_ROOT / "obsidian" / "root" / "opt" / "ha-theme-sync" / "theme-sync.js"
    ).read_bytes()
    # When the script path is requested on the web port
    response = app_container.get(3000, "/theme-sync.js")
    # Then the add-on's own script is served byte for byte
    assert response.status == 200
    assert response.body == expected
