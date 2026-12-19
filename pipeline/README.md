# The Untold Clinical Trials — pipeline

The offline pipeline described in the BRD. Python 3.11+, standard library only so far.

## Status (Dec 18, 2026)

939 trials published (579 finished, 360 still being tested) on 26 topic pages, from 3,180 shortlisted trials read. The built site is in `site/` and is served by Vercel from this repository.

| Stage | Module | State |
| --- | --- | --- |
| P0/P1 Snapshot + ingest | `tested/ingest.py` | Done. Resumable, gzipped pages under `data/snapshots/<date>/` |
| MeSH tree numbers | `tested/mesh.py` | Done. Cached at `data/mesh/trees.json` |
| Data spike | `tested/spike.py` | Done. Findings in `../Data spike report.md` |
| P2/P3 Filters + score | `tested/rank.py` | Done. Writes `data/rank/<date>/ranked.json.gz` |
| P3a Shortlist | `tested/shortlist.py` | Done. 2,195 finished trials; `--extend N` and `--include NCT,...` add more |
| Running trials | `tested/upcoming.py` | Done. 985 shortlisted |
| P4 Labels + results | `tested/results.py` | Done |
| P6 Write cards | AI writing sessions → `cards/written/*.jsonl` | Ongoing, in batches |
| P8 Gates G1–G9 | `tested/cards.py` | Done |
| P7/P10 Topics + site | `tested/site.py` | Done |
| P5 OpenAlex, P9 release guard | — | Not started |

## Run

```bash
cd pipeline
python3 -m tested.ingest registry --snapshot 2026-12-10   # ~470 requests, ~15 min
python3 -m tested.ingest results  --snapshot 2026-12-10   # ~320 requests
python3 -m tested.mesh                                     # once; cached
python3 -m tested.spike --snapshot 2026-12-10
python3 -m tested.rank --snapshot 2026-12-10        # ~30 s
python3 -m tested.shortlist --snapshot 2026-12-10   # fetches 600 full records
python3 -m unittest discover -s tests -t .
```

`data/` is not meant for version control (see `.gitignore`).

## Build the site and add more cards

```
python3 -m tested.site --snapshot 2026-12-10        # writes site/ from the published cards
```

The site is built only from `data/cards/<DATE>/cards.json`, so adding cards is:

1. If the shortlist is used up, extend it without reshuffling what is already there:
   `python3 -m tested.shortlist --snapshot 2026-12-10 --extend 400`
2. Write the next `cards/written/batch-NNN.jsonl` (cards and skips). Each card
   needs a `question` (ending in "?"), and cards that code labels "Single study,
   effect reported" also need a `direction` sentence (gate G9). Fields for cards
   already written can be added in `cards/written/extra-NNN.jsonl`.
3. `python3 -m tested.cards --snapshot 2026-12-10` and fix any `FAIL` lines.
4. `python3 -m tested.site --snapshot 2026-12-10`, then commit and push `site/`; Vercel redeploys.

Topic pages appear on their own once a topic reaches 8 trials.
To take a card down, add `NCT… reason` to `suppress.txt` and rebuild: its page
becomes a "removed" notice so old links keep working. The build refuses to write
the site if any page is missing the disclaimer or shows a dose.

## Analytics

Private visit counting lives in `../analytics/` (see its README). The site only
loads the tracker when `analytics-endpoint.txt` exists here.

## Link preview image

`static/og.png` (1200×630) is the picture shown when someone shares a link. Its
source is `static/og.html`; after editing, render it with headless Chrome from a
folder without a "?" in its path, at a 1200×630 window, and save over `og.png`.
The build copies it and `static/favicon.svg` into `site/assets/`.
