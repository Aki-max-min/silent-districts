# Historical district harmonisation

Census 2011 is the provisional anchor. The IIPS survey estimates were built on that frame. Source labels stay in the crosswalk and accepted links use state-specific normalized names or documented aliases. Conflicting source labels remain in the review queue.

NCRB units are evaluated by registration year and worksheet row. Exact names and fuzzy candidates support investigation. Reviewed mappings require source geography evidence and a defensible relationship to the district. For many-to-one links, require evidence for complete, nonoverlapping jurisdiction coverage. A police record has one disposition per year and count conservation compares accepted panel cases plus held cases to source unit cases. Administrative LGD and DataMeet features do not establish police jurisdiction.

Keep reviewed constraints in `configs/crosswalk_rules.yaml` or a private rules file passed as `--crosswalk-review`. Generated crosswalks are review outputs. Rerunning applies the recorded overrides anew and preserves the YAML input.
