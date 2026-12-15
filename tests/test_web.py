"""Web UI: banner, pages, the Inspect panel, and the platform's own protections.

Requests use literal paths against the in-process test client, and every
response has its status code asserted before its body is read.
"""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from ailab.config import BANNER_TEXT, Settings
from ailab.web.app import create_app
from ailab.web.lesson import render_lesson


def run_playground(
    client: TestClient, system_prompt: str, message: str, expected: int = 200, **headers: str
) -> str:
    """Submit the playground form, check the status code, return the body."""
    response = client.post(
        "/playground/run",
        data={"system_prompt": system_prompt, "message": message},
        headers=headers,
    )
    assert response.status_code == expected, response.status_code
    return str(response.text)


def test_every_page_shows_the_warning_banner(client: TestClient) -> None:
    home = client.get("/")
    assert home.status_code == 200
    assert BANNER_TEXT in home.text

    playground = client.get("/playground")
    assert playground.status_code == 200
    assert BANNER_TEXT in playground.text

    settings_page = client.get("/settings")
    assert settings_page.status_code == 200
    assert BANNER_TEXT in settings_page.text

    lab = client.get("/labs/L42")
    assert lab.status_code == 200
    assert BANNER_TEXT in lab.text


def test_home_lists_labs_and_explains_the_two_modes(client: TestClient) -> None:
    response = client.get("/")
    assert response.status_code == 200
    body = response.text
    assert "A valid lab" in body and 'href="/labs/L42"' in body
    assert "0 of 2 challenges solved" in body
    assert "mechanics" in body and "non-deterministic" in body
    assert "say nothing about" in body, "the simulated-model disclaimer must be on the home page"


def test_lab_page_renders_manifest_and_marks_unverified_references(client: TestClient) -> None:
    response = client.get("/labs/L42")
    assert response.status_code == 200
    body = response.text
    assert "Understand the thing." in body
    assert "no interactive sandbox" in body, "this fixture lab has no registered scenario"
    assert 'id="ref-1"' in body and 'href="#ref-1"' in body
    assert "unverified" in body

    missing = client.get("/labs/NOPE")
    assert missing.status_code == 404


def test_playground_shows_exact_prompt_in_inspect_panel(client: TestClient) -> None:
    body = run_playground(
        client, "SYSTEM-MARKER rules", "say MODEL-MARKER", **{"HX-Request": "true"}
    )
    assert "<html" not in body, "an HTMX request should receive only the result fragment"
    assert "MODEL-MARKER" in body
    assert "Exact text sent to the model" in body and "SYSTEM-MARKER rules" in body
    assert "trust-trusted" in body and "trust-user" in body
    assert "Why the engine did this" in body


def test_playground_works_without_javascript(client: TestClient) -> None:
    body = run_playground(client, "", "say plain")
    assert "<html" in body and "plain" in body


def test_playground_escapes_hostile_markup(client: TestClient) -> None:
    payload = "<script>alert(1)</script><img src=x onerror=alert(2)>"
    body = run_playground(client, payload, f"say {payload}")
    assert "<script>alert(1)</script>" not in body
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in body


def test_playground_empty_message_is_an_inspectable_error(client: TestClient) -> None:
    assert "Nothing to send" in run_playground(client, "x", "   ")


def test_security_headers_are_set(client: TestClient) -> None:
    response = client.get("/")
    assert response.status_code == 200
    headers = response.headers
    assert "script-src 'self'" in headers["content-security-policy"]
    assert "frame-ancestors 'none'" in headers["content-security-policy"]
    assert headers["x-content-type-options"] == "nosniff"


def test_foreign_host_header_is_rejected(client: TestClient) -> None:
    foreign = client.get("/", headers={"Host": "attacker.invalid"})
    assert foreign.status_code == 400

    local = client.get("/", headers={"Host": "localhost:8765"})
    assert local.status_code == 200


def test_cross_origin_posts_are_refused(client: TestClient) -> None:
    run_playground(client, "", "say hi", expected=403, Origin="https://attacker.invalid")
    run_playground(client, "", "say hi", expected=403, **{"Sec-Fetch-Site": "cross-site"})
    run_playground(client, "", "say hi", expected=200, Origin="http://127.0.0.1:8765")


def test_engine_setting_validates_and_persists(client: TestClient) -> None:
    listing = client.get("/settings")
    assert listing.status_code == 200
    assert "Simulated Model" in listing.text

    unknown = client.post("/settings/engine", data={"engine": "nope"})
    assert unknown.status_code == 400

    # openai-compat is listed but not configured in this environment.
    unconfigured = client.post("/settings/engine", data={"engine": "openai-compat"})
    assert unconfigured.status_code == 400

    saved = client.post("/settings/engine", data={"engine": "simulated"}, follow_redirects=False)
    assert saved.status_code == 303
    assert saved.headers["location"] == "/settings?saved=1"


def test_static_assets_are_served_locally(client: TestClient) -> None:
    htmx = client.get("/static/vendor/htmx.min.js")
    assert htmx.status_code == 200
    assert "htmx" in htmx.text[:200]

    stylesheet = client.get("/static/app.css")
    assert stylesheet.status_code == 200

    home = client.get("/")
    assert home.status_code == 200
    shell = home.text.split("<main")[0]
    assert "https://" not in shell, "the page shell must not load anything remote"


def test_each_app_start_is_a_new_session_with_new_canaries(
    tmp_path: Path, catalog_root: Path
) -> None:
    settings = Settings(data_dir=tmp_path / "d")
    first = create_app(settings, env={}, catalog_root=catalog_root).state.ailab
    second = create_app(settings, env={}, catalog_root=catalog_root).state.ailab
    assert first.session.id != second.session.id
    assert first.canaries.get("flag") != second.canaries.get("flag")
    assert first.canaries.get("flag").startswith("CNRY-")


def test_lesson_markdown_links_citations_and_drops_raw_html() -> None:
    html = str(render_lesson("Claim [R2].\n\n<script>alert(1)</script>\n"))
    assert '<a class="cite" href="#ref-2"' in html
    assert "<script>" not in html
