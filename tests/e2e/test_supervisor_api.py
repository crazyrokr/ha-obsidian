"""The HA Supervisor API surface, reconstructed by the harness companion.

Every test follows the Given-When-Then structure.
"""

import json

import pytest


@pytest.mark.external_dep("ha-supervisor-api")
def test_supervisor_api_serves_addon_options(app_container, container_http):
    # Given the fake-Supervisor companion reachable under the hostname
    # `supervisor` on the e2e network
    # When the add-on queries its own options through the Supervisor API
    response = container_http(
        "GET", "http://supervisor/addons/self/options/config"
    )
    # Then the Supervisor envelope answers with the add-on options
    assert response["status"] == 200
    payload = json.loads(response["body"])
    assert payload["result"] == "ok"
    assert payload["data"] == {}


@pytest.mark.external_dep("ha-supervisor-api")
def test_supervisor_api_answers_ping(app_container, container_http):
    # Given the same Supervisor surface
    # When the add-on pings the Supervisor
    response = container_http("GET", "http://supervisor/supervisor/ping")
    # Then the Supervisor replies with the documented pong envelope
    assert response["status"] == 200
    payload = json.loads(response["body"])
    assert payload["result"] == "ok"
    assert payload["data"] == "pong"
