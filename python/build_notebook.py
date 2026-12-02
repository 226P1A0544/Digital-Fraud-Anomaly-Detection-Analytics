"""
Turn python/fraud_analysis.py (percent-format cells) into notebooks/fraud_analysis.ipynb.

    python python/build_notebook.py            # build only
    python python/build_notebook.py --execute  # build and run it, saving the outputs inside

The .py file is the single source of truth; edit it and rebuild.
"""
import re
import sys
from pathlib import Path

import nbformat
from nbformat.v4 import new_code_cell, new_markdown_cell, new_notebook

ROOT = Path(__file__).resolve().parent.parent
src = (ROOT / "python" / "fraud_analysis.py").read_text()

cells = []
for block in re.split(r"^# %%", src, flags=re.M)[1:]:
    header, _, body = block.partition("\n")
    body = body.strip("\n")
    if "[markdown]" in header:
        text = "\n".join(re.sub(r"^# ?", "", line) for line in body.splitlines())
        cells.append(new_markdown_cell(text))
    elif body.strip():
        cells.append(new_code_cell(body))

nb = new_notebook(cells=cells)
nb.metadata["kernelspec"] = {"display_name": "Python 3", "language": "python", "name": "python3"}
out = ROOT / "notebooks" / "fraud_analysis.ipynb"
out.parent.mkdir(exist_ok=True)

if "--execute" in sys.argv:
    from nbconvert.preprocessors import ExecutePreprocessor
    ExecutePreprocessor(timeout=600, kernel_name="python3").preprocess(nb, {"metadata": {"path": str(out.parent)}})

nbformat.write(nb, out)
print(f"Wrote {out}  ({len(cells)} cells, executed={'--execute' in sys.argv})")
