"""Accessibility checks that a machine can make.

* Colour contrast: every foreground/background token pair used in the
  stylesheet meets WCAG 2 AA for body text (4.5:1), in both themes. The ratios
  are computed from app.css itself, so a palette edit that breaks contrast
  fails here.
* Structure of every rendered page: a language, one h1, a skip link to <main>,
  a label for every form control, and nothing operable that the keyboard
  cannot reach (no positive tabindex, no click handlers on non-controls).

What it cannot check: whether the reading order makes sense, whether focus is
visible on every element in every browser, or how a screen reader announces
HTMX updates. Those need a person; see CONTRIBUTING.md.
"""

from __future__ import annotations

import re
from html.parser import HTMLParser
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

CSS = (Path(__file__).parent.parent / "src" / "ailab" / "web" / "static" / "app.css").read_text(
    encoding="utf-8"
)

# WCAG 2.x success criterion 1.4.3 (AA) for normal-size text.
AA_TEXT = 4.5

PAIRS = [
    ("text", "bg"),
    ("text", "surface"),
    ("text", "surface-2"),
    ("muted", "bg"),
    ("muted", "surface"),
    ("accent", "bg"),
    ("accent", "surface"),
    ("accent-text", "accent"),
    ("banner-text", "banner-bg"),
    ("trusted-text", "trusted-bg"),
    ("user-text", "user-bg"),
    ("untrusted-text", "untrusted-bg"),
    ("ok-text", "ok-bg"),
    ("warn-text", "warn-bg"),
    ("text", "code-bg"),
]


def _tokens(block_selector: str) -> dict[str, str]:
    match = re.search(re.escape(block_selector) + r"\s*\{(?P<body>[^}]*)\}", CSS)
    assert match, f"no CSS block for {block_selector}"
    return dict(re.findall(r"--([\w-]+):\s*(#[0-9a-fA-F]{6})", match.group("body")))


def _luminance(hex_colour: str) -> float:
    channels = [int(hex_colour[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    linear = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def contrast(foreground: str, background: str) -> float:
    lighter, darker = sorted((_luminance(foreground), _luminance(background)), reverse=True)
    return (lighter + 0.05) / (darker + 0.05)


THEMES = {"light": _tokens(":root"), "dark": _tokens(':root[data-theme="dark"]')}


def test_contrast_formula_matches_known_values() -> None:
    assert contrast("#000000", "#ffffff") == pytest.approx(21.0)
    assert contrast("#ffffff", "#ffffff") == pytest.approx(1.0)
    assert contrast("#767676", "#ffffff") == pytest.approx(4.54, abs=0.01)


def test_dark_theme_is_defined_twice_identically() -> None:
    """The OS-preference block and the explicit toggle must not drift apart."""
    media = re.search(
        r'@media \(prefers-color-scheme: dark\)\s*\{\s*:root:not\(\[data-theme="light"\]\)\s*\{(?P<body>[^}]*)\}',
        CSS,
    )
    assert media
    assert dict(re.findall(r"--([\w-]+):\s*(#[0-9a-fA-F]{6})", media.group("body"))) == THEMES["dark"]


@pytest.mark.parametrize("theme", sorted(THEMES))
@pytest.mark.parametrize(("foreground", "background"), PAIRS)
def test_text_contrast_meets_wcag_aa(theme: str, foreground: str, background: str) -> None:
    tokens = THEMES[theme]
    ratio = contrast(tokens[foreground], tokens[background])
    assert ratio >= AA_TEXT, f"{theme}: --{foreground} on --{background} is {ratio:.2f}:1"


class _PageAudit(HTMLParser):
    """Collects what the structural checks need from one HTML page."""

    def __init__(self) -> None:
        super().__init__()
        self.lang = ""
        self.h1 = 0
        self.ids: list[str] = []
        self.label_for: set[str] = set()
        self.controls: list[tuple[str, str]] = []  # (tag, id)
        self.problems: list[str] = []
        self.skip_target = ""
        self.has_main = False
        self._in_label = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = {key: value or "" for key, value in attrs}
        if tag == "html":
            self.lang = a.get("lang", "")
        if tag == "h1":
            self.h1 += 1
        if tag == "main" and a.get("id") == "main":
            self.has_main = True
        if "id" in a:
            self.ids.append(a["id"])
        if tag == "a" and "skip-link" in a.get("class", ""):
            self.skip_target = a.get("href", "")
        if tag == "label":
            self._in_label += 1
            if a.get("for"):
                self.label_for.add(a["for"])
        is_control = tag in ("input", "select", "textarea")
        if is_control and a.get("type") not in ("hidden", "submit") and self._in_label == 0:
            self.controls.append((tag, a.get("id", "")))
        if tag == "img" and "alt" not in a:
            self.problems.append("an <img> has no alt attribute")
        tabindex = a.get("tabindex", "")
        if tabindex.lstrip("-").isdigit() and int(tabindex) > 0:
            self.problems.append(f"positive tabindex on <{tag}>")
        if tag in ("div", "span", "li", "td") and any(key.startswith("on") for key in a):
            self.problems.append(f"inline event handler on non-control <{tag}>")

    def handle_endtag(self, tag: str) -> None:
        if tag == "label":
            self._in_label -= 1


PAGES = ["/", "/progress", "/progress/summary", "/glossary", "/playground", "/settings", "/labs/L1", "/labs/L1/compare", "/labs/L2"]


@pytest.mark.parametrize("path", PAGES)
def test_page_structure_is_accessible(lab_client: TestClient, path: str) -> None:
    response = lab_client.get(path)
    assert response.status_code == 200
    audit = _PageAudit()
    audit.feed(response.text)
    assert audit.lang == "en"
    assert audit.h1 == 1, f"{path} has {audit.h1} h1 elements"
    assert audit.skip_target == "#main" and audit.has_main, "skip link must target <main id=main>"
    unlabelled = [f"<{tag} id={id_!r}>" for tag, id_ in audit.controls if id_ not in audit.label_for]
    assert not unlabelled, f"{path}: form controls without a label: {unlabelled}"
    duplicates = sorted({i for i in audit.ids if audit.ids.count(i) > 1})
    assert not duplicates, f"{path}: duplicate ids {duplicates}"
    assert not audit.problems, f"{path}: {audit.problems}"
