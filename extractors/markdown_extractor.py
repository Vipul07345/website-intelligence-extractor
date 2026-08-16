import logging
from bs4 import BeautifulSoup
import markdownify

log = logging.getLogger("MarkdownExtractor")


def convert_html_to_markdown(html: str) -> str:
    """Convert homepage HTML to clean Markdown text, stripping scripts, styles, and SVG noise."""
    if not html:
        return ""

    try:
        soup = BeautifulSoup(html, "lxml")

        # Remove non-content tags
        for tag in soup(["script", "style", "svg", "noscript", "iframe"]):
            tag.decompose()

        clean_html = str(soup)
        md_text = markdownify.markdownify(
            clean_html,
            heading_style="ATX",
            strip=["script", "style", "svg"]
        )

        # Normalize whitespace and blank lines
        lines = [line.strip() for line in md_text.splitlines()]
        clean_lines = []
        blank = False
        for line in lines:
            if line:
                clean_lines.append(line)
                blank = False
            elif not blank:
                clean_lines.append("")
                blank = True

        return "\n".join(clean_lines).strip()

    except Exception as e:
        log.warning(f"Failed to convert HTML to Markdown: {e}")
        return ""
