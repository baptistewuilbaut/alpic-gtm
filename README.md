# Alpic GTM: intent-based outbound for agent readiness

> Every month, find the B2B SaaS and devtool companies that **just invested in how AI agents find and use them**, and reach the person who shipped it with a diagnosis, not a pitch.

Built for the Alpic GTM Engineer exercise, Part 1 (Baptiste Wuilbaut, 18 Dec 2026).

**What's in this repository**
- `out/final_leads.csv`: the **12 verified leads** (name, role, company, signal with link and date, why now, best channel).
- `OUTREACH.md`: the channel, the 3-touch sequence, a real first message for lead #1 and the success metrics.
- `DECISIONS.md`: how each filter was decided, tested by hand and corrected.
- `workflow.py`: the workflow (Python, standard library only).
- `out/`: the other outputs of the run (`hot_leads.csv`, `pipeline.csv`, `review.csv`, `funnel.json`, `validation.json`).
- `post_stats/`: a separate script behind the Part 2 figures (full registry, no traffic filter, random sample of 1,200 sites).

---

## 1. The signal

**A company publishes an MCP server under its own verified domain in the official MCP Registry this month, and confirms it with a dated public announcement** (its own site or a Show HN).

- **An action, not an opinion.** Listing under `com.company/...` costs engineering time and requires proving domain ownership. Talking about GEO, or even publishing an `llms.txt`, is only a statement of interest.
- **The right moment for Alpic.** Right after shipping, the team has no data on whether agents actually succeed with what they built: that's Agent Readiness (Scanner, Tracks), then MCP Cloud.
- **Free, public, real-time, scriptable** (registry API, `updated_since`).

Three launch events are read from each company's full registry history: `first_listing` (first server under its domain), `remote_launch` (local server goes hosted), `host_change` (endpoint moves to a new host).

## 2. Run it

```bash
python3 workflow.py --max-rank 200000      # full run (~2 min with cache, ~6 min first time)
python3 workflow.py --funnel-only           # cheap filters only, to calibrate thresholds
python3 workflow.py --validate twelvelabs.io,bitmovin.com   # back-test on known customers
export GITHUB_TOKEN=...                     # optional: 5,000 GitHub requests/h instead of 60
```

Python 3.9+, nothing to install. The registry pull and the Tranco list are cached in `data/` (not committed).

## 3. Funnel (run of 18 Dec 2026, 30-day window)

| Step | Left | What it removes |
|---|---|---|
| Official MCP Registry, last 30 days | 42,579 entries | |
| Own verified domain | 23,172 entries | Personal namespaces (`io.github.<user>/…`), platform subdomains, deleted/deprecated entries |
| Grouped by domain | 16,815 companies | Nothing: one row per company instead of one per server |
| Tranco top-200k | 546 | Hobby and low-traffic domains |
| Platform blocklist + Tranco top-500 excluded | 394 | Shared-platform subdomains, giants |
| Launch event this month | 267 | Routine updates |
| B2B or devtool | **127** (pipeline) | Consumer, agencies, MCP vendors, uncertain cases |
| Corroborated launch | 48 | No dated MCP page on their own site, no Show HN |
| Announcement date checked | **17 hot** | Stale pages, SEO listicles |
| Human review | **12 leads** | 11 of the 17 hot accounts + PlanetScale (added by hand). Of the other 6: 2 false positives, 1 launch with no identifiable owner, 3 not reviewed |

Enrichment for every account: MCP `initialize` handshake on the endpoint (open / OAuth / broken), hosting detected from response headers, `llms.txt` check, Show HN, announcement byline, GitHub top committer. The byline names the owner for 14 of the 17 hot accounts.

## 4. Heat score (0-100)

| Component | Points |
|---|---|
| Freshness of the event: ≤7 days / ≤14 / ≤30 | 25 / 18 / 10 |
| Dated announcement on own site | +15 |
| Show HN / Launch HN | +15 |
| Devtool / B2B SaaS | +15 / +10 |
| Remote endpoint live, or broken (pain) | +10 |
| Local-only server (needs hosting) | +5 |
| `remote_launch` or `host_change` (production move) | +5 |
| Generic hosting without MCP analytics (Vercel, Fly, Render...) | +8 |
| No `llms.txt` | +7 |
| Several servers shipped at once | +5 |
| Named person found | +10 |

The weights are informed guesses: they should be re-weighted from real reply rates (see `OUTREACH.md`).

## 5. Back-test on Alpic's public customers

I ran the qualification steps on 5 public Alpic customers:
- **TwelveLabs** (devtool): passes, and is listed in the registry under its own domain.
- **Bitmovin** (devtool), **Kiwi.com** (B2B) and **Touchstream** (devtool): pass, but are not in the registry.
- **Facile.it**: does not pass, correctly, since it is a consumer comparison site and this workflow targets B2B.

The 4 B2B customers pass qualification, but **only 1 in 5 is in the registry**: the trigger would have caught only TwelveLabs. The traffic filter was not part of this test.
**High precision, low recall**: the next build is secondary signals.

## 6. Automatic vs. manual

**Automatic (the script):** the registry pull, the filters, each company's history, the classification, the endpoint and hosting checks, `llms.txt`, Show HN, the announcement byline, the GitHub committer, the score and the "why now" sentence.

**Manual (about 30 minutes a week):** reading each hot announcement to confirm it is a real launch, checking the person's role on LinkedIn, running the Alpic Scanner on the domain and writing the first message.

## 7. Limits and next steps

- **Recall:** many companies never list in the registry (4 of 5 customers in the back-test).
- **Corroboration needs machine-readable dates:** PlanetScale's changelog has none and was re-added by hand.
- **The classification is coarse:** human review stays mandatory before any outreach.
- **Public, professional data only:** GDPR legitimate interest, low volume, opt-out.

**Next:** run daily (cron / n8n), push hot accounts to the CRM with a Slack alert, add secondary signals (new `llms.txt`, MCP job posts, ChatGPT/Claude directory listings, founder posts about agent traffic), call the Scanner programmatically, re-weight the score from replies.
