# Silent Districts

- Work in the project virtual environment with Python 3.12. Use repository-relative paths and preserve source files byte for byte under `data/raw/`.
- Record publisher, URL, retrieval date, SHA-256, geographic vintage, reference period, units, limitations and access terms. Distinguish published, downloaded, computed and proposed evidence.
- Keep fixtures under `tests/` or pytest temporary directories. Preserve nulls and suppression flags. Review worksheet headers, aggregate rows, jurisdiction changes and ambiguous joins before analysis.
- NFHS-5 district covariates and its state domestic violence module have different sampling domains. Keep modeled small-area estimates and their intervals traceable to the publication.
- Survey prevalence and police registrations measure different constructs. Never subtract counts from percentages or infer a reporting probability, true violence or intent from discordance.
- Obtain both researchers’ and the supervisor’s approval for major methodological changes. Preserve jurisdiction and denominator vintages and require evidence for split or merger decisions.
- Person 1 uses `data-spatial`. Person 2 owns `models-research`. Preserve other branches and user changes.
- Review the explicit staging list and staged diff. Keep restricted records, credentials, unlicensed boundaries, sensitive outputs and unpublished work private. Obtain explicit approval for pushes, remote publication and software licensing.
