"""Find prospects in permitted public sources. Each source returns candidate dicts; nothing is saved here.

Sources (all free, public APIs intended for programmatic use):
- defillama: newly listed crypto protocols (api.llama.fi)
- hn_hiring: the monthly Hacker News "Who is hiring?" thread, filtered by your keywords (hn.algolia.com)
- show_hn: recent Show HN launches mentioning a waitlist / early access (hn.algolia.com)
- url list: website addresses you paste in
- maps: local businesses from OpenStreetMap (free) or the Google Places API (your own key)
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
        r = httpx.post(url, data=data, headers={"User-Agent": UA}, timeout=90)
        r.raise_for_status()
        return r.json()
    except (httpx.HTTPError, ValueError) as e:
        raise SourceError(f"{url.split('/')[2]} didn't answer ({e.__class__.__name__}). Try a smaller area") from e


def geocode(area: str) -> tuple[float, float]:
    """Turn 'Austin, TX' into coordinates with OpenStreetMap's free geocoder (1 request per search)."""
    data = _get_json("https://nominatim.openstreetmap.org/search", {"q": area, "format": "json", "limit": 1})
    if not data:
        raise SourceError(f"Couldn't find '{area}' on the map. Try 'neighbourhood, city, country'")
    return float(data[0]["lat"]), float(data[0]["lon"])


def _address(tags: dict) -> str:
    parts = [" ".join(p for p in (tags.get("addr:housenumber", ""), tags.get("addr:street", "")) if p),
             tags.get("addr:suburb", ""), tags.get("addr:city", "")]
    return ", ".join(p for p in parts if p)[:300]


def osm_businesses(category: str, area: str, radius_km: float = 5, limit: int = 300) -> list[dict]:
    label, filters, _ = LOCAL_CATEGORIES[category]
    lat, lon = geocode(area)
    radius = int(radius_km * 1000)
    body = "".join(f"nwr{f}[\"name\"](around:{radius},{lat},{lon});" for f in filters)
    query = f"[out:json][timeout:60];({body});out center tags {limit};"
    data = _post_form("https://overpass-api.de/api/interpreter", {"data": query})
    out = []
    for el in data.get("elements", []):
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
        out.append({
            "company": name[:200], "website": normalize_url(website) if website else "", "email": email,
            "industry": label, "notes": "", "source": "maps", "source_detail": osm_url, "socials": socials,
            "phone": phone[:40], "address": _address(tags),
            "maps_url": f"https://www.google.com/maps/search/?api=1&query={quote_plus(name + ', ' + area)}",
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
