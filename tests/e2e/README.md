# Docker e2e suite

End-to-end tests that run the real add-on image against a reconstructed
Home Assistant Supervisor environment, built on the `ha-app-e2e` harness
(`crazyrokr/gha-workflows`). The release workflow runs this suite before
publishing anything; CI must set `HA_APP_E2E=1` — without it the harness
skips every test (an all-skipped run is not verification).

## Running

```bash
docker build obsidian -t ha-obsidian:e2e   # optional; the suite builds it too
HA_APP_E2E=1 python -m pytest tests/e2e --junitxml=report.xml --strict-markers -v
```

Temp dirs come from `tempfile.mkdtemp()`, so set `TMPDIR` to keep them on a
writable volume in CI.

## What is reconstructed

- **Fake Supervisor**: the harness starts a companion container per app
  container that serves `/addons/self/options/config` (and the ping/info
  surface) under the hostname `supervisor` on the session network. The
  companion runs with `--entrypoint node`, but the Obsidian base image ships
  no node, so the suite builds the real add-on image and adds one inert
  overlay layer that installs nodejs solely so the companion can run; the
  add-on itself never executes node and every add-on layer is identical to
  the published image.
- **`map:` mounts as real host dirs**: `app_config:/config` is the harness
  volume dir; `share:/share` gets a dedicated container because the harness
  `launch()` has no mount slot for it. Host dirs are mode 0777 so the
  container's app user can write — the Supervisor chowns the real add-on
  dirs to the add-on user, and the harness cannot inject `PUID`/`PGID`.
- **Declared ports** are published on 127.0.0.1. Port 8082 is served by the
  Selkies app server bound to the *container* loopback (base-image design),
  so a published mapping cannot reach it from the host; the suite verifies
  that declared port where it is actually served, from inside the container.

## Coverage contract

`coverage-manifest.json` lists every declared feature and external
dependency. `conftest.py` writes each test's `feature`/`external_dep`
markers into the junit XML as repeatable `<property name="feature" .../>` /
`<property name="external_dep" .../>` entries — the release runner's
`verify-e2e` reads exactly these properties and requires every manifest key
to be covered by a **passed** test (dependency-backed tests fail, never
skip). `test_declared_features_coverage.py` additionally parses
`obsidian/config.yaml` and fails if a declared key (webui, ingress, any
`ports:` or `map:` entry) lacks a manifest entry or a claiming test.

**Honest limitation:** config-derived keys are enforced automatically; a
*custom* feature (the open-url forwarder, theme sync) is invisible to
`config.yaml` and is only enforced through the hand-maintained manifest —
a custom feature missing from the manifest would still pass.
