# Private analytics

The site sends visits to a Google Sheet in your Drive; a dashboard on your Mac
pulls them and shows them by date at http://localhost:8790.

```
visitor's browser ──(page views, searches, errors)──▶ Google Apps Script ──▶ your Google Sheet
                                                                                   │
your Mac: analytics/dashboard.py ◀──────────(reads with your private key)──────────┘
          keeps a copy in analytics/data/events.db and shows it by date
```

## What is recorded

| Data | Details |
| --- | --- |
| Page views | page, page type, where the visitor came from (site name only), `utm_source`, device type, screen width, browser, system, language, time zone |
| Sessions | a random ID in `sessionStorage`, which ends when the tab closes; page number within the session |
| Visitors | counted once a day per browser from a stored last-visit date, never an ID |
| Engagement | time on page, deepest scroll, page load time |
| Searches and filters | the words typed, filters chosen, how many results, which trial was opened from the results. **Never with the session ID**, so they can't be tied to a visitor |
| Clicks | links followed to other sites (ClinicalTrials.gov, PubMed), data downloads |
| Errors | script errors, files that failed to load, the search index failing, missing pages (404) |

Not recorded: IP addresses (Apps Script never sees them), cookies, anything from
browsers that send Global Privacy Control, bots, and local previews on localhost.
The site's How it works page explains this to visitors.

## One-time setup (about 10 minutes)

1. **Make your read key** (already done if `analytics/config.json` exists):

   ```bash
   python3 analytics/dashboard.py init
   ```

   This writes `analytics/collector.private.gs`: the collector with your key filled in.
   It and `config.json` stay on this Mac (they are in `.gitignore`). Don't share them.

2. **Create the sheet.** Go to https://sheets.new and name it, for example,
   "Untold Clinical Trials analytics".

3. **Add the collector.** In the sheet: **Extensions → Apps Script**. Delete what is in
   the editor, paste the whole of `analytics/collector.private.gs`, and save.

4. **Make the tabs.** In the Apps Script toolbar, choose the function `setup` and press
   **Run**. Google asks you to authorise the script to edit this spreadsheet: allow it
   (you may need "Advanced → Go to … (unsafe)", because it's your own unpublished script).
   The sheet now has `events`, `searches`, `errors` and a `daily` summary tab.

5. **Deploy it.** **Deploy → New deployment → Select type: Web app**.
   - Description: `collector`
   - Execute as: **Me**
   - Who has access: **Anyone** (visitors' browsers must be able to send to it; reading needs your key)

   Press **Deploy** and copy the **Web app URL** (it ends in `/exec`).

6. **Connect the site and the dashboard:**

   ```bash
   python3 analytics/dashboard.py set-endpoint "https://script.google.com/macros/s/…/exec"
   cd pipeline && python3 -m tested.site --snapshot 2026-12-10
   ```

   Then commit and push. Vercel redeploys and visits start arriving. The web app
   URL ends up in the public site and `pipeline/analytics-endpoint.txt`, which is
   fine: it only accepts new events, and reading needs the key.

## Daily use

```bash
python3 analytics/dashboard.py serve
```

Open http://localhost:8790 (or run the VS Code task **Analytics dashboard**). It pulls
new rows every couple of minutes while open; add `?refresh=1` to pull now. Choose
7 days, 30 days, 90 days or all time, or pick a single day in the date box (‹ › step a day back or forward). A single day is shown hour by hour. Tiles compare with the period or day before.

## Notes

- **Changing the collector:** edit it in Apps Script, then **Deploy → Manage deployments →
  Edit → Version: New version**. The URL stays the same.
- **Limits:** a free Google account allows about 20,000 collector calls a day. Each page
  view makes one or two calls, so about 10,000 page views a day.
- **Testing locally:** the tracker ignores localhost until you open any local page
  with `?test=on` at the end of the address (for example
  http://localhost:8000/?test=on). A yellow "Test mode" badge appears at the bottom left;
  click it (or use `?test=off`) to stop. Test visits are tagged: the dashboard leaves
  them out of your real numbers, and **Show my test visits instead** shows them on their own.
- **Starting over:** delete `analytics/data/` and the dashboard pulls everything again.
