"""Step 8.6: the interpretation and manipulation evaluations with matching 1.3.0 against 1.4.0.

The tools, datasets and labels are those of the earlier steps; only the compared versions change.

    python -m evaluation.tools.run_step86_benchmarks interpretation dev --out LABEL
    python -m evaluation.tools.run_step86_benchmarks manipulation dev LABEL
"""

from __future__ import annotations

import os
import sys

OLD = {"matching_config_version": "1.3.0", "scoring_config_version": "2.4.0"}
NEW = {"matching_config_version": "1.4.0", "scoring_config_version": "2.5.0"}


def main() -> int:
    which = sys.argv.pop(1)
    os.environ["ATS_EXTRACTION_CONFIG_VERSION"] = "1.2.0"
    if which == "interpretation":
        from evaluation.tools import run_interpretation_evaluation as tool
    else:
        from evaluation.tools import run_manipulation_evaluation as tool
    tool.OLD, tool.NEW = OLD, NEW
    return int(tool.main() or 0)


if __name__ == "__main__":
    sys.exit(main())
