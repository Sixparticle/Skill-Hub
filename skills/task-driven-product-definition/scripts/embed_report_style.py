"""Embed the V4 stylesheet in a single-file report without reserializing HTML."""
import argparse
import re
from pathlib import Path

STYLESHEET = Path(__file__).resolve().parents[1] / "assets" / "report-v4.css"
HEAD = re.compile(rb"<head\b[^>]*>(.*?)</head\s*>", re.IGNORECASE | re.DOTALL)
STYLE = re.compile(rb"<style\b[^>]*>(.*?)</style\s*>", re.IGNORECASE | re.DOTALL)


def embed_style(html: bytes, css: bytes) -> bytes:
    head = HEAD.search(html)
    if head is None:
        raise ValueError("Expected a report with an explicit <head>.")
    styles = list(STYLE.finditer(html, *head.span(1)))
    if len(styles) != 1:
        raise ValueError("Expected exactly one inline <style> in the report head.")
    start, end = styles[0].span(1)
    newline = b"\r\n" if html[start:start + 2] == b"\r\n" else b"\n"
    return html[:start] + newline + css + html[end:]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="HTML with one inline style in its head")
    parser.add_argument("output", type=Path, help="New standalone HTML file")
    args = parser.parse_args()
    try:
        rendered = embed_style(args.source.read_bytes(), STYLESHEET.read_bytes())
        with args.output.open("xb") as output:
            output.write(rendered)
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
