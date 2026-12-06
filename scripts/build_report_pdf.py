#!/usr/bin/env python
"""Build the report PDF from its Markdown source (optional helper for the submission).

    python scripts/build_report_pdf.py
    python scripts/build_report_pdf.py --src docs/report_drafts/27_report_v1_draft.md \
        --out report.pdf

Needs `pandoc` and a Chrome or Chromium on this machine (the default Windows and macOS install
paths and the PATH are searched; set CHROME to its path if it is not found). Markdown ->
self-contained HTML with pandoc (figures are read from the folder of the source file and
embedded), then HTML -> PDF with headless Chrome. The report's own "Contents"
list is the table of contents, so none is generated. Markdown joins two consecutive lines into
one, so the author and course lines under the title get a forced line break first
(`prepare_markdown`). The PDF is a build artifact: it is written under results/ (gitignored)
and is not committed. Check the page count and open it before submitting.
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import date
from pathlib import Path

from medrag.config import PROJECT_ROOT

DEFAULT_SRC = PROJECT_ROOT / "docs" / "report_drafts" / "27_report_v1_draft.md"
CHROME_NAMES = ("google-chrome", "chromium", "chromium-browser", "chrome")
CHROME_MAC = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
CHROME_WINDOWS_SUFFIX = Path("Google") / "Chrome" / "Application" / "chrome.exe"
WINDOWS_INSTALL_ROOTS = ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")
CSS = """
body{font:10.5pt/1.45 Georgia,"Times New Roman",serif;max-width:none;margin:0;color:#111}
h1{font-size:20pt}
h2{font-size:15pt;margin-top:1.6em;border-bottom:1px solid #bbb;padding-bottom:2px}
h3{font-size:12.5pt} h4{font-size:11pt}
table{border-collapse:collapse;margin:.8em 0;font-size:8.8pt;width:100%}
th,td{border:1px solid #bbb;padding:3px 5px;vertical-align:top} th{background:#eef0f3}
code{font-size:8.6pt;background:#f2f3f5;padding:0 2px}
pre{font-size:8pt;background:#f6f7f9;padding:6px;overflow-wrap:anywhere;white-space:pre-wrap}
img{max-width:100%}
blockquote{border-left:3px solid #999;margin-left:0;padding-left:10px;color:#333}
tr,img{page-break-inside:avoid} h2,h3,h4{page-break-after:avoid}
@page{size:Letter;margin:0.8in}
"""


def prepare_markdown(text: str) -> tuple[str, str]:
    """Return (title, markdown). The title is the first `# ` heading. The lines of the first
    paragraph under it (authors, course) get a trailing hard line break so they stay on
    separate lines. Raises ValueError if there is no `# ` heading."""
    lines = text.splitlines()
    try:
        start = next(i for i, line in enumerate(lines) if line.startswith("# "))
    except StopIteration:
        raise ValueError("the source has no '# ' title heading") from None
    title = lines[start][2:].strip()
    i = start + 1
    while i < len(lines) and not lines[i].strip():
        i += 1
    block = []
    while i < len(lines) and lines[i].strip() and not lines[i].startswith("#"):
        block.append(i)
        i += 1
    for index in block[:-1]:
        lines[index] = lines[index].rstrip() + "  "
    return title, "\n".join(lines) + "\n"


def find_chrome() -> str | None:
    """CHROME if set, else the default Windows or macOS install, else one on the PATH."""
    candidates = [os.environ.get("CHROME", "")]
    candidates += [str(Path(os.environ[root]) / CHROME_WINDOWS_SUFFIX)
                   for root in WINDOWS_INSTALL_ROOTS if os.environ.get(root)]
    candidates.append(CHROME_MAC)
    candidates += [shutil.which(name) or "" for name in CHROME_NAMES]
    return next((c for c in candidates if c and Path(c).exists()), None)


def build(src: Path, out: Path) -> int:
    pandoc, chrome = shutil.which("pandoc"), find_chrome()
    if not pandoc:
        print("pandoc not found: install it (https://pandoc.org/installing.html, for example "
              "`brew install pandoc` or `winget install JohnMacFarlane.Pandoc`)", file=sys.stderr)
        return 1
    if not chrome:
        print("Chrome not found: install it or set CHROME to its path", file=sys.stderr)
        return 1
    title, markdown = prepare_markdown(src.read_text(encoding="utf-8"))
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        (tmp / "report.md").write_text(markdown, encoding="utf-8")
        (tmp / "style.css").write_text(CSS, encoding="utf-8")
        html = tmp / "report.html"
        subprocess.run([pandoc, str(tmp / "report.md"), "-f", "gfm", "-t", "html5", "-s",
                        "--embed-resources", f"--resource-path={src.parent}", "-c",
                        str(tmp / "style.css"), "--metadata", f"pagetitle={title}", "-o",
                        str(html)], check=True)
        subprocess.run([chrome, "--headless", "--disable-gpu", "--no-pdf-header-footer",
                        f"--print-to-pdf={out}", html.as_uri()], check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if not out.is_file() or out.stat().st_size == 0:
        print(f"no PDF was written to {out}", file=sys.stderr)
        return 1
    pages = len(re.findall(rb"/Type\s*/Page[^s]", out.read_bytes()))
    print(f"{out} ({out.stat().st_size / 1024:.0f} KiB, about {pages} pages)")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--src", type=Path, default=DEFAULT_SRC)
    parser.add_argument("--out", type=Path, default=None,
                        help="default: results/<today>_report_pdf/report.pdf")
    args = parser.parse_args(argv)
    if not args.src.is_file():
        print(f"{args.src} not found", file=sys.stderr)
        return 1
    folder = PROJECT_ROOT / "results" / f"{date.today():%Y-%m-%d}_report_pdf"
    out = (args.out or folder / "report.pdf").resolve()
    try:
        return build(args.src, out)
    except (ValueError, subprocess.CalledProcessError) as exc:
        print(exc, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
