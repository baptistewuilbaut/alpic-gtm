# Decision log: how this workflow was built

Every filter started as a hypothesis. 
Manual checks broke several of them, and each fix made the list sharper.

## The funnel (Dec 2026 run)

| Step | Left | What it removes |
| --- | --- | --- |
| Official MCP Registry, last 30 days | 42,579 entries |  |
| Own verified domain | 23,172 entries | Personal namespaces (`io.github.<user>/…`, `io.gitlab.…`) platform subdomains (`dev.workers.…`, `app.vercel.…`) deleted (1,024) and deprecated (461) entries |
| Grouped by domain  | 16,815 "companies" | Nothing: one row per company instead of one per entry (e.g. SnapLogic's EU and US servers) |
| Tranco top-200k | 546 | Hobby and low-traffic domains |
| Platform blocklist + Tranco top-500 excluded | 394 | Shared-platform subdomains, giants |
| Dated event this month | 267 | Routine updates (no `first_listing`, `remote_launch` or `host_change`) |
| B2B or devtool | 127 | Consumer, agencies, MCP vendors, uncertain cases |
| Corroborated launch | 48 | No dated MCP page on their own site, no Show HNd |
| Announcement date checked | **17 hot** | Stale pages, SEO listicles |
| Human review | **12 leads** | 11 of the 17 hot accounts + PlanetScale (added by hand). Of the other 6: 2 false positives, 1 launch with no identifiable owner, 3 not reviewed |

## 1. The framing : what counts as a signal

**Question 1 : What is Alpic Selling now ?** 

By looking at the website, I found two main products : 

- **Agent readiness** : Scanner, Tracks in early access
- **Agent interface** : Skybridge, Build Studio and MCP Cloud

I thought that the wording “how agents find, use and talk about” mostly referred to Agent readiness. 

⇒ I focused leads on **Tracks/Scanner first**, hosting second, and kept ChatGPT apps for the growth plan.

**Question 2 : Which signal predicts need ?** 

First, I thought of companies talking about AI/GEO, llms.txt, job posts and MCP launch
But I realized that publishing an MCP server under a verified domain costs engineering time and proves ownership ⇒ this is the signal I kept.  

**Question 3 : How many leads ?** 

10 hottest were requested. 
I did not want 1,000 accounts, because they wouldn’t be the hottest 
I did not want 10 accounts either, because I wanted some margin

⇒ I targeted 30-50 qualified accounts, and the top 10-15 are to be contacted. 
I used strict filters to reduce the numer of accounts, and then I ranked the prospects based on their score.

## 2. Some mistakes that made me narrow the scope

**Lesson 1 : Not every registry company is worth checking**

At first, there were 16,815 companies : checking each site for a dated announcement and an owner would take hours 

⇒ I chose a traffic filter : domain in the Tranco top-200k, which reduced the number to 546. 
⇒ I mainly focused on mid-size B2B companies. 

**Lesson 2 : A Tranco rank doesn’t reflect the company's own audience**

At the top of this list of 546 companies were Microsoft, `*.chatgpt.site`, `*.up.railway.app`. 
Subdomains inherited their platform’s rank : giants have in-house teams. 

⇒ I added a shared-platform blocklist and I excluded the Tranco top-500. 
This helped reduce the number from 546 to 394

**Lesson 3: A company already in the registry can still be launching something new**

A spot-check found a company whose local server went remote this month, excluded by "first server" logic.

⇒ I chose to read each domain’s full registry history and tag three events : 

- `first_listing` (new on MCP)
- `remote_launch` (local → hosted)
- `host_change` (new host)

Keeping only companies with one of these three events this month reduced the number from 394 to 267. 
Then, the B2B/devtool filter reduced it to 127

**Lesson 4: A first registry listing doesn't mean a recent launch**

I asked Claude to check the top accounts and it found that Descope or Snowplow had launched their MCP servers months ago, and that PlanetScale had only moved its server to its own domain.

⇒ I renamed the signal `first_listing` instead of `new_launch`, and required a dated MCP page on the company's own site.

This reduced the number from 127 to 48.

**Lesson 5: A page's last edit isn't its publication date**

Spot-checking the 48 with Claude, I realized most were old announcements that had just been edited : Elastic Email (Oct 2025) or Kapwing (Sep 2026). Others were SEO articles.

⇒ I had Claude Code add a step that reads each page's real publication date and filters out SEO articles.

This reduced the number from 48 to 17.

**Lesson 6: A suspicious number isn't always a wrong number**

83% of the companies seemed to have an `llms.txt`, which looked too high: some sites answer every URL.

⇒ I tightened the check to the spec : the file must start with a `#` title. The rate stayed high (106/127, and 16/17 hot accounts).

⇒ The rate is real for this population, so an `llms.txt` doesn't set these leads apart. It only carries a small weight in the score.

## 3. Execution

**Question 1 : Who to contact ?** 

GitHub top committer gave a name for 8 out of the 17 accounts found, and it was rarely the decision-maker. 

⇒ I understood the announcement’s byline is the best owner. I extracted it automatically, and 14 out of the 17 were named. 
I checked these people’s LinkedIn profiles by hand for the final list. 

⇒ I understood the announcement’s byline is the best owner. I extracted it automatically, and 14 out of the 17 were named. 
I checked these people’s LinkedIn profiles by hand for the final list. 

**Question 2 : What goes in the first message ?** 

A cold pitch will be ignored ⇒ I prefer to show a clear diagnosis. 
⇒ Synup through the Alpic Scanner: 66/100, Usability 0%

Therefore, every D0 message carries the prospect’s own Scanner result : prospecting doubles as a product demo, which will probably increase the answer rate.