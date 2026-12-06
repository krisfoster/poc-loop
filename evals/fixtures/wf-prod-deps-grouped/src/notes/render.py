"""Renders a note's body for the portal."""
import html


def render(body: str) -> str:
    """Escape the body and keep paragraph breaks. The full Markdown renderer uses jinja2 templates."""
    paragraphs = [p.strip() for p in body.split("\n\n") if p.strip()]
    return "\n".join("<p>%s</p>" % html.escape(p) for p in paragraphs)
