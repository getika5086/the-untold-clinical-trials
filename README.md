# The Untold Clinical Trials

Old drugs and everyday things, tested for new conditions.

A static website of real human clinical trials that tested a treatment for a condition it is rarely tried for, ranked by how unexpected the pairing is, with what each trial found in plain words. Built from public ClinicalTrials.gov records.

For curiosity and education only. Not medical advice.

- `The Untold Clinical Trials — Business Requirements Document.md`: what the site is and how it works
- `Data spike report.md`: the data findings the design is based on
- `pipeline/`: the code that scores the registry, checks the text and builds the site (see `pipeline/README.md`)
- `pipeline/site/`: the built site, served by Vercel (`vercel.json`)

Rebuild locally: `cd pipeline && ./serve.sh`, then open http://localhost:8000.
