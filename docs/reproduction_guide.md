# Reproduce the historical diagnostics

Use Windows Python 3.12 and the project virtual environment. Install packages with `python -m pip install -r requirements.txt` and verify with `python -m pip check`. Follow the source register for independently authorised raw acquisition.

Run `python -X utf8 scripts/run_day1.py --offline`, then `python -X utf8 scripts/run_day2.py --offline`, then `python -X utf8 scripts/run_day3.py --offline` from the project root. The first two commands can return nonzero after writing outputs when source or scientific gates are open. The Day 3 runner validates the saved Day 2 source and output hashes. Use `--source-eda-only` to omit the synthetic example or `--synthetic` to run the standalone example without research data.

The default local review file is `configs/historical_crosswalk_rules.yaml`. The example rule file supports a new checkout with no additional decisions. A team member with authority to share the reviewed rule file can transfer it privately. An omitted local rules file yields baseline-only coverage.

## Day 4 state feasibility

From the repository root in the Python 3.12 environment, run `scripts/run_day4.py --validate-only` to verify the Day 3 evidence manifest. The `--offline` mode uses local inputs listed in `configs/day4.yaml`, with original publisher files under `data/raw/`. The runner writes candidate tables, diagnostics and an input/output manifest into the configured private directory. An engineering success can accompany a closed scientific gate. Run `--synthetic` for the fully generated fixtures and grouped validation. Use `--approved-analysis` only after the written release and documented validation in [the scientific gate](scientific_gate.md).
