# The Untold Clinical Trials — Business Requirements Document

Nov 26, 2026 · Revised Dec 10, 2026 after engineering review, Dec 13, 2026 for the zero-cost launch plan, and Dec 18, 2026 to match what was built (see [Engineering review changes](#engineering-review-changes))

*Working title until Dec 18, 2026: "They Tested That?". Tagline: "Old drugs and everyday things, tested for new conditions."*

## Executive summary

The Untold Clinical Trials is a free public website where anyone can type a question like "what has been tried for memory?", or pick filters, and get back real human trials, ranked by how unexpected the treatment is for that condition. For each trial they see what scientists tested, on whom, and what they found.

Finished trials are included when they have posted results or a linked publication, so the page can answer "what did they find?". Trials that are still running are included too, in their own "Still being tested" section, showing what is being tested and when results are expected. The ranking uses a **surprise score**: how rarely a type of treatment has been tested for a given condition across the whole trial registry. Sensational wording plays no part.

The site is static. An offline pipeline builds a searchable database of the trials we picked and one page per topic. The search box and filters match against that database in the browser, so there is no live AI, no server and no medical advice.

**Where it stands (Dec 18, 2026): 939 trials, zero spend.** We read 3,180 shortlisted trials (2,195 finished, 985 still running) and picked 939: 579 finished and 360 still being tested. They are spread over 26 topic pages. The plain-language text is drafted with AI in writing sessions run under an existing subscription, so there is no paid model API, no checker model and no audit model. Every trial passes code checks against its record before it is published. The site is hosted on Vercel.

**Naming in this document.** Internally a published trial is still called a *card* (the code, files and gates use the word). On the public site we never say "card": visitors see "trials" or "trials we picked".

## Problem and opportunity

Scientists have tested on humans many things most people would never think of, such as chewing gum after surgery or music for pain. These experiments are hidden in a registry built for professionals, searchable only by disease or drug name.

- **The data is public but hard to explore.** ClinicalTrials.gov holds hundreds of thousands of registered studies. Its search assumes you already know the condition and treatment you're looking for.
- **Results are structured but rarely read.** Trials that post results include outcomes and statistics, but no plain-language summary.
- **Nobody measures "unexpected."** No public tool asks which treatment-condition pairs are rare, or ranks experiments by how far they stray from convention.
- **Popular coverage leans on sensational headlines.** A calm, evidence-labeled alternative is missing.

The opportunity: a curiosity-driven, question-first way into real clinical evidence that is honest about how strong (or weak) each finding is.

## Goals and non-goals

**Goals**

1. A search box and filters, on the home page itself, where a visitor types a question or picks a topic, evidence label, kind of treatment, trial size or year, and gets relevant trials, ranked by surprise, within 300 ms once the page has loaded, with no server.
2. One page per topic ("Heart and circulation", "ADHD, OCD and autism") that also works as a landing page for search and social sharing. A topic gets a page once it has 8 trials; 26 are live.
3. Every card is labeled with how strong the evidence is, derived automatically from the trial's own design and results.
4. A pipeline with no human in the loop: no person reviews, approves, restores or samples cards. Facts on every card are checked by code (see [What the code checks cover](#what-the-code-checks-cover)).
5. Zero running cost: no paid model API (card text is drafted in AI writing sessions under an existing subscription) and free static hosting.
6. An open dataset of cards and surprise scores under CC0 (decision needed; see open questions).

**Non-goals for v1**

- No medical advice, treatment recommendations, dosing or "does this work for me" answers.
- No free-form AI-written answers to the visitor's question. Results are cards built in advance.
- No finished trials without results or a linked paper. (Running trials are in scope; see Scope.)
- No adverse-event data (OpenFDA) or molecular data (EBI). These are candidates for later versions.
- No user accounts or personal health data.
- No trials in sensitive topic areas (self-harm, eating disorders, pregnancy, children). See Scope.

## Target users and use cases

| User | What they type or do | What they get |
| --- | --- | --- |
| Curious readers | "What's been tried for memory?" | The most surprising tested interventions, each with what was found and an evidence label |
| Science writers and educators | Browse a topic page or filter by evidence label | Citable trial pages linked to the trial record and paper |
| Researchers and students | Download the dataset | Every condition-intervention pair with its surprise score |
| PMs and builders | Browse "most surprising this month" | Inspiration from unconventional hypotheses |

The site is not for patients looking for treatment options. Every page says so, and links to a clinician-facing resource instead.

## Scope for v1

v1 covers interventional studies on ClinicalTrials.gov that are either completed with posted results or a linked publication, or still running (recruiting, not yet recruiting, active, or enrolling by invitation).

- **Included:** studies with `studyType = INTERVENTIONAL`, `overallStatus = COMPLETED`, and either `hasResults = true` or at least one reference of type `RESULT` with a PubMed ID. References of type `BACKGROUND` or `DERIVED` do not count; they are often papers about other studies.
- **Running trials (added Dec 2026):** scored on the same scale and checked by the same gates, shown as "Still being tested" with the planned number of people and the date main results are expected. They are listed in their own section on each topic page, never mixed in with finished trials, and are rebuilt as normal finished trials once results are posted.
- **Excluded:** observational and expanded-access studies; trials that were terminated or withdrawn; trials with no results anywhere; trials where the only intervention is a standard drug for its usual condition (surprise below the floor).
- **Excluded, sensitive topics:** trials whose conditions map to self-harm or suicide, eating disorders, or pregnancy and childbirth MeSH areas, and trials whose eligible ages include children (`stdAges` contains `CHILD`). The exact MeSH tree numbers are listed on the methodology page. This is an exclusion in v1, not a "stricter rules" path.
- **Interventions:** all types (drug, device, behavioural, dietary supplement, procedure, other). The most surprising trials are often behavioural or "other".
- **Two different populations.** The surprise score's counts come from *all* registered interventional trials, whatever their status, because "how often has this been tried" includes trials that are running or never reported. Cards are only made from the eligible subset above.
- **Topic pages:** 26 topics, matched on whole-word keyword prefixes against each trial's condition, its condition category, who took part, and the part of the headline after "tested" (the start of a headline names the drug's usual use, which would file "An acne antibiotic tested for stroke" under skin). A topic gets a page once it has 8 trials. Every trial falls in at least one topic. Topics: memory and dementia; depression and mood; schizophrenia and psychosis; ADHD, OCD and autism; anxiety, stress and trauma; addiction and heavy drinking; pain; sleep; heart and circulation; lungs and breathing; infections and viruses; diabetes and weight; cancer; stroke, MS and other nerve diseases; gut and liver; skin, hair and wounds; eyes and ears; kidneys, bladder and prostate; endometriosis, periods and pelvic pain; sex, fertility and hormones; arthritis, lupus and immune diseases; blood disorders and clotting; bones, muscles and joints; surgery, anaesthesia and intensive care; teeth and mouth; allergies and eczema.
- **Size: 939 trials as of Dec 18, 2026** (the launch target was 300). The data spike found 37,883 trials that clear the seriousness floor and 17,023 that can be scored. The shortlist has grown in steps to 2,195 finished and 985 running trials, with extra picks aimed at thin topics; the writing sessions skip the ones that are not really surprising (2,241 skipped so far, with reasons logged). Later sessions keep adding batches.

## Data sources

Three free public sources cover v1. ClinicalTrials.gov is the backbone; PubMed and OpenAlex add what came after.

| Source | Role in pipeline | Access | Notes |
| --- | --- | --- | --- |
| [ClinicalTrials.gov API v2](https://clinicaltrials.gov/data-api/about-api) | Trial design, conditions, interventions, arms, eligibility, results, linked papers | REST API, JSON, no key needed; paged with `pageSize=1000` and `pageToken`. The full-registry pull should use the bulk JSON download rather than hundreds of paged calls | Can filter on HasResults, phase and status. Each record includes MeSH terms for conditions and interventions (derived section), which the surprise score depends on. A third-party analysis counted about 593,000 registered studies as of July 2026. Record `lastUpdatePostDate` drives incremental runs. |
| [PubMed E-utilities](https://www.ncbi.nlm.nih.gov/books/NBK25501/) | Abstracts of the papers linked to each trial | REST API; a free NCBI key raises the rate limit (3 → 10 requests a second). Fetch in batches of up to 200 IDs per `efetch` | Used only for linked papers, not open-ended search. Abstracts are the publishers' copyright: they are used only as input when writing cards and are **not** included in the open dataset or shown on the site. |
| [OpenAlex](https://developers.openalex.org/api-reference/authentication) | "What came next": later papers that cite the trial's paper | REST API with a free key ($1 of free usage a day; single-record lookups free), or a free bulk snapshot | API keys have been required since February 2026. Data is CC0. A citation count is not a replication count; the card says "cited by N later papers" and nothing more. Replication comes from the evidence label, which looks at other trials. |

**Dropped from ChatGPT's list for v1:** OpenFDA (adverse-event reports don't prove causation and add risk of misreading) and EBI (molecular data is too deep for this audience).

## The surprise score: how unusualness is measured

The surprise score (0–100) is computed from the registry itself, in plain code, not from an AI's opinion.

**Rarity of the pairing.** Each trial's intervention and condition are mapped to MeSH categories (for example *Music Therapy* and *Pain*). Across the whole registry, how often does this kind of intervention appear with this kind of condition, compared with what chance would predict? Pairs tested far less often than expected score high. This is pointwise mutual information (PMI).

```latex
\text{surprise} = 100 \cdot \text{pct}(-\text{PMI}_k)
```

`pct()` is the percentile rank among scored trials. `PMI_k` is PMI with add-k smoothing (below).

**Semantic distance is dropped for v1.** It needed a paid or local embedding model. Its job (catching pairs that look ordinary in MeSH but are odd in meaning, and dropping pairs that look odd but aren't) is done instead by the noise filters below and by the card-writing session, which skips shortlisted trials that are not really surprising.

**Definitions the pipeline needs** (all published on the methodology page):

- **Which pair a trial is scored on.** A trial can list several conditions and interventions. Comparator arms (placebo, sham, usual care, no intervention, active comparator) are dropped first, using the arm type, along with background treatments given in every arm. Every remaining (tested intervention, main condition) pair is scored, and the trial's score is the highest. The card names the pair that produced it.
- **MeSH level.** Pairs are counted at level 3 of the MeSH trees (chosen at the data spike). Drugs are grouped by what they are used for (the therapeutic-uses branch), not by chemical family.
- **Missing MeSH.** Behavioural and "other" interventions often have no derived MeSH term (the spike found 32% coverage for behavioural). In v1 these trials are not scored. Matching them to MeSH by name is a later improvement.
- **Small counts.** Raw PMI is unstable when counts are tiny: any pair seen once looks maximally surprising. Counts get add-k smoothing (k set at the spike, around 1), and a condition or intervention category needs at least 20 trials in the registry before its pairs are scored. Trials below that threshold are held back, not scored high.
- **Counting rule.** Each trial counts once per pair, however many arms test it.
- **Global, not per condition.** The score is computed once across the whole registry. Search results and question pages then rank by it within their own result set, so "most surprising for sleep" is just the top of the sleep list. This resolves the open question.
- **Scores move between releases.** Because the registry grows, a trial's score can change month to month. Each card shows the release it was scored in, and the dataset keeps a release column so citations stay reproducible.

**Noise filters.** The data spike found that about half of the raw top 50 were false surprises caused by how the registry fills in its records. Four filters run before ranking, both when counting pairs and when scoring:

1. **Not-a-treatment list.** Saline, diluents, vehicles, excipients, schedules and study-design terms never count as the tested intervention. Nor does routine care around surgery or chemo: anaesthetics, anaesthesia adjuvants, muscle relaxants, opioids and anti-sickness drugs (and drugs whose only uses are as sedatives).
2. **Main condition only.** The condition named in the trial's title counts; if the title names none, the first listed condition; if neither matches and only one condition is listed, that one. Otherwise the trial is not scored. Side conditions (a diabetes trial that also lists high blood pressure) are ignored.
3. **Devices stay devices.** A drug MeSH tag that matches only a device intervention (a drug-coated stent) is dropped.
4. **Tag must match the name.** A MeSH intervention tag counts only if it matches the name, other names or description of a tested intervention, since the registry attaches tags to the whole trial.

**A seriousness floor applies before scoring.** A trial is only ranked if it is randomized (`allocation = RANDOMIZED`) or controlled (has at least one comparator arm), and its *actual* enrolment (`enrollmentInfo.type = ACTUAL`, not anticipated) meets the threshold set at the data spike, around 30. This keeps "surprising" from meaning "sloppy".

**Every trial page explains its own score in one generated sentence,** built from counts rather than written by an LLM. Example: "Of 2,664 trials in the registry on neurologic manifestations, only 3 tested antirheumatic agents."

The thresholds, filters and formula are published on the methodology page.

## Evidence labels: how findings are described without medical claims

Each card gets one evidence label, worked out by code from the trial's structured data and from other trials testing the same pairing. An LLM never assigns the label.

| Label | Rule (computed) | What the page may say | Trials (Dec 18) |
| --- | --- | --- | --- |
| Single study, effect reported | One trial; a posted statistical analysis of the primary outcome has p < 0.05 | "One study reported a difference; not yet repeated", plus one sentence saying which way it went, using only the posted numbers (gate G9) | 54 |
| Single study, no effect found | One trial; a posted statistical analysis of the primary outcome has p ≥ 0.05 | "One study found no clear difference" | 137 |
| Unclear | Anything else, including every case listed below | Design, outcome names and the reason it is unclear | 388 |
| Still being tested | The trial is still running | What is being tested, the planned size, and when results are expected | 360 |
| *Repeated, consistent* (deferred) | 2+ independent completed trials of the same pairing each have a significant primary-outcome result in the same direction | "Several trials reported a similar result" | — |
| *Mixed* (deferred) | 2+ independent trials of the same pairing have readable results that disagree | "Trials disagree" | — |

The two multi-trial labels are not used yet: the trials we picked are, by design, rare pairings, so almost none has an independent second trial of the same pairing. They return once matching across the registry is built.

**Rules that make the labels computable:**

- **Primary outcome.** If a trial lists several primary outcomes, the label uses the first one listed, and the card names it. This stops a trial with five primary outcomes from being labeled on whichever one happened to be significant.
- **No p-value is not "no effect".** Results posted without a statistical analysis are **Unclear**, never "no effect found".
- **Direction.** Direction comes from the sign of the posted effect estimate against the comparator arm. If there is no estimate, the trial can't be compared with others and counts as Unclear for repetition purposes. A significant result that favours the comparator is still "reported a difference"; the card text must say which way it went, and G5 checks that.
- **Paper-only trials.** Trials with a linked paper but no posted results are labeled **Unclear** in v1, because the label uses structured results only. The data spike must measure what share of eligible trials this is; if it is large, extracting results from abstracts is a v2 candidate.
- **Non-inferiority and equivalence trials** (`nonInferiorityType` other than superiority) are **Unclear** in v1, because p < 0.05 means something different for them.
- **Same pairing** means the same MeSH descriptor at the finest level for both intervention and condition, not the scoring category. **Independent** means a different NCT ID *and* a different lead sponsor, and both trials must clear the seriousness floor.

**Every trial page also shows these facts directly:** number of participants (planned, for running trials), randomized (yes/no), blinding, phase, year completed or results expected, and links to the trial record and paper. Finished trials with posted results also show the main measure's numbers per group as bars, the posted p-value in plain words, how many people finished each group, how many had serious side effects, and the first few sentences of the researchers' own summary, with doses removed.

**Wording rules (enforced by a gate):** pages use "reported", "found" and "tested". They never use "works", "cures", "treats", "safe", "effective", "proven" or "recommended", and never show doses. The written fields also avoid result words ("improved", "reduced", "lower", "better", "worse", "similar" and others), so the text can never contradict the label. The dose rule applies to text copied from the source too: intervention names on ClinicalTrials.gov often include doses ("Melatonin 5 mg"), so dose patterns are stripped from displayed names.

## How search works

The visitor's question is matched against a database built ahead of time, inside their browser. Nothing is generated live, so every card they see has already passed the gates.

&#91;embedded content: search flow · offline build, in-browser match\]

1. **Clean the question.** Lowercase, drop question words and stop words ("what has been tried for"), keep the condition words.
2. **Expand with the synonym map** the pipeline builds: everyday words point at topics ("can't sleep" → sleep, "drinking" → addiction) and aliases ("weed" → cannabis, "heart attack" → myocardial infarction).
3. **Match.** Every word must match: a word prefix in the trial's text (headline, idea, who, how, measured, question, condition, intervention), an alias, or a topic it is an everyday name for. Filters (evidence label, topic, kind of treatment, trial size, year finished) narrow the set.
4. **Sort by surprise.** Matching every word keeps loosely related trials out, so surprise order is safe.
5. **No match:** show topic pages that fit the words instead of an empty result.

**As built:** a small custom script (`search.js`, 6 KB) over one prebuilt index (`index.json`, 839 KB, about 200 KB gzipped), loaded when the page opens. This is over the original 300 KB budget; at the current size search is still instant, and the chunked approach (Pagefind or splitting the index by topic) is the fix if the index grows much further. On the home page the search box and all filters sit at the top; the first six matches show there, and "See all" opens the search page with the same search and filters applied.

## Automated pipeline and quality gates

The pipeline runs offline and outputs a versioned dataset, a search index and the static site. No person reviews individual cards; anything that fails a gate is held back and logged. Every stage is plain code except P6, which runs as an AI writing session. Module status is kept in `pipeline/README.md`.

**Pipeline stages**

| ID | Stage | Requirement |
| --- | --- | --- |
| P0 | Snapshot | Save the raw registry pull and all API responses to storage under the run date. Every later stage reads from the snapshot, so a run can be re-run exactly. |
| P1 | Ingest | Pull all interventional trials from ClinicalTrials.gov API v2 (for counting) and mark the eligible subset (completed, with results or a `RESULT` paper). |
| P2 | Normalize | Map conditions and interventions to MeSH categories; drop comparator arms and background treatments; apply the four noise filters; group trials testing the same pairing. Apply the sensitive-topic exclusion. |
| P3 | Score | Compute smoothed rarity (PMI), apply the seriousness floor and minimum counts, and produce the surprise score (code). |
| P3a | Shortlist | Take the top scored trials not already carded (600 at first, extended in steps to 2,195 finished trials, plus picks aimed at thin topics; running trials have their own shortlist of 985), with at most 2 per pairing of categories, 2 per tested drug or therapy, and 12 per condition category, so one odd pairing can't fill the list. Write one short fact sheet per trial (title, tested intervention, main condition, design, size, year, primary outcome, computed label, links). |
| P4 | Label evidence | Assign the evidence label from structured results and related trials (code), using the rules above. |
| P5 | Follow-up | Look up linked papers on PubMed and count later citing work on OpenAlex. *Not built yet: pages link the PubMed papers the registry lists, and "what came next" is not shown.* |
| P6 | Write card | An AI writing session works through the shortlist in batches of 25. For each trial it either skips it (with a reason code: not really surprising, unclear what was tested, and so on) or writes the plain-language fields: hypothesis, who was tested, how, what was found. It may use only the fact sheet, the trial record and the linked abstract. Facts (numbers, label, links) are filled in by code, not written. Output goes to a cards file, which is kept with the session date and model. |
| P7 | Build topics | Assign every trial to topics by keyword and build a page for each topic with 8 or more trials (26 now). Each topic gets everyday phrasings ("can't sleep" maps to sleep) for the search index. |
| P8 | Gate | Run gates G1–G9. |
| P9 | Release guard | Compare with the previous release before publishing (see below). |
| P10 | Publish | Write the dataset (`trials.json` + `trials.csv`), the search index and the static site; deploy to Vercel. |

**Running it**

- **Incremental by default.** Written card text is kept under (NCT ID, record `lastUpdatePostDate`). A refresh only sends new shortlist entries, or trials whose record changed, to a writing session. Scores, labels and code checks are always recomputed in full.
- **Usage limits instead of a budget.** Card writing runs under an existing AI subscription's usage limits, so there is no spend. A session processes the shortlist in surprise order and stops when the batch or the limit is reached; the shortlist keeps its place, and the next session continues from there.
- **Where it runs.** Code stages run on a laptop or a scheduled CI job, and resume from the snapshot. Writing sessions are started by hand or as a scheduled task. No API keys are needed.
- **Retries and outages.** API calls retry with backoff. If any source fails after retries, the run stops and the previous release stays live.
- **Release guard (P9).** Publishing is blocked, the previous release stays live, and an alert is logged if: the eligible card count changes by more than 10% from the last release, or any gate's pass rate drops by more than 10 points. Nobody has to unblock it: the next run retries from a fresh pull, and if two runs in a row show the same change (within 2%), the change is treated as real and published automatically. These thresholds are tuned after the first three runs.
- **Rollback.** Every release is kept; going back to the previous one is a single redeploy.
- **Hotfix path.** A suppression list (a file of NCT IDs) can be edited at any time and triggers a site-only rebuild and deploy in minutes, without re-running the pipeline. A bad card must not stay up for a month.

**Quality gates**

| Gate | Checks | How |
| --- | --- | --- |
| G1 Schema | Card complete | JSON schema |
| G2 Grounding | Every number in the written text matches the source | Code: each number in the text must equal a structured field (participants, year, arm count) or appear word for word in the record or abstract |
| G3 Faithfulness | The text names the card's own intervention and condition, and adds no design details the record doesn't support | Code: the intervention and condition names (or MeSH synonyms) must appear; design words such as "placebo", "sham", "randomized", "blinded" are allowed only if the record has them |
| G4 Banned language | No "works", "cures", "treats", "proven", "recommended", or doses, in written text or in fields copied from the source | Word list plus pattern matching (dose patterns such as numbers followed by mg, mcg, g, IU, mL) |
| G5 Label consistency | Text doesn't contradict the computed evidence label | Code: the "what was found" field must use the label's own phrasing; "no effect" text on an effect card, or effect words ("improved", "reduced", "lower", "better") on an Unclear or no-effect card, fail |
| G6 Seriousness floor | Design and size thresholds met | Code |
| G7 Sensitive topics excluded | No card's conditions fall in the excluded MeSH areas, and no trial includes children | MeSH tree filter plus age field (code); a topic classifier on the card text as a second check |
| G8 Disclaimer | Disclaimer present on every rendered page, and no dose-like text anywhere on any page | Build-time check; the build refuses to write the site if either fails |
| G9 Direction | On "effect reported" trials, the sentence saying which way the difference went uses only numbers that appear in the record, exactly as posted ("17.40", not "17.4"), with no banned words or doses | Code |

Each run publishes a gate report (pass rate per gate, reasons for failure, how many shortlisted trials the writing session skipped and why, how many cards were hidden by reports). A card that fails a gate goes back to the next writing session once, then is dropped.

**Reports from readers.** *As built: the How it works page asks readers to note the trial ID and tell us; a trial is taken down by adding it to `suppress.txt` and rebuilding. The automatic flow below is planned, not built.* Every card has a "Report an issue" link that opens a pre-filled GitHub issue. A new report adds the card to the suppression list automatically and triggers the hotfix rebuild, so the card is hidden within the hour; hiding a good card costs little, showing a bad one could cost a lot. To stop abuse, automatic hiding is limited to 10 cards a day and 3 reports per reporter a day; reports past the daily cap queue and are applied on the following days in order. **Restoring is automatic too:** in the next writing session a hidden card is rewritten from scratch and must pass every gate; if it passes, it returns. A card reported again after returning stays hidden for good. GitHub needs an account, so a no-account option (a form that files the issue for the reader) is listed alongside it.

**Removed trials** keep their URL and show a short "Trial removed" page with the reason category, rather than a 404, so links from elsewhere don't break silently.

### What the code checks cover

There is no checker model and no audit model. Every gate is plain code, so it is free, gives the same answer every run, and can be unit-tested.

- **What they catch:** wrong or invented numbers, a card about the wrong intervention or condition, design details the trial didn't have, banned words and doses, and text that contradicts the computed evidence label. The label itself is always set by code.
- **What they can't catch:** wording that is accurate word by word but misleading as a whole, or a summary that leaves out something important. Reader reports are the only signal for these.
- **Gate tests:** the gates are unit-tested by planting known errors in copies of good cards (a changed number, a flipped direction, an added "works", a dose, an added "placebo"). Launch bar: every planted error type is caught.

The limit, stated plainly on the How it works page: the plain-language descriptions are drafted with AI and checked by automated rules, not edited line by line, so a subtle wording error can get through.

## Website requirements

| ID | Page | Must have |
| --- | --- | --- |
| W1 | Home | Headline "Surprising treatments, tested on people"; a large search box ("Ask what's been tried for…") with example searches; the full filter panel right below it, with the first matches shown inline; four floating "most surprising" trials; "Most unexpected" (top trials by surprise); "Browse by topic" (all topic tiles); "What each label means" (counts per label); a closing "Search every trial" panel |
| W2 | Search (explore) | "All 939 trials": matching trials ranked by surprise; filters by evidence label, topic, kind of treatment, trial size and year finished; topic suggestions when nothing matches |
| W3 | Topic page | One per topic: the topic name, a short intro with counts, finished trials ranked by surprise, then a "Still running" section |
| W4 | Trial page | Headline, evidence label, why it's surprising (the generated sentence), the question the trial asked, the researchers' own words, the idea, who took part, what they did, what they measured, what they found (or when results are expected), the numbers, dropouts and safety, key facts, sources, related trials |
| W5 | How it works | Sources, the surprise score, reading and picking, evidence labels, checks, limits, report a problem, data |
| W6 | Report / suggest | *As built:* "Report a problem" on the How it works page. *Planned:* pre-filled GitHub issues plus a no-account option |
| W7 | Every page | Banner: "For curiosity and education only. Not medical advice. Talk to a clinician before changing any treatment." |
| W8 | Removed trial | "Trial removed" page at the old URL (see pipeline) |
| W9 | Page not found | A "Page not found" page for any missing address, with links to search and topics; each one is counted as an error |

Each trial has a stable URL using its NCT ID (`/trial/NCT….html`). Topic and trial pages work without JavaScript; only search needs it.

**Voice and wording on the public site.** The site speaks as an organisation: "we read", "we picked", "we set aside". It never names any AI product, in visible text, hidden tags or the data downloads; a short, generic note says the plain-language descriptions are drafted with AI. Selections are "trials" or "trials we picked", never "cards". Headings are short headings, not sentences, and there are no small labels or numbered "01 —" kickers above them.

**Look.** Fonts: Inter Tight (headings, weight 600, tight letter-spacing) and Inter (body). Colour theme "Dusty Blue & Navy", chosen Dec 18, 2026: grey-blue page `#C9D4E0` with panels `#BCC9D7`, white cards with 14px corners and soft shadows, navy `#1B2B4B` for buttons, links, the highlighted heading phrase and the closing panel, and a gold detail (`#B39A55`, label text `#5A4920`). No gradients. Motion is slow (gently bobbing cards, scroll parallax, fade-in sections), respects reduced-motion settings, and parallax is off on narrow screens.


**Share images and file counts.** Open Graph images are generated for every question page and for the top cards by surprise; other cards use a shared template image. Generating one image per card could double the file count, and some static hosts cap files per deploy (Cloudflare Pages' free plan caps at 20,000). *As built:* no share images yet; the site is 974 files and is hosted on Vercel's free plan.

## Non-functional requirements and success metrics

**Non-functional requirements**

- **Cost:** zero. Static hosting on Vercel's free plan; no paid model API (card writing uses an existing subscription's usage limits); OpenAlex usage stays within the free daily allowance or uses the bulk snapshot.
- **Search speed:** results appear within 300 ms of typing on a mid-range phone. *As built:* a custom in-browser index plus a synonym map; the index is about 200 KB gzipped, over the 300 KB uncompressed budget, so chunking is the next step if it grows.
- **Page speed:** card and question pages load in under 2 seconds on a mid-range phone on 4G.
- **Reproducibility:** each release logs the registry pull date, snapshot location, thresholds and filters, and for each card the writing session's date and model. The cards file is kept with every release.
- **Refresh:** scores and labels whenever a new snapshot is pulled; new cards in batches of 25–50 per writing session; hotfix rebuilds for the suppression list at any time.
- **Accessibility:** WCAG 2.1 AA, checked with automated tools in CI on every release (axe or similar for markup, plus scripted keyboard-navigation tests). All text in the chosen colour theme meets AA contrast. *CI checks not set up yet.*
- **Privacy and analytics:** no cookies and no personal data. *Changed Dec 18, 2026:* our own cookieless analytics (no third party). The site sends page views, time on page, scroll depth, load time, links followed out, data downloads, errors and missing pages to a private Google Sheet through a Google Apps Script collector; a dashboard on the owner's Mac shows them by date (`analytics/`). No IP addresses are stored (the collector never sees them). A tab carries a random session ID in sessionStorage that ends when the tab closes; daily visitors are counted from a stored last-visit date, never an ID. **Search words and filters are recorded, but never with the session ID or anything else that links them to a visitor**, so a search can't be tied to one person's other activity. Visits are not recorded when the browser sends Global Privacy Control, or from bots. The How it works page says all of this. The earlier rule was that search text is never logged; it was relaxed because searches with no results are the best guide to which trials, topics and synonyms to add.
- **Security:** a strict Content Security Policy; no third-party scripts other than the analytics script.
- **Monitoring:** visitors' browser errors and missing pages (404) appear in the analytics dashboard. Alerts are sent when a run fails, the release guard blocks a release, or the site is down. They are for information; the system recovers on its own (previous release stays live, next run retries).
- **Openness:** code under MIT; data under CC0, attributing ClinicalTrials.gov. The dataset holds IDs, scores, labels and the generated card text, never PubMed abstracts.

**Success metrics at 90 days**

| Metric | Target | Why |
| --- | --- | --- |
| Published cards passing every gate | 100% | Nothing reaches the site without passing |
| Planted error types caught by the gate tests | All | Shows the gates work |
| Valid reader-reported errors per 100 cards | Under 2 | The only signal for wording errors; undercounts |
| Trials live | 300 at launch (939 by Dec 18) | Coverage |
| Held-out test questions with a relevant card in the top 5 | Over 80% | Shows the synonym map covers how people actually ask. The test set is 200 everyday questions, written before tuning and not used for tuning |
| Live searches that return at least one card | Over 80% | Same, in real use (measured without logging query text) |
| Topic pages live | About 15 (26 by Dec 18) | Coverage |
| Monthly visitors | Set after month 1 | Reach |

## Risks, medical safety and ethics

The biggest risk is a reader treating a surprising single study as a treatment to try. Most of the design choices above exist to prevent this.

| Risk | Impact | Mitigation |
| --- | --- | --- |
| Reader self-treats based on a card | Physical harm | No doses shown, including in source fields; banned-language gate; evidence label always visible; disclaimer on every page; "not repeated yet" stated plainly |
| Surprising becomes sensational | Misinformation and loss of trust | Ranking uses rarity, not clicks; the seriousness floor; neutral copy enforced by gates |
| Sensitive topics (self-harm, eating disorders, pregnancy, children) | Harm to vulnerable readers | v1 excludes trials whose conditions fall in these MeSH areas or that enrol children; G7 enforces it |
| Plain-language text misstates a result | Wrong claims spread | Numbers, names, design words and label wording checked by code (G2–G5); labels set by code, never written; reported cards hidden within the hour. Subtle wording errors can still get through, and the methodology page says so |
| Results posted on ClinicalTrials.gov differ from the published paper | Confusing or conflicting cards | Show both links; the label uses the registry's structured results only |
| Rare pairs with tiny counts, or registry tagging quirks, dominate the ranking | Top results are noise, not interesting science | Smoothing, minimum category counts, the four noise filters, a per-category cap on the shortlist, and the writing session skipping trials that aren't really surprising |
| Most trials end up "Unclear" (no posted analyses, paper-only) | Labels add little | Measured at the data spike; if the Unclear share is high, revisit before building the site |
| Search returns nothing for everyday phrasing | Poor experience | Synonym map from P7; "Did you mean" suggestions linking to question pages; held-out test set |
| "Report an issue" used to hide many cards | Site emptied by abuse | Automatic hiding capped at 10 cards a day and 3 reports per reporter; hidden cards return automatically only if a rewrite passes every gate |
| A pipeline run publishes a broken release | Many bad cards at once | Release guard blocks publishing on large changes; one-step rollback |
| AI usage limits run out mid-batch | Launch takes longer | Shortlist keeps its place; the next session continues; card text is written once and kept |
| OpenAlex costs exceed the free tier | Budget | Use the free bulk snapshot for citation counts |
| Source API changes or goes down | Run fails | Retries; run stops cleanly and the previous release stays live; snapshot makes reruns possible |
| Abstracts redistributed in the dataset | Copyright claim | Abstracts are input for card writing only; never in the dataset or on the site |
| Static host file limits | Deploy fails as the site grows | Share images only for topic pages and top trials; Vercel chosen (974 files now) |
| A running trial's status or dates change after the snapshot | Out-of-date "expected" dates | Each running trial shows the snapshot date and links to the current record; rebuilt with each new snapshot |

ClinicalTrials.gov, PubMed metadata and OpenAlex data are public. Trial records contain no participant-level data. The site collects no personal data from visitors and needs no cookies. Search words are logged without any link to a visitor (see Privacy and analytics).

## Milestones

Each phase ends with a gate; dates to be set after the engineering review.

1. **Data spike. Done Dec 10, 2026** (see the Data spike report). Eligible and floor counts, MeSH coverage, label shares, MeSH level 3 and k = 1 chosen. The top 50 was about half noise, which led to the noise filters.
2. **Scoring, filters and shortlist (P0–P5, P3a). Done, except P5 (OpenAlex follow-up).** *Exit: noise filters built and unit-tested; every scoreable trial has a surprise score and an evidence label; 600-trial shortlist with fact sheets; in the shortlist's top 50, no saline/vehicle/diluent interventions, no drug scored through a device, and every pair's condition is the trial's main one.*
3. **Cards and gates (P6–P9). Done: 939 trials, all passing G1–G9. The P9 release guard is not built.** *Exit: 300 cards written in AI writing sessions; every published card passes G1–G8; gate tests catch every planted error type; skip reasons logged for the rest of the shortlist.*
4. **Search and site (P10, W1–W8). Built; hosted on Vercel. Still to do: the held-out search test set, phone speed and accessibility checks, the automatic report flow.** *Exit: about 15 question pages; held-out test set passes at over 80%; search and page speed budgets met on a mid-range phone; accessibility pass done; hotfix path and rollback tested once.*
5. **Launch.**

## Open questions for engineering review

Answered in this revision (proposed; confirm at the data spike):

- [x] **Global or per-condition surprise score?** Global, then ranked within each result set (see the surprise score section).
- [x] **Search stack?** Planned as Pagefind; built as a small custom script over one index, which is simpler at the current size (see How search works).
- [x] **Site stack?** A Python script (`pipeline/tested/site.py`, standard library only) that renders plain HTML.
- [x] **Significance from structured results?** Partly: use posted statistical analyses only; anything without one is Unclear. The spike measures how many trials that leaves.

- [x] **How many trials qualify?** 79,863 eligible; 37,883 clear the seriousness floor; 17,023 can be scored (data spike).
- [x] **MeSH coverage for behavioural interventions?** 32%. Unmapped trials are not scored in v1.
- [x] **MeSH level and smoothing?** Level 3, k = 1.
- [x] **Which models write and check cards?** Cards are drafted in AI writing sessions. There is no checker or audit model; gates are code.

Still open:

- [ ] Dataset licence: CC0 (proposed, matching OpenAlex) or CC-BY?
- [ ] Where alerts go (email or a GitHub issue); they are informational only.
- [x] **Name?** The Untold Clinical Trials (Dec 18, 2026), tagline "Old drugs and everyday things, tested for new conditions".
- [x] **Static host?** Vercel, free plan. The built site is committed to the repository and served as is.
- [x] **Running trials?** In scope, as "Still being tested" (see Scope).

## Engineering review changes

What changed in this revision, and why:

1. **Surprise score made computable.** Added which pair a trial is scored on, comparator arms dropped, a fixed MeSH level, a fallback for missing MeSH, smoothing and minimum counts for small numbers, percentile normalization so the weights mean something, and a global scope. Without these, two engineers would build two different scores, and raw PMI would rank one-off noise highest.
2. **Evidence labels made computable.** Defined "significant" (posted analysis, p < 0.05, first primary outcome), "same pairing", "independent" and direction. Missing p-values now mean Unclear rather than "no effect". Paper-only and non-inferiority trials are Unclear in v1.
3. **Eligibility tied to real API fields,** including the reference type, so background papers don't make a trial eligible.
4. **Sensitive topics made consistent.** The old G7 said "stricter rules" and the risk table said "excluded". Now it is exclusion everywhere, with children defined by the age field.
5. **Pipeline operations added:** raw snapshot, incremental runs with an LLM cache, budget-cap behaviour, release guard, rollback, retries, secrets, and a hotfix path so a bad card doesn't stay up for a month.
6. **Report abuse handled.** Automatic hiding is now fast (hotfix rebuild) and capped, with automatic restore through a fresh rewrite and a no-account option.
7. **Accuracy is measured, not assumed, with no human in the loop.** An audit model from a third model family samples 10% of new cards each run, and injected-error tests measure how many errors each gate catches. Reader reports alone can't support the "under 2 per 100" target. *(Superseded by item 14.)*
8. **Search specified:** relevance threshold before surprise sorting, chunked index, size budget, and a held-out test set. Goal 1 ("under a second") and the NFR (300 ms) now agree.
9. **Privacy conflict fixed.** The search metric needed logging but the site promises no health data; search text is now never logged.
10. **Copyright:** PubMed abstracts kept out of the open dataset. **Citations ≠ replications:** OpenAlex now feeds a citation count only.
11. **Hosting limits:** share images limited, tombstone pages for removed cards, host chosen after the file count is known.
12. **Milestones** now have measurable exits, and the data spike answers the questions everything else depends on.
13. **No human verification anywhere (Dec 10 revision).** Removed hand-checked samples, maintainer restores and manual unblocking. The release guard, report handling and restores all resolve automatically.
14. **Zero-cost launch (Dec 13 revision).** Launch with 300 cards written in AI writing sessions instead of a paid model API. Removed the checker (judge) model, the audit model and semantic distance; G3 and G5 are now code checks, and the methodology page states what code can't catch. Added four noise filters and a 600-trial shortlist, from the data spike's finding that half the raw top 50 was noise. After the filters, 8,449 trials can be scored and about 60% of the shortlist's top 100 are real finds; the writing session drops the rest. Question pages cut from 50 to about 15 to match the card count.
15. **Matched to what was built (Dec 18 revision).** Renamed to The Untold Clinical Trials. 939 trials published (579 finished, 360 running) from 3,180 read. Running trials added as "Still being tested". Question pages became 26 topic pages, filed by condition and the aim of the trial rather than the drug's usual use. Gate G9 (direction sentence) added and G8 extended to doses. The two multi-trial labels deferred. Search built as a custom in-browser index with filters on the home page. Public wording set: "we", "trials we picked", no product names, a generic AI note, short headings. Colour theme "Dusty Blue & Navy". Hosting on Vercel. Private analytics (Google Sheet collector and local dashboard) with search words recorded unlinked. P5, P9, the automatic report flow, the search test set and CI checks are still to build.

## Sources

- [ClinicalTrials.gov API documentation](https://clinicaltrials.gov/data-api/about-api)
- [OpenAlex API authentication and free usage](https://developers.openalex.org/api-reference/authentication)
- [Medical device trials on ClinicalTrials.gov by the numbers (2026)](https://meddeviceguide.com/blog/medical-device-clinical-trials-clinicaltrials-gov-database-analysis-2026)
- [Our World in Data: clinical trials with results posted](https://ourworldindata.org/grapher/number-of-clinical-trials-with-results-posted)
