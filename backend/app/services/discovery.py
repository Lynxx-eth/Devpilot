"""Find prospects in permitted public sources. Each source returns candidate dicts; nothing is saved here.

Sources (all free, public APIs intended for programmatic use):
- defillama: newly listed crypto protocols (api.llama.fi)
- hn_hiring: the monthly Hacker News "Who is hiring?" thread, filtered by your keywords (hn.algolia.com)
- show_hn: recent Show HN launches mentioning a waitlist / early access (hn.algolia.com)
- url list: website addresses you paste in
"""
from __future__ import annotations

import re
import time

import httpx
from bs4 import BeautifulSoup

from .research import EMAIL_JUNK, EMAIL_RE, domain_of, normalize_url

UA = "DevPilot/1.0 (single-owner lead research)"
HN_ITEM = "https://news.ycombinator.com/item?id={}"
# Sites that are never the prospect's own website (matched on the whole domain or a subdomain of it).
NOT_A_COMPANY_DOMAINS = {
    "ycombinator.com", "github.com", "twitter.com", "x.com", "linkedin.com", "youtube.com", "youtu.be", "medium.com",
    "google.com", "notion.so", "notion.site", "forms.gle", "lever.co", "greenhouse.io", "ashbyhq.com", "workable.com",
    "wellfound.com", "angel.co", "t.me", "telegram.me", "discord.gg", "discord.com", "substack.com", "bit.ly",
}


def not_a_company(url_or_domain: str) -> bool:
    dom = domain_of(url_or_domain)
    return any(dom == d or dom.endswith("." + d) for d in NOT_A_COMPANY_DOMAINS)


class SourceError(Exception):
    pass


def _get_json(url: str, params: dict | None = None):
    try:
        r = httpx.get(url, params=params, headers={"User-Agent": UA}, timeout=40, follow_redirects=True)
        r.raise_for_status()
        return r.json()
    except (httpx.HTTPError, ValueError) as e:
        raise SourceError(f"{url.split('/')[2]} didn't answer ({e.__class__.__name__})") from e


def keyword_list(raw: str) -> list[str]:
    return [k.strip().lower() for k in (raw or "").split(",") if k.strip()]


# ------------------------------------------------------------------ DefiLlama

def defillama(days: int = 45, max_tvl: float = 5_000_000, limit: int = 200) -> list[dict]:
    data = _get_json("https://api.llama.fi/protocols")
    cutoff = time.time() - days * 86400
    out = []
    for p in data if isinstance(data, list) else []:
        url = (p.get("url") or "").strip()
        listed = p.get("listedAt") or 0
        tvl = p.get("tvl") or 0
        if not url or listed < cutoff or (max_tvl and tvl > max_tvl):
            continue
        if (p.get("category") or "") in ("CEX", "Chain"):
            continue
        socials = {"x": f"https://x.com/{p['twitter']}"} if p.get("twitter") else {}
        chains = ", ".join((p.get("chains") or [])[:4])
        out.append({
            "company": (p.get("name") or domain_of(url))[:200],
            "website": normalize_url(url),
            "email": "",
            "industry": f"Crypto: {p.get('category') or 'protocol'}"[:120],
            "notes": f"{(p.get('description') or '').strip()}\nChains: {chains}. TVL about ${tvl:,.0f}.".strip(),
            "source": "defillama",
            "source_detail": f"https://defillama.com/protocol/{p.get('slug', '')}",
            "socials": socials,
        })
    out.sort(key=lambda c: c["source_detail"])  # stable order
    return out[:limit]


# ------------------------------------------------------------------ Hacker News

def _latest_hiring_thread() -> int:
    data = _get_json("https://hn.algolia.com/api/v1/search_by_date",
                     {"tags": "story,author_whoishiring", "hitsPerPage": 10})
    for hit in data.get("hits", []):
        if (hit.get("title") or "").lower().startswith("ask hn: who is hiring"):
            return int(hit["objectID"])
    raise SourceError("Couldn't find this month's Who is hiring thread")


def parse_hiring_post(html: str) -> dict | None:
    soup = BeautifulSoup(html or "", "html.parser")
    text = soup.get_text("\n", strip=True)
    if not text:
        return None
    first = text.split("\n", 1)[0]
    company = first.split("|")[0].strip()[:200]
    if not company or len(company) > 80:
        return None
    website = ""
    for a in soup.find_all("a", href=True):
        href = a["href"]
        if href.startswith("http") and not not_a_company(href):
            website = href
            break
    emails = [e.lower() for e in EMAIL_RE.findall(text) if not EMAIL_JUNK.search(e)]
    return {"company": company, "website": normalize_url(website) if website else "", "email": emails[0] if emails else "",
            "headline": first[:300], "text": text}


def hn_hiring(keywords: list[str], limit: int = 200) -> list[dict]:
    thread = _latest_hiring_thread()
    data = _get_json(f"https://hn.algolia.com/api/v1/items/{thread}")
    out = []
    for child in data.get("children", []):
        post = parse_hiring_post(child.get("text") or "")
        if not post:
            continue
        low = post["text"].lower()
        hits = [k for k in keywords if re.search(r"\b" + re.escape(k) + r"\b", low)]
        if keywords and not hits:
            continue
        if not post["website"] and not post["email"]:
            continue
        out.append({
            "company": post["company"],
            "website": post["website"],
            "email": post["email"],
            "industry": "Hiring: " + ", ".join(hits[:3]) if hits else "Hiring",
            "notes": f"{post['headline']}\n\n{post['text'][:1200]}",
            "source": "hn_hiring",
            "source_detail": HN_ITEM.format(child.get("id")),
            "socials": {},
        })
        if len(out) >= limit:
            break
    return out


def show_hn(queries: list[str], days: int = 60, limit: int = 100) -> list[dict]:
    since = int(time.time() - days * 86400)
    seen, out = set(), []
    for q in queries:
        data = _get_json("https://hn.algolia.com/api/v1/search_by_date",
                         {"tags": "show_hn", "query": q, "numericFilters": f"created_at_i>{since}", "hitsPerPage": 50})
        for hit in data.get("hits", []):
            url = hit.get("url") or ""
            if not url or not_a_company(url):
                continue
            dom = domain_of(url)
            if dom in seen:
                continue
            seen.add(dom)
            title = re.sub(r"^show hn:\s*", "", hit.get("title") or "", flags=re.I)
            out.append({
                "company": (title.split(" – ")[0].split(" - ")[0].split(":")[0].strip() or dom)[:200],
                "website": normalize_url(url),
                "email": "",
                "industry": "Early-stage launch",
                "notes": f"Show HN: {title}",
                "source": "show_hn",
                "source_detail": HN_ITEM.format(hit.get("objectID")),
                "socials": {},
            })
    return out[:limit]


# ------------------------------------------------------------------ pasted URLs

def url_list(raw: str, limit: int = 200) -> list[dict]:
    out, seen = [], set()
    for token in re.split(r"[\s,]+", raw or ""):
        token = token.strip().strip("<>\"'")
        if "." not in token or "@" in token:
            continue
        dom = domain_of(token)
        if not dom or dom in seen or not_a_company(dom):
            continue
        seen.add(dom)
        out.append({"company": dom, "website": normalize_url(token), "email": "", "industry": "", "notes": "",
                    "source": "url", "source_detail": "Pasted list", "socials": {}})
    return out[:limit]
