# Outreach playbook: channel + sequence

I chose to follow one clear guideline: never pitch, never send generic cold outreach (low reply rate), always bring a diagnosis.
The first message proves we looked at their launch, and it gives them data they do not have yet: a score, a date and a "why now".

## Channel

I pick the channel from where the person already speaks in public:
- **They signed the announcement:** a LinkedIn message (or a reply under their launch post), then an email.
- **Founder of a small company:** a short, factual email.
- **Engineer active on X or GitHub:** a reply to the launch on X, then a DM.
- **Open-source project:** GitHub Discussions or Discord, never an unsolicited issue.

The sender is a named Alpic person with technical credibility (Frédéric, CTO, or Nikolay, COO). Volume stays low: 10 to 12 messages a week (about 15 hot accounts a month, three touches each), each checked by hand.

## Sequence

Three touches over seven days, then I stop.
- **D0: diagnosis.** Congratulations on the dated launch, two or three numbers from the Alpic Scanner, one concrete fix. No ask.
- **D+3: extra value.** How they compare with two or three peers from the same Scanner sector, or the fix ready to paste.
- **D+7: offer.** Early access to Tracks: we replay their three key tasks on Claude, ChatGPT, Cursor and Codex every week and flag regressions.
- **In parallel:** an invitation to the next MCP Connect, in Paris or San Francisco.

Without a reply after D+7, I wait for a new signal (next launch, store listing, job post) before writing again.

## Real example: lead #1, Synup

**What I know:**
- On 11 Dec 2026, Synup's MCP server started returning interactive apps inside Claude, and Synup is under review for Claude's connector directory ([post](https://synup.com/blog/claude-interactive-connectors), signed by Sai Iyengar, VP Engineering).
- `com.synup/mcp` was listed in the registry on 1 Dec 2026. The endpoint `https://ai.synup.com/mcp` is live with OAuth, hosted on Vercel.
- The Alpic Scanner gives synup.com **66/100 (tier C)**: Discoverability 64%, Access 91%, **Usability 0%**, 4 points from tier B. The site doesn't link to its MCP server card or to its `llms.txt`, and declares no OpenAPI description or WebMCP tools ([report](https://scan.alpic.ai/scans/f61e2e1d-aef4-433c-957d-47fb84bcb46f)).

**D0, LinkedIn message to Sai:**

> Hi Sai, congrats on shipping interactive Synup apps inside Claude last week, rendering the AEO report as UI is a great call.
> I ran synup.com through our agent-readiness scanner: agents reach you fine (Access 91%) but score 0% on Usability, mostly because the site never points them to your new MCP server (no server card or llms.txt link). It's a quick fix, and you're only 4 points away from tier B.
> Full report here: [link]. Happy to share how peers in your category handle it.
> Frédéric, CTO @ Alpic

**D+3, email:** "synup.com vs. 3 peers on agent readiness", with a short comparison and the exact server-card JSON to paste.

**D+7, email:** "Since your Claude directory review is pending, we can replay your three key tasks (pull an AEO report, reply to a review, schedule a post) on Claude, ChatGPT, Cursor and Codex every week and alert you on regressions. Worth 20 minutes?"

## How I measure it

Targets for the first six weeks:

| Metric | Target |
|---|---|
| Hot accounts reviewed per month | 15 |
| Messages sent per week (all touches) | 10 to 12 |
| Reply rate (D0 to D+7) | ≥ 25% |
| Replies that turn into a call or Tracks early access | ≥ 1 in 3 |
| Signal precision (hot accounts confirmed by hand) | ≥ 70% (today 12 of the 14 reviewed hot accounts) |

Every week, I compare what got replies and what didn't, by signal type, segment and channel, and I re-weight the score with that data.

## Guardrails

- Only public, professional data (GDPR legitimate interest), with an opt-out line in every email.
- No unsolicited GitHub issues or pull requests.
- Every number in a message comes from the workflow or the Scanner, never from a guess.
