"""The declared map: mounts backed by real host directories, both directions.

Every test follows the Given-When-Then structure.
"""

import subprocess

import pytest

APP_USER = "abc"


@pytest.mark.feature("map:app_config:/config")
@pytest.mark.external_dep("map:app_config:/config")
def test_app_config_host_write_visible_in_container(app_container):
    # Given the app_config map is backed by a real host directory
    marker = app_container.volume / "from-host.txt"
    marker.write_text("host-side", encoding="utf-8")
    # When the container reads the mapped path
    result = app_container.exec(["cat", "/config/from-host.txt"])
    # Then the container sees exactly what the host wrote
    assert result.returncode == 0
    assert result.stdout.strip() == "host-side"


@pytest.mark.feature("map:app_config:/config")
@pytest.mark.external_dep("map:app_config:/config")
def test_app_config_container_write_visible_on_host(app_container):
    # Given the app_config map is mounted read-write
    # When the add-on user writes through the mapped path
    # (AppContainer.exec prepends the container name, so --user needs a
    # direct docker exec)
    result = subprocess.run(
        ["docker", "exec", "--user", APP_USER, app_container.name, "sh", "-c",
         "echo from-container > /config/from-container.txt"],
        capture_output=True, text=True, timeout=60,
    )
    assert result.returncode == 0, result.stderr
    # Then the host directory carries the container's write
    written = app_container.volume / "from-container.txt"
    assert written.read_text(encoding="utf-8").strip() == "from-container"


@pytest.mark.feature("map:share:/share")
@pytest.mark.external_dep("map:share:/share")
def test_share_host_write_visible_in_container(share_mount):
    # Given the share map is backed by a real host directory
    name, share = share_mount
    (share / "from-host.txt").write_text("host-side", encoding="utf-8")
    # When the container reads the mapped path
    result = subprocess.run(
        ["docker", "exec", name, "cat", "/share/from-host.txt"],
        capture_output=True, text=True, timeout=60,
    )
    # Then the container sees exactly what the host wrote
    assert result.returncode == 0
    assert result.stdout.strip() == "host-side"


@pytest.mark.feature("map:share:/share")
@pytest.mark.external_dep("map:share:/share")
def test_share_container_write_visible_on_host(share_mount):
    # Given the share map is mounted read-write
    name, share = share_mount
    # When the add-on user writes through the mapped path
    result = subprocess.run(
        ["docker", "exec", "--user", APP_USER, name, "sh", "-c",
         "echo from-container > /share/from-container.txt"],
        capture_output=True, text=True, timeout=60,
    )
    assert result.returncode == 0, result.stderr
    # Then the host directory carries the container's write
    written = share / "from-container.txt"
    assert written.read_text(encoding="utf-8").strip() == "from-container"
