#!/usr/bin/env python3
"""
Alpic GTM - intent-based outbound workflow ("agent readiness" leads).

Signal: a B2B SaaS / devtool company published its FIRST MCP server under its own
verified domain in the official MCP Registry during the last N days (default 30).
That is the moment the team needs to know whether agents can actually use it
(Alpic Agent readiness / Tracks), and how to run it in production (Alpic MCP Cloud).

Pipeline
  1. collect   - pull every registry entry updated in the window (official API)
  2. filter    - company domain namespace, not a mass publisher, first launch in window
  3. classify  - B2B SaaS / devtool vs. consumer / agency / MCP vendor (website keywords)
  4. enrich    - endpoint health + hosting, llms.txt, Hacker News announcement, GitHub builders
  5. score     - heat score 0-100 + "why now" sentence
  6. export    - out/leads.csv, out/leads.md, out/funnel.json, out/review.csv

Standard library only. Usage:  python3 workflow.py  [--days 30] [--max-servers 10]
Optional: export GITHUB_TOKEN=... to raise the GitHub rate limit (60 -> 5000 req/h).
"""
import argparse
import csv
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import io
import zipfile
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

REGISTRY = "https://registry.modelcontextprotocol.io/v0.1/servers"
HN_SEARCH = "https://hn.algolia.com/api/v1/search_by_date"
GITHUB = "https://api.github.com"
TRANCO = "https://tranco-list.eu/top-1m.csv.zip"  # research-grade top-1M domain ranking
UA = "alpic-gtm-workflow/1.0 (+https://github.com)"
OFFICIAL_META = "io.modelcontextprotocol.registry/official"

# Namespaces that are not a company domain
NON_COMPANY_PREFIXES = ("io.github.", "io.gitlab.", "com.github.", "dev.workers.", "app.vercel.")
# Hosting fingerprints found in remote URLs
GENERIC_HOSTS = {
    "workers.dev": "Cloudflare Workers", "vercel.app": "Vercel", "netlify.app": "Netlify",
    "railway.app": "Railway", "onrender.com": "Render", "fly.dev": "Fly.io",
    "herokuapp.com": "Heroku", "run.app": "Google Cloud Run", "azurewebsites.net": "Azure",
    "amazonaws.com": "AWS", "deno.dev": "Deno Deploy", "smithery.ai": "Smithery",
    "run.tools": "Smithery", "modal.run": "Modal", "supabase.co": "Supabase",
}
ALPIC_HOSTS = ("alpic.live", "alpic.ai", "alpic.cloud")
# Platforms whose subdomains belong to individual users, not to the platform itself
SHARED_PLATFORMS = {
    "chatgpt.site", "railway.app", "pages.dev", "netlify.app", "vercel.app", "workers.dev",
    "onrender.com", "herokuapp.com", "fly.dev", "deno.dev", "github.io", "gitlab.io", "web.app",
    "firebaseapp.com", "replit.app", "repl.co", "lovable.app", "floot.app", "dpdns.org", "bot.cd",
    "us.kg", "eu.org", "is-a.dev", "glitch.me", "ngrok.app", "ngrok.io", "modal.run", "run.app",
    "azurewebsites.net", "amazonaws.com", "cloudfront.net", "supabase.co", "framer.website",
    "webflow.io", "wixsite.com", "squarespace.com", "notion.site", "bubbleapps.io", "carrd.co",
    "hf.space", "streamlit.app", "smithery.ai", "blogspot.com", "wordpress.com", "substack.com",
}
SECOND_LEVEL = {"co", "com", "org", "net", "ac", "gov", "edu", "or", "ne"}  # already on Alpic -> not a prospect

# Keyword families used to classify the company from its registry description + homepage
DEVTOOL_KW = [
    "api", "sdk", "developer", "developers", "devops", "infrastructure", "database", "observability",
    "monitoring", "logging", "deploy", "deployment", "ci/cd", "cloud", "kubernetes", "serverless",
    "open source", "open-source", "cli", "webhook", "testing", "debug", "code", "git", "backend",
    "data pipeline", "etl", "vector", "llm", "authentication", "auth", "feature flag", "edge",
]
B2B_KW = [
    "saas", "b2b", "enterprise", "teams", "workflow", "automation", "platform", "crm", "erp",
    "compliance", "analytics", "security", "customers", "sales", "marketing", "hr", "finance",
    "invoice", "billing", "support", "ticket", "project management", "document", "integration",
    "product data", "procurement", "revenue", "business",
]
CONSUMER_KW = ["casino", "betting", "dating", "horoscope", "recipe", "game", "gaming", "anime",
               "lottery", "porn", "nsfw", "crypto airdrop", "defi", "memecoin", "prediction markets"]
AGENCY_KW = ["agency", "consultancy", "consulting firm", "we build mcp", "mcp development services",
             "custom mcp server development"]
MCP_VENDOR_KW = ["mcp hosting", "mcp gateway", "host mcp", "mcp registry", "mcp marketplace",
                 "mcp server hosting", "deploy mcp servers"]


# --------------------------------------------------------------------------- helpers
def http(url, method="GET", data=None, headers=None, timeout=15, retries=2):
    """Return (status, text). status 0 = network error/timeout."""
    h = {"User-Agent": UA, "Accept": "application/json, text/html;q=0.9, */*;q=0.8"}
    h.update(headers or {})
    body = json.dumps(data).encode() if isinstance(data, (dict, list)) else data
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(url, data=body, headers=h, method=method)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.status, r.read(400_000).decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            if e.code in (429, 502, 503) and attempt < retries:
                time.sleep(2 * (attempt + 1))
                continue
            try:
                txt = e.read(20_000).decode("utf-8", "replace")
            except Exception:
                txt = ""
            return e.code, txt
        except Exception:
            if attempt < retries:
                time.sleep(1)
                continue
            return 0, ""
    return 0, ""


def get_json(url, headers=None):
    status, txt = http(url, headers=headers)
    if status != 200:
        return None
    try:
        return json.loads(txt)
    except ValueError:
        return None


def parse_dt(s):
    if not s:
        return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None


def log(msg):
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)


# --------------------------------------------------------------------------- 1. collect
def flatten(item):
    """Normalise one registry item into a flat dict."""
    s = item.get("server", item)
    meta = (item.get("_meta") or {}).get(OFFICIAL_META) or (s.get("_meta") or {}).get(OFFICIAL_META) or {}
    repo = s.get("repository") or {}
    return {
        "name": s.get("name", ""),
        "title": s.get("title") or "",
        "description": s.get("description") or "",
        "version": s.get("version") or "",
        "website": s.get("websiteUrl") or "",
        "repo": repo.get("url") or "",
        "remotes": [r.get("url") for r in (s.get("remotes") or []) if r.get("url")],
        "packages": [f"{p.get('registryType') or p.get('registry_type')}:{p.get('identifier') or p.get('name')}"
                     for p in (s.get("packages") or [])],
        "published_at": meta.get("publishedAt") or "",
        "updated_at": meta.get("updatedAt") or "",
        "status": meta.get("status") or "",
    }


def registry_pages(params):
    cursor = None
    while True:
        q = dict(params, limit=100)
        if cursor:
            q["cursor"] = cursor
        data = get_json(f"{REGISTRY}?{urllib.parse.urlencode(q)}")
        if not data:
            return
        for item in data.get("servers", []):
            yield flatten(item)
        cursor = (data.get("metadata") or {}).get("nextCursor")
        if not cursor:
            return


def collect(since, cache):
    if os.path.exists(cache) and time.time() - os.path.getmtime(cache) < 6 * 3600:
        log(f"Using cached registry pull {cache}")
        return json.load(open(cache))
    log("Pulling MCP Registry entries updated since " + since.date().isoformat())
    rows = []
    for i, row in enumerate(registry_pages({"updated_since": since.strftime("%Y-%m-%dT%H:%M:%SZ"),
                                             "version": "latest"})):
        rows.append(row)
        if i and i % 2000 == 0:
            log(f"  {i} entries...")
    json.dump(rows, open(cache, "w"))
    log(f"  {len(rows)} entries collected")
    return rows


# --------------------------------------------------------------------------- 2. filter
def namespace_of(name):
    return name.split("/", 1)[0].lower()


def domain_of(ns):
    return ".".join(reversed(ns.split(".")))


def is_company_ns(ns):
    return "." in ns and not ns.startswith(NON_COMPANY_PREFIXES)


def host(url):
    return (urllib.parse.urlparse(url).hostname or "").lower()


def history_signal(ns, since):
    """Read the namespace's full version history and decide which launch event (if any)
    happened inside the window:
      first_listing - the company listed its first server under its verified domain in the window
      remote_launch - it already had a (local) server, but its first remote endpoint
                      was published in the window (e.g. Fivetran, 1 Dec 2026)
      host_change   - it already had a remote endpoint, and a version published in the
                      window moved it to a different host
    Returns (signal_type or None, signal_datetime, first_published)."""
    hist = []
    for row in registry_pages({"search": ns + "/"}):
        d = parse_dt(row["published_at"])
        if namespace_of(row["name"]) == ns and d:
            hist.append((d, row))
    if not hist:
        return None, None, None
    hist.sort(key=lambda x: x[0])
    first = hist[0][0]
    if first >= since:
        return "first_listing", first, first
    remote_dates = [d for d, r in hist if r["remotes"]]
    if remote_dates and min(remote_dates) >= since:
        return "remote_launch", min(remote_dates), first
    old_hosts = {host(u) for d, r in hist if d < since for u in r["remotes"]}
    for d, r in hist:
        new_hosts = {host(u) for u in r["remotes"]}
        if d >= since and old_hosts and new_hosts and not (new_hosts & old_hosts):
            return "host_change", d, first
    return None, None, first


def load_tranco(cache="data/tranco_top1m.csv"):
    """domain -> rank. Used as a cheap 'real company with real traffic' filter."""
    if not os.path.exists(cache):
        log("Downloading Tranco top-1M list...")
        req = urllib.request.Request(TRANCO, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=120) as r:
            z = zipfile.ZipFile(io.BytesIO(r.read()))
        open(cache, "wb").write(z.read(z.namelist()[0]))
    ranks = {}
    for line in open(cache):
        rank, dom = line.strip().split(",", 1)
        ranks[dom.lower()] = int(rank)
    return ranks


def registered_domain(domain):
    parts = domain.split(".")
    n = 3 if len(parts) >= 3 and parts[-2] in SECOND_LEVEL and len(parts[-1]) == 2 else 2
    return ".".join(parts[-n:])


def on_shared_platform(domain):
    return any(domain == p or domain.endswith("." + p) for p in SHARED_PLATFORMS)


def tranco_rank(domain, ranks):
    """Rank of the company's registered domain. Subdomains of shared hosting platforms
    (x.up.railway.app, x.chatgpt.site...) never inherit the platform's rank."""
    if on_shared_platform(domain):
        return None
    reg = registered_domain(domain)
    if domain != reg and domain.count(".") > reg.count(".") + 1:
        return None  # deep subdomains are user spaces, not companies
    return ranks.get(domain) or ranks.get(reg)


# --------------------------------------------------------------------------- 3. classify
def homepage(domain):
    for url in (f"https://{domain}", f"https://www.{domain}"):
        status, html = http(url, headers={"Accept": "text/html"}, timeout=12, retries=0)
        if status == 200 and html:
            title = re.search(r"<title[^>]*>(.*?)</title>", html, re.S | re.I)
            desc = re.search(r'<meta[^>]+name=["\']description["\'][^>]+content=["\'](.*?)["\']', html, re.S | re.I) \
                or re.search(r'<meta[^>]+content=["\'](.*?)["\'][^>]+name=["\']description["\']', html, re.S | re.I)
            text = re.sub(r"<script.*?</script>|<style.*?</style>", " ", html, flags=re.S | re.I)
            text = re.sub(r"<[^>]+>", " ", text)
            return {
                "title": re.sub(r"\s+", " ", title.group(1)).strip()[:120] if title else "",
                "meta": re.sub(r"\s+", " ", desc.group(1)).strip()[:300] if desc else "",
                "text": re.sub(r"\s+", " ", text).lower()[:20000],
            }
    return {"title": "", "meta": "", "text": ""}


def count_kw(text, kws):
    return sum(1 for k in kws if re.search(r"(?<![a-z])" + re.escape(k) + r"(?![a-z])", text))


def classify(text):
    if count_kw(text, MCP_VENDOR_KW) >= 1:
        return "mcp_vendor"
    if count_kw(text, AGENCY_KW) >= 1:
        return "agency"
    if count_kw(text, CONSUMER_KW) >= 2:
        return "consumer"
    dev, b2b = count_kw(text, DEVTOOL_KW), count_kw(text, B2B_KW)
    if dev >= 4:
        return "devtool"
    if b2b >= 3 or (b2b >= 2 and dev >= 2):
        return "b2b_saas"
    return "unclear"


# --------------------------------------------------------------------------- 4. enrich
def endpoint_check(url):
    """MCP initialize handshake. Returns (state, hosting)."""
    host = urllib.parse.urlparse(url).hostname or ""
    hosting = next((v for k, v in GENERIC_HOSTS.items() if host.endswith(k)), None)
    if any(host.endswith(h) for h in ALPIC_HOSTS):
        hosting = "Alpic"
    payload = {"jsonrpc": "2.0", "id": 1, "method": "initialize",
               "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                          "clientInfo": {"name": "alpic-gtm-check", "version": "1.0"}}}
    status, hdrs = post_headers(url, payload)
    if not hosting:
        hosting = fingerprint(hdrs)
    if status == 200:
        state = "open"
    elif status in (401, 403):
        state = "oauth"
    elif status in (0,) or status >= 500 or status == 404:
        state = "broken"
    else:
        state = f"http_{status}"
    return state, hosting or "own domain / other"


HEADER_FINGERPRINTS = [  # (header name, substring in value or "", provider)
    ("x-vercel-id", "", "Vercel"), ("fly-request-id", "", "Fly.io"), ("x-railway-request-id", "", "Railway"),
    ("server", "railway", "Railway"), ("x-render-origin-server", "", "Render"), ("x-azure-ref", "", "Azure"),
    ("server", "google frontend", "Google Cloud"), ("x-cloud-trace-context", "", "Google Cloud"),
    ("x-amzn-requestid", "", "AWS"), ("x-amz-apigw-id", "", "AWS"), ("server", "awselb", "AWS"),
    ("x-netlify-request-id", "", "Netlify"), ("server", "netlify", "Netlify"), ("server", "heroku", "Heroku"),
    ("cf-ray", "", "Cloudflare (edge)"),
]


def post_headers(url, payload):
    """POST an MCP initialize request; return (status, lower-cased response headers)."""
    req = urllib.request.Request(url, data=json.dumps(payload).encode(), method="POST", headers={
        "User-Agent": UA, "Content-Type": "application/json", "Accept": "application/json, text/event-stream"})
    try:
        with urllib.request.urlopen(req, timeout=12) as r:
            return r.status, {k.lower(): v.lower() for k, v in r.headers.items()}
    except urllib.error.HTTPError as e:
        return e.code, {k.lower(): v.lower() for k, v in (e.headers or {}).items()}
    except Exception:
        return 0, {}


def fingerprint(hdrs):
    for name, needle, provider in HEADER_FINGERPRINTS:
        if name in hdrs and needle in hdrs[name]:
            return provider
    return None


def has_llms_txt(domain):
    for url in (f"https://{domain}/llms.txt", f"https://www.{domain}/llms.txt"):
        status, txt = http(url, headers={"Accept": "text/plain"}, timeout=10, retries=0)
        first = next((l.strip() for l in txt.splitlines() if l.strip()), "") if status == 200 and txt else ""
        if first.startswith("#") and "<html" not in txt[:1000].lower():  # spec: starts with "# Title"
            return True
    return False


def hn_announcement(brand, domain, since):
    q = urllib.parse.urlencode({"query": f"{brand} MCP", "tags": "story",
                                "numericFilters": f"created_at_i>{int(since.timestamp())}",
                                "hitsPerPage": 20})
    data = get_json(f"{HN_SEARCH}?{q}") or {}
    for h in data.get("hits", []):
        title = (h.get("title") or "").lower()
        url_host = host(h.get("url") or "")
        own_url = url_host == domain or url_host.endswith("." + domain)
        launch_title = title.startswith(("show hn", "launch hn")) and re.search(
            r"(?<![a-z])" + re.escape(brand.lower()) + r"(?![a-z])", title)
        if ("mcp" in title or "mcp" in (h.get("url") or "").lower()) and (own_url or (launch_title and len(brand) >= 4)):
            return {"hn_title": h.get("title", ""),
                    "hn_link": f"https://news.ycombinator.com/item?id={h.get('objectID')}",
                    "hn_date": (h.get("created_at") or "")[:10], "hn_author": h.get("author", "")}
    return {}


def sitemap_mcp_pages(domain, since, max_maps=8):
    """Corroborate the registry event with the company's own site: pages whose URL mentions
    MCP / agents and whose sitemap <lastmod> falls in the window (blog post, changelog, docs).
    Returns the most recent (url, date) or None."""
    candidates = []
    status, robots = http(f"https://{domain}/robots.txt", headers={"Accept": "text/plain"}, timeout=10, retries=0)
    if status == 200:
        candidates += re.findall(r"(?im)^\s*sitemap:\s*(\S+)", robots)
    candidates += [f"https://{domain}/sitemap.xml", f"https://www.{domain}/sitemap.xml"]
    seen, hits, queue = set(), [], list(dict.fromkeys(candidates))
    while queue and len(seen) < max_maps:
        url = queue.pop(0)
        if url in seen:
            continue
        seen.add(url)
        status, xml = http(url, headers={"Accept": "application/xml"}, timeout=12, retries=0)
        if status != 200 or "<" not in xml[:200]:
            continue
        if "<sitemapindex" in xml[:2000]:
            subs = re.findall(r"<loc>\s*(.*?)\s*</loc>", xml)
            # visit the sub-sitemaps most likely to hold announcements first
            subs.sort(key=lambda u: 0 if re.search(r"blog|changelog|news|docs|post|release", u) else 1)
            queue = subs[:max_maps] + queue
            continue
        for block in re.findall(r"<url>(.*?)</url>", xml, re.S):
            loc = re.search(r"<loc>\s*(.*?)\s*</loc>", block)
            mod = re.search(r"<lastmod>\s*(.*?)\s*</lastmod>", block)
            if not loc or not mod:
                continue
            u = loc.group(1)
            ul = u.lower()
            about_mcp = re.search(r"(?<![a-z])mcp(?![a-z])|model-context-protocol|chatgpt-app", ul) or (
                "connector" in ul and re.search(r"chatgpt|claude", ul))
            # SEO content ABOUT MCP is not proof the company shipped something
            seo = re.search(r"best-|alternatives|competitors|glossary|what-is|/jobs?/|vs-|top-\d|-list", ul)
            if about_mcp and not seo:
                d = parse_dt(mod.group(1) if "T" in mod.group(1) else mod.group(1)[:10] + "T00:00:00+00:00")
                if d and d.tzinfo is None:
                    d = d.replace(tzinfo=timezone.utc)
                if d and d >= since:
                    hits.append((d, u))
    if not hits:
        return None
    # sitemap <lastmod> = last MODIFICATION. Open the page and read its real PUBLICATION date
    # (schema.org datePublished / article:published_time). A page first published before the
    # window is an old announcement that was merely edited -> not a "why now".
    hits.sort(key=lambda x: (0 if re.search(r"blog|changelog|news|release|announc", x[1]) else 1, -x[0].timestamp()))
    for lastmod, url in hits[:4]:
        pub = published_date(url)
        if pub is None:
            # no publication metadata (docs pages): keep only dated changelog URLs
            m = re.search(r"(20\d\d)[-/](\d\d)[-/](\d\d)", url)
            pub = parse_dt(f"{m.group(1)}-{m.group(2)}-{m.group(3)}T00:00:00+00:00") if m else None
        if pub and pub >= since:
            return url, pub.date().isoformat()
    return None


PAGE_AUTHORS = {}  # url -> byline found on the announcement page


def page_author(html):
    """Byline of an announcement page (schema.org author, meta author, or rel=author)."""
    for pat in (r'"author"\s*:\s*\{[^{}]*?"name"\s*:\s*"([^"]{3,60})"',
                r'"author"\s*:\s*\[\s*\{[^{}]*?"name"\s*:\s*"([^"]{3,60})"',
                r'<meta[^>]+name=["\']author["\'][^>]+content=["\']([^"\']{3,60})["\']',
                r'<a[^>]+rel=["\']author["\'][^>]*>\s*([^<]{3,60})<'):
        m = re.search(pat, html, re.I)
        if m and not re.search(r"team|staff|admin|marketing|editorial", m.group(1), re.I):
            return m.group(1).strip()
    return None


def published_date(url):
    status, html = http(url, headers={"Accept": "text/html"}, timeout=12, retries=0)
    if status != 200:
        return None
    PAGE_AUTHORS[url] = page_author(html)
    for pat in (r'"datePublished"\s*:\s*"([^"]+)"',
                r'property=["\']article:published_time["\'][^>]*content=["\']([^"\']+)',
                r'content=["\']([^"\']+)["\'][^>]*property=["\']article:published_time',
                r'<time[^>]+datetime=["\']([^"\']+)'):
        m = re.search(pat, html)
        if m:
            raw = m.group(1).strip()
            d = parse_dt(raw if "T" in raw else raw[:10] + "T00:00:00+00:00")
            if d and d.tzinfo is None:
                d = d.replace(tzinfo=timezone.utc)
            if d:
                return d
    return None


def gh_headers():
    tok = os.environ.get("GITHUB_TOKEN")
    h = {"Accept": "application/vnd.github+json"}
    if tok:
        h["Authorization"] = f"Bearer {tok}"
    return h


def github_builders(repo_url, since):
    m = re.match(r"https?://github\.com/([^/]+)/([^/#?]+)", repo_url or "")
    if not m:
        return {}
    owner, repo = m.group(1), m.group(2).removesuffix(".git")
    out = {"gh_repo": f"https://github.com/{owner}/{repo}"}
    info = get_json(f"{GITHUB}/repos/{owner}/{repo}", gh_headers()) or {}
    out["gh_stars"] = info.get("stargazers_count", "")
    out["gh_owner_type"] = (info.get("owner") or {}).get("type", "")
    commits = get_json(f"{GITHUB}/repos/{owner}/{repo}/commits?per_page=100"
                       f"&since={since.strftime('%Y-%m-%dT%H:%M:%SZ')}", gh_headers()) or []
    authors = Counter(c["author"]["login"] for c in commits
                      if isinstance(c, dict) and c.get("author") and c["author"].get("type") == "User"
                      and not c["author"]["login"].endswith("[bot]"))
    if not authors:
        return out
    login, n = authors.most_common(1)[0]
    u = get_json(f"{GITHUB}/users/{login}", gh_headers()) or {}
    out.update({
        "person_name": u.get("name") or login, "person_github": f"https://github.com/{login}",
        "person_bio": (u.get("bio") or "").replace("\n", " ")[:160], "person_company": u.get("company") or "",
        "person_x": f"https://x.com/{u['twitter_username']}" if u.get("twitter_username") else "",
        "person_commits_30d": n,
    })
    return out


# --------------------------------------------------------------------------- 5. score
def score(c, now):
    pts, reasons = 0, []
    age = (now - c["signal_dt"]).days
    pts += 25 if age <= 7 else 18 if age <= 14 else 10
    label = {"first_listing": "first MCP server listed in the official registry under its own domain",
             "remote_launch": "first remote MCP endpoint published",
             "host_change": "MCP server moved to a new host"}[c["signal_type"]]
    reasons.append(f"{label} {age} days ago")
    if c["signal_type"] in ("remote_launch", "host_change"):
        pts += 5  # existing local users + production move = budgeted project
        reasons.append("existing server already in use, now going to production")
    if c["category"] == "devtool":
        pts += 15
    elif c["category"] == "b2b_saas":
        pts += 10
    if c.get("hn_link"):
        pts += 15
        reasons.append("launch announced on Hacker News")
    if c.get("site_mcp_page"):
        pts += 15
        reasons.append(f"MCP announcement/page published on their own site on {c['site_mcp_date']}")
    if c["endpoint_state"] == "broken":
        pts += 10
        reasons.append("remote endpoint not answering")
    elif c["endpoint_state"] in ("open", "oauth"):
        pts += 10
        reasons.append("remote endpoint live" + (" with OAuth" if c["endpoint_state"] == "oauth" else ""))
    elif c["endpoint_state"] == "none":
        pts += 5
        reasons.append("local-only server (no remote endpoint yet)")
    if c["hosting"] in set(GENERIC_HOSTS.values()) | {"Vercel", "Fly.io", "Railway", "Render", "Azure",
                                                      "Google Cloud", "AWS", "Netlify", "Heroku"}:
        pts += 8
        reasons.append(f"hosted on {c['hosting']} (no MCP-specific analytics)")
    if not c["llms_txt"]:
        pts += 7
        reasons.append("no llms.txt on the website")
    if c.get("announcement_author") or c.get("person_name"):
        pts += 10
    if c["n_servers"] >= 2:
        pts += 5
        reasons.append(f"{c['n_servers']} servers shipped at once")
    return min(pts, 100), reasons


# --------------------------------------------------------------------------- main
tranco_rank_cache = {}


def process(ns, servers, since, now):
    domain = domain_of(ns)
    sig, sig_dt, fp = history_signal(ns, since)
    c = {"namespace": ns, "domain": domain, "n_servers": len(servers), "tranco_rank": tranco_rank_cache.get(ns),
         "servers": "; ".join(s["name"] for s in servers),
         "description": servers[0]["description"][:200],
         "first_published": fp, "signal_type": sig, "signal_dt": sig_dt}
    if not sig:
        c["drop"] = "no launch event in window (routine update)"
        return c
    remotes = [u for s in servers for u in s["remotes"]]
    if remotes and any(urllib.parse.urlparse(u).hostname and
                       urllib.parse.urlparse(u).hostname.endswith(ALPIC_HOSTS) for u in remotes):
        c["drop"] = "already hosted on Alpic"
        return c
    hp = homepage(domain)
    c["site_title"] = hp["title"]
    text = " ".join([hp["text"], hp["meta"].lower(), " ".join(s["description"].lower() for s in servers)])
    c["category"] = classify(text)
    if c["category"] not in ("devtool", "b2b_saas"):
        c["drop"] = f"category: {c['category']}"
        return c
    if remotes:
        c["endpoint"] = remotes[0]
        c["endpoint_state"], c["hosting"] = endpoint_check(remotes[0])
    else:
        c["endpoint"], c["endpoint_state"], c["hosting"] = "", "none", "local package"
    c["llms_txt"] = has_llms_txt(domain)
    sm = sitemap_mcp_pages(domain, since)
    if sm:
        c["site_mcp_page"], c["site_mcp_date"] = sm
        c["announcement_author"] = PAGE_AUTHORS.get(sm[0]) or ""
    brand = domain.split(".")[-2] if domain.count(".") >= 1 else domain
    c.update(hn_announcement(brand, domain, since))
    repo = next((s["repo"] for s in servers if "github.com" in s["repo"]), "")
    if repo:
        c.update(github_builders(repo, since))
    c["signal_link"] = c.get("hn_link") or c.get("site_mcp_page") or f"https://registry.modelcontextprotocol.io/v0.1/servers?search={ns}/"
    c["signal_date"] = c.get("hn_date") or c.get("site_mcp_date") or sig_dt.date().isoformat()
    c["score"], reasons = score(c, now)
    c["why_now"] = "; ".join(reasons)
    return c


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--days", type=int, default=30)
    ap.add_argument("--max-servers", type=int, default=10, help="drop namespaces publishing more (mass publishers)")
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--max-rank", type=int, default=1_000_000,
                    help="keep companies whose domain is in the Tranco top N (traffic proxy)")
    ap.add_argument("--min-rank", type=int, default=500,
                    help="drop the very largest sites (Tranco top N): giants with in-house platform teams")
    ap.add_argument("--funnel-only", action="store_true",
                    help="stop after the cheap filters and print the funnel (to calibrate --max-rank)")
    ap.add_argument("--validate", default="",
                    help="comma-separated namespaces of known Alpic customers (e.g. com.example): "
                         "score them ignoring the time window, as a sanity check of the scoring")
    args = ap.parse_args()

    now = datetime.now(timezone.utc)
    since = now - timedelta(days=args.days)
    if args.validate:
        return validate([n.strip().lower() for n in args.validate.split(",") if n.strip()], since, now)
    os.makedirs("data", exist_ok=True)
    os.makedirs("out", exist_ok=True)
    funnel = {}

    rows = collect(since, "data/registry_raw.json")
    funnel["1_registry_entries_updated_in_window"] = len(rows)

    rows = [r for r in rows if r["status"] in ("", "active")]
    company = [r for r in rows if is_company_ns(namespace_of(r["name"]))]
    funnel["2_company_domain_namespace"] = len(company)

    by_ns = defaultdict(list)
    for r in company:
        by_ns[namespace_of(r["name"])].append(r)
    funnel["3_distinct_companies"] = len(by_ns)
    by_ns = {k: v for k, v in by_ns.items() if len(v) <= args.max_servers}
    funnel["4_not_mass_publishers"] = len(by_ns)

    # cheap pre-filter: the latest version must itself be recent enough to be a launch
    by_ns = {k: v for k, v in by_ns.items()
             if any((parse_dt(s["published_at"]) or now) >= since for s in v)}
    funnel["5_published_in_window"] = len(by_ns)

    ranks = load_tranco()
    rank_of = {k: tranco_rank(domain_of(k), ranks) for k in by_ns}
    by_ns = {k: v for k, v in by_ns.items() if rank_of[k] and args.min_rank < rank_of[k] <= args.max_rank}
    funnel[f"5b_real_company_domain_tranco_{args.min_rank}_to_{args.max_rank}"] = len(by_ns)

    if args.funnel_only:
        for cut in (50_000, 100_000, 200_000, 500_000, 1_000_000):
            log(f"  Tranco top {cut}: {sum(1 for k in by_ns if rank_of[k] <= cut)} companies")
        log("Funnel: " + json.dumps(funnel))
        return
    tranco_rank_cache.update(rank_of)
    log(f"Enriching {len(by_ns)} companies (history check, website, endpoint, HN, GitHub)...")
    with ThreadPoolExecutor(args.workers) as pool:
        results = list(pool.map(lambda kv: process(kv[0], kv[1], since, now), by_ns.items()))

    drops = Counter(r["drop"].split(":")[0] for r in results if r.get("drop"))
    funnel["6_launch_event_in_window"] = sum(1 for r in results
                                            if r.get("drop") != "no launch event in window (routine update)")
    leads = sorted([r for r in results if not r.get("drop")], key=lambda r: -r["score"])
    funnel["7_b2b_saas_or_devtool_qualified"] = len(leads)
    hot = [r for r in leads if r.get("site_mcp_page") or r.get("hn_link")]
    funnel["8_HOT_corroborated_by_own_site_or_hn"] = len(hot)
    funnel["9_hot_with_named_person"] = sum(1 for r in hot if r.get("announcement_author") or r.get("person_name"))
    funnel["9a_of_which_announcement_byline"] = sum(1 for r in hot if r.get("announcement_author"))
    funnel["drop_reasons"] = dict(drops)
    json.dump(funnel, open("out/funnel.json", "w"), indent=2)

    cols = ["score", "domain", "category", "site_title", "signal_type", "signal_date", "first_published", "signal_link",
            "why_now", "person_name", "person_bio", "person_company", "person_github", "person_x",
            "site_mcp_page", "site_mcp_date", "announcement_author", "hn_title", "hn_author", "tranco_rank", "endpoint", "endpoint_state", "hosting", "llms_txt", "n_servers",
            "servers", "gh_repo", "gh_stars", "description"]
    for path, data in (("out/hot_leads.csv", hot), ("out/pipeline.csv", leads),
                       ("out/review.csv", [r for r in results if r.get("drop")])):
        with open(path, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=cols + ["drop"], extrasaction="ignore")
            w.writeheader()
            for r in data:
                r = dict(r)
                for k in ("first_published", "signal_dt"):
                    if isinstance(r.get(k), datetime):
                        r[k] = r[k].date().isoformat()
                w.writerow(r)

    with open("out/leads.md", "w") as f:
        f.write(f"# Agent-readiness leads - run of {now.date()} (window: {args.days} days)\n\n")
        f.write("## Funnel\n\n" + "\n".join(f"- {k}: {v}" for k, v in funnel.items()) + "\n\n")
        f.write("## HOT list (signal corroborated by a dated public page)\n\n| # | Score | Company | Person | Signal | Why now |\n|---|---|---|---|---|---|\n")
        for i, r in enumerate(hot, 1):
            person = r.get("announcement_author") or r.get("person_name") or "to enrich"
            f.write(f"| {i} | {r['score']} | {r['domain']} | {person} | {r['signal_type']} [{r['signal_date']}]({r['signal_link']}) "
                    f"| {r['why_now']} |\n")

    log("Funnel: " + json.dumps(funnel))
    log(f"Done: {len(hot)} hot leads -> out/hot_leads.csv ; {len(leads)} in pipeline -> out/pipeline.csv ; report out/leads.md")


def validate(targets, since, now):
    """Back-test on known Alpic customers (domains or namespaces). Runs the profile part of
    the pipeline (registry presence, classification, endpoint, llms.txt) with freshness
    neutralised, to check (a) that real customers would qualify and (b) the registry's blind spot."""
    out = []
    for t in targets:
        domain = t if "/" not in t and t.count(".") >= 1 and not t.startswith(("com.", "io.", "ai.", "dev.")) else domain_of(t)
        ns = domain_of(domain)
        servers = [r for r in registry_pages({"search": ns + "/", "version": "latest"})
                   if namespace_of(r["name"]) == ns]
        hp = homepage(domain)
        text = " ".join([hp["text"], hp["meta"].lower(), " ".join(s["description"].lower() for s in servers)])
        remotes = [u for s in servers for u in s["remotes"]]
        c = {"signal_type": "first_listing", "signal_dt": now, "category": classify(text),
             "n_servers": len(servers), "llms_txt": has_llms_txt(domain)}
        if remotes:
            c["endpoint_state"], c["hosting"] = endpoint_check(remotes[0])
        else:
            c["endpoint_state"], c["hosting"] = "none", "not in registry" if not servers else "local package"
        sc, reasons = score(c, now)
        row = {"target": domain, "in_registry_under_own_domain": bool(servers), "category": c["category"],
               "would_qualify": c["category"] in ("devtool", "b2b_saas"), "profile_score": sc,
               "hosting": c["hosting"], "llms_txt": c["llms_txt"]}
        out.append(row)
        print(json.dumps(row))
    json.dump(out, open("out/validation.json", "w"), indent=2)
    print("-> out/validation.json")


if __name__ == "__main__":
    sys.exit(main())
