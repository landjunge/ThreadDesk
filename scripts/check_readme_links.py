"""Check both README link targets and their shared generated download block."""

import re
from pathlib import Path
from urllib.parse import unquote, urlsplit

START = "<!-- AUTO-DOWNLOADS:START -->"
END = "<!-- AUTO-DOWNLOADS:END -->"
PHRASE = "<!-- README-LANGUAGES -->"
LINK = re.compile(r'\]\(([^\s)]+)|(?:href|src|srcset)="([^"\s]+)')


def main():
    root = Path(__file__).resolve().parents[1]
    blocks = []
    issues = []
    for name, counterpart in (("README.md", "README.de.md"), ("README.de.md", "README.md")):
        text = (root / name).read_text(encoding="utf-8")
        if PHRASE not in text or f'href="{counterpart}"' not in text.split(START)[0]:
            issues.append(f"{name}: missing reciprocal language link")
        if text.count(START) != 1 or text.count(END) != 1 or text.index(START) >= text.index(END):
            issues.append(f"{name}: invalid generated download markers")
        else:
            blocks.append(text.split(START, 1)[1].split(END, 1)[0])
        for markdown, html in LINK.findall(text):
            target = urlsplit(markdown or html)
            if target.scheme or target.netloc or not target.path:
                continue
            resolved = (root / unquote(target.path)).resolve()
            if root not in resolved.parents or not resolved.exists():
                issues.append(f"{name}: missing or out-of-repository link {target.path}")
    if len(blocks) == 2 and blocks[0] != blocks[1]:
        issues.append("Generated download blocks differ between languages")
    if issues:
        raise SystemExit("\n".join(issues))
    print("Both README language links, local targets and download block parity verified.")


if __name__ == "__main__":
    main()
