"""Render lesson markdown (concept pages and debriefs) to safe HTML.

WHY raw HTML is disabled: lesson files are first-party today, but labs are
designed to be contributed. Rendering markdown with inline HTML switched off
means a contributed lesson cannot smuggle script into a learner's browser, and
the Content-Security-Policy is a second line behind that.
"""

from __future__ import annotations

from markdown_it import MarkdownIt
from markupsafe import Markup

from ailab.labs.loader import CITATION_RE


def _renderer() -> MarkdownIt:
    return MarkdownIt("commonmark", {"html": False}).enable("table")


def render_lesson(markdown_text: str) -> Markup:
    """Convert lesson markdown to HTML and turn ``[Rn]`` into links to reference n."""
    html = _renderer().render(markdown_text)
    linked = CITATION_RE.sub(
        r'<a class="cite" href="#ref-\1" aria-label="Reference \1">[\1]</a>', html
    )
    # Safe to mark as markup: markdown-it escaped the text, and the substitution
    # only inserts digits captured by the citation pattern.
    return Markup(linked)  # noqa: S704
