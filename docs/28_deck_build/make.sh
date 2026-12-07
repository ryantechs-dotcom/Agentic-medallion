#!/usr/bin/env bash
# Build, validate and render one variant:  bash make.sh <theme> <out.pptx> <renderDir> [--sample]
set -euo pipefail
cd "$(dirname "$0")"
# Needs NODE_PATH (pptxgenjs) and PPTX_SKILL_DIR (validate.py) set; see README.md.
SKILL="${PPTX_SKILL_DIR:?set PPTX_SKILL_DIR}"
node build_deck.js --theme "$1" --out "$2" ${4:-}
python "$SKILL/scripts/office/validate.py" "$2"
powershell -NoProfile -File render.ps1 -Deck "$(cygpath -w "$2")" -OutDir "$(cygpath -w "$3")" ${5:+-Only "$5"}
