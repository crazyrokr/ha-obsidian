"""Startup, webui/ingress and declared-port coverage against the real container.

Every test follows the Given-When-Then structure.
"""

import socket
import ssl

import pytest
import yaml

from conftest import CONFIG_PATH, wait_until


def _config():
    return yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))


@pytest.mark.feature("webui")
def test_container_starts_healthy_serving_webui(app_container):
    # Given the built add-on image launched against the fake Supervisor
    # When the container is up and the webui endpoint is requested
    assert app_container.state_running()
    response = app_container.get(3000, "/")
    # Then the Selkies dashboard answers on the declared webui port
    assert response.status == 200
    assert b"Selkies" in response.body


@pytest.mark.feature("ingress")
def test_ingress_port_serves_the_app(app_container):
    # Given the add-on declares ingress on its ingress_port
    ingress_port = _config()["ingress_port"]
    # When the same endpoint is requested on the declared ingress port
    response = app_container.get(ingress_port, "/")
    # Then the app answers there — this is what HA's ingress proxies to
    assert response.status == 200
    assert "text/html" in response.headers.get("content-type", "")


@pytest.mark.feature("port:3000/tcp")
def test_port_3000_reachable_on_published_address(app_container):
    # Given the container publishes the declared port 3000/tcp on 127.0.0.1
    # When the published port is requested over HTTP
    response = app_container.get(3000, "/")
    # Then the web server answers
    assert response.status == 200


@pytest.mark.feature("port:3001/tcp")
def test_port_3001_reachable_on_published_address(app_container):
    # Given the container publishes the declared port 3001/tcp on 127.0.0.1
    port = app_container.port(3001)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    # When a client connects to the published port (nginx serves TLS there)
    with socket.create_connection(("127.0.0.1", port), timeout=10) as raw:
        with context.wrap_socket(raw, server_hostname="localhost") as tls:
            negotiated = tls.version()
    # Then the port is reachable and speaks TLS
    assert negotiated in ("TLSv1.2", "TLSv1.3")


@pytest.mark.feature("port:8082/tcp")
def test_port_8082_serves_the_selkies_app(app_container, container_http):
    # Given the declared port 8082/tcp is served by the Selkies app server,
    # which the base image binds to the container loopback (a published
    # mapping cannot reach a loopback-bound socket, so the declared port is
    # verified where it is actually served)
    # When the in-container endpoint is requested
    def serving():
        try:
            return container_http("GET", "http://127.0.0.1:8082/")["status"] == 200
        except RuntimeError:
            return False

    # Then the Selkies app answers on 8082
    assert wait_until(serving, timeout=120)
