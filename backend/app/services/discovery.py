"""Find prospects in permitted public sources. Each source returns candidate dicts; nothing is saved here.

Sources (all free, public APIs intended for programmatic use):
- defillama: newly listed crypto protocols (api.llama.fi)
- hn_hiring: the monthly Hacker News "Who is hiring?" thread, filtered by your keywords (hn.algolia.com)
- show_hn: recent Show HN launches mentioning a waitlist / early access (hn.algolia.com)
- url list: website addresses you paste in
- maps: local businesses from OpenStreetMap (free) or the Google Places API (your own key)
- dexscreener: new tokens and meme coins with a DEX Screener profile or paid boost (api.dexscreener.com)
- job boards: contract and web3 posts on Remote OK, Remotive and We Work Remotely (public APIs and RSS)
"""
from __future__ import annotations

import re
import time
from urllib.parse import quote_plus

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


# ------------------------------------------------------------------ local businesses (maps)

# key -> (label, OpenStreetMap tag filters, Google search words)
LOCAL_CATEGORIES: dict[str, tuple[str, list[str], str]] = {
    "restaurants": ("Restaurants", ['["amenity"~"^(restaurant|fast_food)$"]'], "restaurants"),
    "cafes": ("Cafés and bakeries", ['["amenity"="cafe"]', '["shop"="bakery"]'], "cafes"),
    "bars": ("Bars and lounges", ['["amenity"~"^(bar|pub|nightclub)$"]'], "bars and lounges"),
    "real_estate": ("Real estate agents", ['["office"="estate_agent"]', '["shop"="estate_agent"]'], "real estate agents"),
    "salons": ("Hair and beauty salons", ['["shop"~"^(hairdresser|beauty|cosmetics)$"]'], "hair and beauty salons"),
    "dentists": ("Dentists and clinics", ['["amenity"~"^(dentist|clinic|doctors)$"]'], "dentists and clinics"),
    "gyms": ("Gyms and fitness", ['["leisure"="fitness_centre"]'], "gyms"),
    "hotels": ("Hotels and guest houses", ['["tourism"~"^(hotel|guest_house|hostel)$"]'], "hotels"),
    "auto": ("Car repair and dealers", ['["shop"~"^(car_repair|car|tyres)$"]'], "car repair shops"),
    "trades": ("Plumbers, electricians, builders", ['["craft"~"^(plumber|electrician|builder|carpenter|painter)$"]'],
               "plumbers and electricians"),
}


def _post_form(url: str, data: dict):
    try:
        r = httpx.post(url, data=data, headers={"User-Agent": UA}, timeout=45)
        r.raise_for_status()
        return r.json()
    except (httpx.HTTPError, ValueError) as e:
        raise SourceError(f"{url.split('/')[2]} didn't answer ({e.__class__.__name__})") from e


# Free, community-run OpenStreetMap servers. They're often busy, so each search tries them in turn.
OVERPASS_SERVERS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
]
MAPS_BUSY = ("The free OpenStreetMap servers are busy right now, so this search returned nothing. DevPilot will try "
             "again on the next run. For reliable results every time, add a Google Places key on Find clients.")


def _overpass(query: str) -> dict:
    for server in OVERPASS_SERVERS:
        try:
            data = _post_form(server, {"data": query})
        except SourceError:
            continue
        if isinstance(data, dict) and "elements" in data:
            return data
    raise SourceError(MAPS_BUSY)


COORDS_RE = re.compile(r"^\s*(-?\d{1,2}(?:\.\d+)?)\s*,\s*(-?\d{1,3}(?:\.\d+)?)\s*$")


def geocode(area: str) -> tuple[float, float]:
    """Turn 'Austin, TX' (or '30.26, -97.74' from 'Use my location') into coordinates. Free geocoders."""
    m = COORDS_RE.match(area or "")
    if m:
        lat, lon = float(m.group(1)), float(m.group(2))
        if -90 <= lat <= 90 and -180 <= lon <= 180:
            return lat, lon
    try:  # Photon (komoot): fast and friendly to servers
        data = _get_json("https://photon.komoot.io/api/", {"q": area, "limit": 1})
        if isinstance(data, dict) and data.get("features"):
            lon, lat = data["features"][0]["geometry"]["coordinates"][:2]
            return float(lat), float(lon)
    except (SourceError, KeyError, IndexError, TypeError, ValueError):
        pass
    data = _get_json("https://nominatim.openstreetmap.org/search", {"q": area, "format": "json", "limit": 1})
    if not data or not isinstance(data, list):
        raise SourceError(f"Couldn't find '{area}' on the map. Try 'neighbourhood, city, country'")
    return float(data[0]["lat"]), float(data[0]["lon"])


def _address(tags: dict) -> str:
    parts = [" ".join(p for p in (tags.get("addr:housenumber", ""), tags.get("addr:street", "")) if p),
             tags.get("addr:suburb", ""), tags.get("addr:city", "")]
    return ", ".join(p for p in parts if p)[:300]


def osm_businesses(category: str, area: str, radius_km: float = 5, limit: int = 300) -> list[dict]:
    label, filters, _ = LOCAL_CATEGORIES[category]
    lat, lon = geocode(area)
    data = None
    # If every server is busy, try once more with a smaller circle (a lighter query).
    radii = [radius_km] + ([2] if radius_km > 2 else [])
    for i, km in enumerate(radii):
        radius = int(km * 1000)
        body = "".join(f"nwr{f}[\"name\"](around:{radius},{lat},{lon});" for f in filters)
        query = f"[out:json][timeout:40];({body});out center tags {limit};"
        try:
            data = _overpass(query)
            break
        except SourceError:
            if i == len(radii) - 1:
                raise
    out = []
    for el in (data or {}).get("elements", []):
        tags = el.get("tags") or {}
        name = (tags.get("name") or "").strip()
        if not name or tags.get("brand:wikidata"):  # skip chains like big franchises
            continue
        website = tags.get("website") or tags.get("contact:website") or tags.get("url") or ""
        email = (tags.get("email") or tags.get("contact:email") or "").lower().split(";")[0].strip()
        phone = (tags.get("phone") or tags.get("contact:phone") or "").split(";")[0].strip()
        socials = {k: v for k, v in (("facebook", tags.get("contact:facebook") or tags.get("facebook")),
                                     ("instagram", tags.get("contact:instagram") or tags.get("instagram"))) if v}
        osm_url = f"https://www.openstreetmap.org/{el['type']}/{el['id']}"
        pos = el.get("center") or el
        near = f"{pos['lat']},{pos['lon']}" if "lat" in pos and "lon" in pos else area
        out.append({
            "company": name[:200], "website": normalize_url(website) if website else "", "email": email,
            "industry": label, "notes": "", "source": "maps", "source_detail": osm_url, "socials": socials,
            "phone": phone[:40], "address": _address(tags),
            "maps_url": f"https://www.google.com/maps/search/?api=1&query={quote_plus(name + ' ' + near)}",
            "place": {"provider": "osm", "category": label},
        })
    return out


def google_businesses(key: str, category: str, area: str, limit: int = 60) -> list[dict]:
    """Google Places API (Text Search). Needs your own API key; Google bills per request beyond its free allowance."""
    label, _, words = LOCAL_CATEGORIES[category]
    fields = ("places.id,places.displayName,places.formattedAddress,places.nationalPhoneNumber,"
              "places.internationalPhoneNumber,places.websiteUri,places.rating,places.userRatingCount,"
              "places.googleMapsUri,places.businessStatus,nextPageToken")
    out, token = [], None
    for _ in range(3):  # 20 results per page, max 60
        body = {"textQuery": f"{words} in {area}", "pageSize": 20}
        if token:
            body["pageToken"] = token
        try:
            r = httpx.post("https://places.googleapis.com/v1/places:searchText", json=body, timeout=40,
                           headers={"X-Goog-Api-Key": key, "X-Goog-FieldMask": fields})
            data = r.json()
        except (httpx.HTTPError, ValueError) as e:
            raise SourceError(f"Google Places didn't answer ({e.__class__.__name__})") from e
        if r.status_code >= 400:
            msg = (data.get("error") or {}).get("message", "") if isinstance(data, dict) else ""
            raise SourceError(f"Google Places refused the request: {msg[:200] or r.status_code}")
        for p in data.get("places", []):
            if p.get("businessStatus") not in (None, "OPERATIONAL"):
                continue
            name = ((p.get("displayName") or {}).get("text") or "").strip()
            if not name:
                continue
            site = p.get("websiteUri") or ""
            out.append({
                "company": name[:200], "website": normalize_url(site) if site else "", "email": "",
                "industry": label, "notes": "", "source": "maps",
                "source_detail": p.get("googleMapsUri") or f"google-place:{p.get('id')}", "socials": {},
                "phone": (p.get("internationalPhoneNumber") or p.get("nationalPhoneNumber") or "")[:40],
                "address": (p.get("formattedAddress") or "")[:300], "maps_url": p.get("googleMapsUri") or "",
                "place": {"provider": "google", "category": label, "rating": p.get("rating"),
                          "reviews": p.get("userRatingCount") or 0},
            })
        token = data.get("nextPageToken")
        if not token or len(out) >= limit:
            break
    return out[:limit]


def local_businesses(category: str, area: str, radius_km: float, google_key: str = "") -> tuple[list[dict], str]:
    """Returns (candidates, provider used). Businesses with no website come first: they're the best leads."""
    if category not in LOCAL_CATEGORIES:
        raise SourceError("Unknown business type")
    if not (area or "").strip():
        raise SourceError("Set a city or area first, for example 'Lekki, Lagos' or 'Austin, TX'")
    if google_key:
        items, provider = google_businesses(google_key, category, area), "google"
    else:
        items, provider = osm_businesses(category, area, radius_km), "osm"
    items.sort(key=lambda c: (bool(c["website"]), -(c["place"].get("reviews") or 0)))
    return items, provider


# ------------------------------------------------------------------ new tokens and meme coins (DEX Screener)

# Link pages, launchpads and explorers: never the project's own website.
TOKEN_LINK_PAGES = {
    "linktr.ee", "pump.fun", "dexscreener.com", "dextools.io", "birdeye.so", "coingecko.com", "coinmarketcap.com",
    "solscan.io", "etherscan.io", "bscscan.com", "basescan.org", "gmgn.ai", "jup.ag", "raydium.io", "uniswap.org",
    "four.meme", "moonshot.money", "geckoterminal.com", "photon-sol.tinyastro.io", "bonk.fun",
}


def _is_link_page(url: str) -> bool:
    dom = domain_of(url)
    return not_a_company(url) or any(dom == d or dom.endswith("." + d) for d in TOKEN_LINK_PAGES)


def _token_site(links: list[dict]) -> str:
    for link in links:
        url = (link.get("url") or "").strip()
        if not url.startswith("http") or (link.get("type") or "") in ("twitter", "telegram", "discord"):
            continue
        if not _is_link_page(url):
            return normalize_url(url)
    return ""


def _token_socials(links: list[dict]) -> dict:
    out: dict[str, str] = {}
    for link in links:
        url = (link.get("url") or "").strip()
        kind, low = (link.get("type") or "").lower(), url.lower()
        if not url.startswith("http"):
            continue
        if kind == "twitter" or "//x.com/" in low or "twitter.com/" in low:
            out.setdefault("x", url)
        elif kind == "telegram" or "//t.me/" in low:
            out.setdefault("telegram", url)
        elif kind == "discord" or "discord.gg/" in low or "discord.com/" in low:
            out.setdefault("discord", url)
    return out


def dexscreener(min_liquidity: float = 10_000, limit: int = 60) -> list[dict]:
    """Tokens that just set up a DEX Screener profile or paid for a boost (a boost means a marketing budget)."""
    tokens: dict[tuple[str, str], dict] = {}
    answered = False
    for url, boosted in (("https://api.dexscreener.com/token-boosts/latest/v1", True),
                         ("https://api.dexscreener.com/token-boosts/top/v1", True),
                         ("https://api.dexscreener.com/token-profiles/latest/v1", False)):
        try:
            data = _get_json(url)
            answered = True
        except SourceError:
            continue
        for t in data if isinstance(data, list) else []:
            chain, addr = t.get("chainId"), t.get("tokenAddress")
            if not chain or not addr:
                continue
            entry = tokens.setdefault((chain, addr.lower()), {"chain": chain, "address": addr, "links": [],
                                                              "boosts": 0, "description": "", "url": t.get("url") or ""})
            entry["links"] += t.get("links") or []
            entry["description"] = entry["description"] or (t.get("description") or "").strip()
            if boosted:
                entry["boosts"] = max(entry["boosts"], int(t.get("totalAmount") or t.get("amount") or 0))
    if not answered:
        raise SourceError("DEX Screener didn't answer")

    by_chain: dict[str, list[str]] = {}
    for t in tokens.values():
        by_chain.setdefault(t["chain"], []).append(t["address"])
    pairs: dict[tuple[str, str], dict] = {}
    for chain, addrs in by_chain.items():
        for i in range(0, len(addrs), 30):
            try:
                data = _get_json(f"https://api.dexscreener.com/tokens/v1/{chain}/{','.join(addrs[i:i + 30])}")
            except SourceError:
                continue
            for p in data if isinstance(data, list) else []:
                key = (chain, ((p.get("baseToken") or {}).get("address") or "").lower())
                liq = (p.get("liquidity") or {}).get("usd") or 0
                best = pairs.get(key)
                if key in tokens and (best is None or liq > ((best.get("liquidity") or {}).get("usd") or 0)):
                    pairs[key] = p

    out = []
    for key, t in tokens.items():
        p = pairs.get(key)
        if not p:
            continue
        liq = (p.get("liquidity") or {}).get("usd") or 0
        base = p.get("baseToken") or {}
        name, sym = (base.get("name") or "").strip(), (base.get("symbol") or "").strip()
        if liq < min_liquidity or not name:
            continue
        info = p.get("info") or {}
        links = (t["links"] + [{"url": w.get("url"), "label": "Website"} for w in info.get("websites") or []]
                 + [{"url": s.get("url"), "type": s.get("type")} for s in info.get("socials") or []])
        site, socials = _token_site(links), _token_socials(links)
        if not site and not socials:
            continue  # no way to reach the team
        created = p.get("pairCreatedAt")
        age_days = max(0, int((time.time() * 1000 - created) / 86_400_000)) if created else None
        mcap = p.get("marketCap") or p.get("fdv") or 0
        facts = [f"Liquidity about ${liq:,.0f}", f"market cap about ${mcap:,.0f}"]
        if age_days is not None:
            facts.append(f"trading for {age_days} days")
        if t["boosts"]:
            facts.append(f"paid for {t['boosts']} DEX Screener boosts")
        dex_url = p.get("url") or t["url"]
        out.append({
            "company": (f"{name} (${sym})" if sym else name)[:200],
            "website": site, "email": "",
            "industry": f"Crypto token on {chain.title()}"[:120],
            "notes": ((t["description"][:800] + "\n\n") if t["description"] else "") + ", ".join(facts) + ".",
            "source": "dexscreener", "source_detail": dex_url, "socials": socials,
            "details": {"type": "token", "chain": chain, "symbol": sym, "address": t["address"],
                        "liquidity": round(liq), "market_cap": round(mcap), "boosts": t["boosts"],
                        "age_days": age_days, "post_url": dex_url},
        })
    out.sort(key=lambda c: (-c["details"]["boosts"], -c["details"]["liquidity"]))
    return out[:limit]


# ------------------------------------------------------------------ job boards (remote, contract and web3 work)

# "contract" in "smart contract" is about code, not the type of job.
CONTRACT_RE = re.compile(r"(?<!smart )\b(contract|contractor|freelance|freelancer|part[- ]?time|project[- ]based|"
                         r"consultant|gig|hourly)\b", re.I)


def _get_text(url: str) -> str:
    try:
        r = httpx.get(url, headers={"User-Agent": UA}, timeout=40, follow_redirects=True)
        r.raise_for_status()
        return r.text
    except httpx.HTTPError as e:
        raise SourceError(f"{url.split('/')[2]} didn't answer ({e.__class__.__name__})") from e


def _plain(html: str) -> str:
    return BeautifulSoup(html or "", "html.parser").get_text(" ", strip=True)


def job_lead(board: str, company: str, title: str, post_url: str, text: str, keywords: list[str],
             include_fulltime: bool = False, website: str = "", apply_url: str = "", salary: str = "",
             location: str = "", job_type: str = "", tags: list[str] | None = None, posted: str = "") -> dict | None:
    """One job post as a candidate, or None if it doesn't match your keywords or the kind of work you want."""
    company, title = (company or "").strip(), (title or "").strip()
    if not company or not title or not post_url:
        return None
    tags = [str(t) for t in (tags or [])]
    low = f"{title} {' '.join(tags)} {text}".lower()
    hits = [k for k in keywords if re.search(r"\b" + re.escape(k) + r"\b", low)]
    if keywords and not hits:
        return None
    contract = bool(CONTRACT_RE.search(f"{title} {job_type.replace('_', ' ')} {' '.join(tags)}"))
    web3 = bool(re.search(r"\b(web3|blockchain|crypto|solidity|defi|smart contracts?|ethereum|solana|nft|dapp|"
                          r"on-?chain|token)\b", f"{title} {' '.join(tags)} {text[:3000]}", re.I))
    if not (contract or web3 or include_fulltime):
        return None
    emails = [e.lower() for e in EMAIL_RE.findall(text) if not EMAIL_JUNK.search(e)]
    if website and _is_link_page(website):
        website = ""
    return {
        "company": company[:200],
        "website": normalize_url(website) if website else "",
        "email": emails[0] if emails else "",
        "industry": f"Hiring: {title}"[:120],
        "notes": f"{title} at {company}, posted on {board}.\n\n{text[:1500]}",
        "source": "job_boards", "source_detail": post_url[:400], "socials": {},
        "details": {"type": "job", "board": board, "title": title[:200], "post_url": post_url,
                    "apply_url": apply_url or post_url, "salary": salary[:80], "location": location[:120],
                    "job_type": job_type.replace("_", " ")[:40], "contract": contract, "web3": web3,
                    "matched": hits[:5], "posted": posted[:40]},
    }


def remoteok(keywords: list[str], include_fulltime: bool = False) -> list[dict]:
    """Remote OK's public API (their terms: link back to the post and name Remote OK as the source; we do)."""
    data = _get_json("https://remoteok.com/api")
    out = []
    for j in (data if isinstance(data, list) else [])[1:]:
        if not isinstance(j, dict):
            continue
        lo, hi = j.get("salary_min") or 0, j.get("salary_max") or 0
        salary = f"${lo:,.0f}–${hi:,.0f}/yr" if lo and hi else ""
        lead = job_lead("Remote OK", j.get("company"), j.get("position"), j.get("url") or "",
                        _plain(j.get("description") or ""), keywords, include_fulltime,
                        apply_url=j.get("apply_url") or "", salary=salary, location=j.get("location") or "",
                        tags=j.get("tags"), posted=(j.get("date") or "")[:10])
        if lead:
            out.append(lead)
    return out


def remotive(keywords: list[str], include_fulltime: bool = False) -> list[dict]:
    """Remotive's public API (posts are delayed 24 hours; we link back to every post)."""
    data = _get_json("https://remotive.com/api/remote-jobs", {"category": "software-dev", "limit": 150})
    out = []
    for j in data.get("jobs", []) if isinstance(data, dict) else []:
        lead = job_lead("Remotive", j.get("company_name"), j.get("title"), j.get("url") or "",
                        _plain(j.get("description") or ""), keywords, include_fulltime, salary=j.get("salary") or "",
                        location=j.get("candidate_required_location") or "", job_type=j.get("job_type") or "",
                        tags=j.get("tags"), posted=(j.get("publication_date") or "")[:10])
        if lead:
            out.append(lead)
    return out


WWR_FEEDS = ["https://weworkremotely.com/categories/remote-programming-jobs.rss",
             "https://weworkremotely.com/categories/remote-full-stack-programming-jobs.rss",
             "https://weworkremotely.com/categories/remote-front-end-programming-jobs.rss"]


def weworkremotely(keywords: list[str], include_fulltime: bool = False) -> list[dict]:
    """We Work Remotely's public RSS feeds."""
    import xml.etree.ElementTree as ET

    out, seen, answered = [], set(), False
    for feed in WWR_FEEDS:
        try:
            root = ET.fromstring(_get_text(feed))
            answered = True
        except (SourceError, ET.ParseError):
            continue
        for item in root.iter("item"):
            link = (item.findtext("link") or "").strip()
            if not link or link in seen:
                continue
            seen.add(link)
            heading = item.findtext("title") or ""
            company, _, title = heading.partition(":")
            html = item.findtext("description") or ""
            m = re.search(r"URL:\s*</strong>\s*<a href=\"([^\"]+)\"", html)
            lead = job_lead("We Work Remotely", company, title, link, _plain(html), keywords, include_fulltime,
                            website=m.group(1) if m else "", location=item.findtext("region") or "",
                            job_type=item.findtext("type") or "", tags=[item.findtext("category") or ""],
                            posted=(item.findtext("pubDate") or "")[:16])
            if lead:
                out.append(lead)
    if not answered:
        raise SourceError("We Work Remotely didn't answer")
    return out


JOB_BOARDS = {"remoteok": ("Remote OK", remoteok), "remotive": ("Remotive", remotive),
              "wwr": ("We Work Remotely", weworkremotely)}


def job_boards(keywords: list[str], include_fulltime: bool = False) -> tuple[list[dict], dict]:
    """All job boards. Returns (candidates, {board: found or error}). One board failing doesn't stop the others."""
    items, stats = [], {}
    for key, (label, fn) in JOB_BOARDS.items():
        try:
            found = fn(keywords, include_fulltime)
            stats[label] = len(found)
            items += found
        except SourceError as e:
            stats[label] = str(e)
    if not items and all(isinstance(v, str) for v in stats.values()):
        raise SourceError("None of the job boards answered. Try again later")
    # Contract and web3 work first.
    items.sort(key=lambda c: (not c["details"]["contract"], not c["details"]["web3"]))
    return items, stats
