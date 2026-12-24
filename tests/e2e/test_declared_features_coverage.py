"""Coverage gate: every declared feature/dependency is claimed by a test.

The declared surface is parsed from ``obsidian/config.yaml`` (webui, ingress,
every ``ports:`` entry, every ``map:`` mount) and cross-checked against the
hand-maintained ``coverage-manifest.json`` and the ``feature``/``external_dep``
markers actually present on this suite's tests.

Honest limitation (also in README.md): config-derived keys are enforced
automatically — a new port/map/webui key in config.yaml without a claiming
test fails here. A *custom* feature (the open-url forwarder, theme sync) is
invisible to config.yaml, so it only appears through the hand-maintained
manifest; a custom feature missing from the manifest would still pass.

Every test follows the Given-When-Then structure.
"""

import ast
import json

import pytest
import yaml

from conftest import CONFIG_PATH, MANIFEST_PATH

SUITE_DIR = MANIFEST_PATH.parent


def _load_manifest():
    return json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))


def _declared_feature_keys(config):
    keys = set()
    if config.get("webui"):
        keys.add("webui")
    if config.get("ingress"):
        keys.add("ingress")
    for port in config.get("ports") or {}:
        keys.add(f"port:{port}")
    for mount in config.get("map") or []:
        keys.add(f"map:{mount['type']}:{mount['path']}")
    return keys


def _declared_external_deps(config):
    deps = set()
    for mount in config.get("map") or []:
        deps.add(f"map:{mount['type']}:{mount['path']}")
    # The add-on talks to the Home Assistant Supervisor API; the harness
    # reconstructs that surface with its fake-Supervisor companion.
    deps.add("ha-supervisor-api")
    return deps


def _claimed_marker_values(marker):
    """Collect the string arguments of pytest.mark.<marker>("...") in the suite."""
    values = set()
    for path in sorted(SUITE_DIR.glob("test_*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or not node.args:
                continue
            func = node.func
            if (
                isinstance(func, ast.Attribute)
                and func.attr == marker
                and isinstance(func.value, ast.Attribute)
                and func.value.attr == "mark"
            ):
                first = node.args[0]
                if isinstance(first, ast.Constant) and isinstance(first.value, str):
                    values.add(first.value)
    return values


def test_manifest_is_wellformed():
    # Given the coverage manifest shipped with the suite
    # When it is parsed
    manifest = _load_manifest()
    # Then it carries both key lists
    assert isinstance(manifest["features"], list)
    assert isinstance(manifest["external_deps"], list)


def test_every_config_declared_feature_is_in_the_manifest():
    # Given the feature keys derived from config.yaml
    declared = _declared_feature_keys(yaml.safe_load(CONFIG_PATH.read_text()))
    manifest = _load_manifest()
    # When they are compared against the manifest
    # Then nothing declared is missing from the manifest
    missing = declared - set(manifest["features"])
    assert not missing, f"config.yaml declares features absent from the manifest: {missing}"


def test_every_manifest_feature_is_claimed_by_a_test():
    # Given the manifest features and the feature markers on the suite
    manifest = _load_manifest()
    claimed = _claimed_marker_values("feature")
    # When they are compared
    # Then every manifest feature has a claiming test and no test claims
    # a feature the manifest does not list
    unclaimed = set(manifest["features"]) - claimed
    stale = claimed - set(manifest["features"])
    assert not unclaimed, f"manifest features without a @pytest.mark.feature test: {unclaimed}"
    assert not stale, f"feature markers absent from the manifest: {stale}"


def test_every_config_declared_external_dep_is_in_the_manifest():
    # Given the external dependencies derived from config.yaml
    declared = _declared_external_deps(yaml.safe_load(CONFIG_PATH.read_text()))
    manifest = _load_manifest()
    # When they are compared against the manifest
    missing = declared - set(manifest["external_deps"])
    assert not missing, f"declared external deps absent from the manifest: {missing}"


def test_every_manifest_external_dep_is_claimed_by_a_test():
    # Given the manifest external deps and the external_dep markers
    manifest = _load_manifest()
    claimed = _claimed_marker_values("external_dep")
    # When they are compared
    unclaimed = set(manifest["external_deps"]) - claimed
    stale = claimed - set(manifest["external_deps"])
    assert not unclaimed, f"manifest deps without an @pytest.mark.external_dep test: {unclaimed}"
    assert not stale, f"external_dep markers absent from the manifest: {stale}"


@pytest.mark.parametrize("config_key", ["webui", "ingress", "ports", "map"])
def test_config_surface_parses(config_key):
    # Given the add-on config
    config = yaml.safe_load(CONFIG_PATH.read_text())
    # When the declared surface is read
    # Then the keys this gate depends on are present
    assert config_key in config
