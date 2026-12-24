"""The step 8.3 manipulation evaluation with matching 1.3.0 / scoring 2.4.0 as the "after" policy.

The frozen tool ``run_manipulation_evaluation.py`` is not edited; this sets its ``NEW`` and runs
it, so "before" stays 1.1.0 / 2.2.0. Usage: ``run_manipulation_step84.py <split> <name>``.
"""

from evaluation.tools import run_manipulation_evaluation as tool

tool.NEW = {"matching_config_version": "1.3.0", "scoring_config_version": "2.4.0"}

if __name__ == "__main__":
    tool.main()
