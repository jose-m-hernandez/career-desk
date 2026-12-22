# career-desk

A read-only desk: it checks exported feeds against schemas and writes one static page. Standard library only.

- Run the tests from the repo root: `python3 -m unittest discover -s tests`.
- Read the shipped export: `DESK_EXPORT_DIR=fixtures/export PYTHONPATH=src python3 -m career_desk`.
- The desk never writes to the export folder; its only output is `index.html`.
- All fixtures and test inputs are invented (made-up companies, dates in 2099). Keep them so.
- No personal data, real names, employer names or real figures in the repo, a test or a commit.
- A few test inputs look alarming on purpose (a script string, amount-shaped text); each is a deliberate check.
- On the page, a refusal names a rule, not the contents of any cell; an application id from the manifest is shown only when it is id-shaped (a capital letter and 4 to 6 digits), otherwise the cell reads `not shown`.
