"""Analyze a prospect's public website. Deterministic signals first; AI summary only if enabled."""
from __future__ import annotations

import hashlib
import ipaddress
import re
import socket
import time
from datetime import date
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup

from ..config import get_settings

UA = "Mozilla/5.0 (compatible; DevPilotResearch/1.0; single-owner prospect research)"
MAX_BYTES = 3_000_000


class FetchError(Exception):
    pass


def normalize_url(url: str) -> str:
    url = (url or "").strip()
    if not url:
        return ""
    if not re.match(r"^https?://", url, re.I):
        url = "https://" + url
    return url


def domain_of(url_or_email: str) -> str:
    s = (url_or_email or "").strip().lower()
    if "@" in s and "/" not in s:
        return s.split("@", 1)[1]
    host = urlparse(normalize_url(s)).hostname or ""
    return host[4:] if host.startswith("www.") else host


def _assert_public(url: str) -> None:
    if get_settings().allow_private_fetch:
        return
    host = urlparse(url).hostname
    if not host:
        raise FetchError("That address has no host name")
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror as e:
        raise FetchError(f"Could not find {host}") from e
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            raise FetchError("Refusing to fetch a private or internal address")


def fetch(url: str) -> tuple[str, str, int, float, bool]:
    """Return (final_url, html, bytes, seconds, https_ok). Follows up to 5 redirects, checking each hop."""
    url = normalize_url(url)
    started = time.perf_counter()
    with httpx.Client(timeout=15, headers={"User-Agent": UA}, follow_redirects=False) as client:
        for _ in range(6):
            _assert_public(url)
            try:
                r = client.get(url)
            except httpx.ConnectError:
                if url.startswith("https://"):
                    url = "http://" + url[len("https://"):]
                    continue
                raise FetchError("Could not connect to the website")
            except httpx.HTTPError as e:
                raise FetchError(f"Request failed: {e.__class__.__name__}") from e
            if r.is_redirect and r.headers.get("location"):
                url = urljoin(url, r.headers["location"])
                continue
            if r.status_code >= 400:
                raise FetchError(f"Website answered with status {r.status_code}")
            body = r.content[:MAX_BYTES]
            elapsed = time.perf_counter() - started
            return str(r.url), body.decode(r.encoding or "utf-8", errors="replace"), len(r.content), elapsed, \
                str(r.url).startswith("https://")
    raise FetchError("Too many redirects")


PLATFORMS = {
    "WordPress": ["wp-content", "wp-includes"],
    "Wix": ["wix.com", "_wixCssImports", "wixstatic"],
    "Squarespace": ["squarespace"],
    "Shopify": ["cdn.shopify.com", "shopify"],
    "Webflow": ["webflow"],
    "Next.js": ["__NEXT_DATA__", "/_next/"],
    "React": ["data-reactroot", "react-dom"],
}


def analyze_html(html: str, final_url: str, size: int, seconds: float, https_ok: bool) -> dict:
    soup = BeautifulSoup(html, "html.parser")
    text = soup.get_text(" ", strip=True)
    low = html.lower()
    title = (soup.title.string or "").strip() if soup.title and soup.title.string else ""
    desc_tag = soup.find("meta", attrs={"name": re.compile("^description$", re.I)})
    description = (desc_tag.get("content") or "").strip() if desc_tag else ""
    years = [int(y) for y in re.findall(r"(?:©|&copy;|copyright)\s*(?:\d{4}\s*[-–]\s*)?((?:19|20)\d{2})", html, re.I)]
    copyright_year = max(years) if years else None
    emails = sorted({m.lower() for m in re.findall(r"mailto:([A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,})", html)})
    platform = next((name for name, marks in PLATFORMS.items() if any(m.lower() in low for m in marks)), "")
    forms = soup.find_all("form")
    has_contact_form = any(f.find("input", attrs={"type": "email"}) or f.find("textarea") for f in forms)
    signals = {
        "final_url": final_url,
        "https": https_ok,
        "load_seconds": round(seconds, 2),
        "page_kb": round(size / 1024),
        "mobile_viewport": bool(soup.find("meta", attrs={"name": re.compile("^viewport$", re.I)})),
        "has_title": bool(title),
        "has_description": bool(description),
        "copyright_year": copyright_year,
        "platform": platform,
        "has_contact_form": bool(has_contact_form),
        "has_booking": any(k in low for k in ("calendly.com", "cal.com", "book now", "book an appointment", "booking")),
        "has_shop": any(k in low for k in ("add to cart", "cart", "checkout", "shopify")),
        "has_blog": bool(soup.find("a", href=re.compile(r"/blog|/news|/articles", re.I))),
        "has_analytics": any(k in low for k in ("googletagmanager", "gtag(", "plausible", "analytics")),
        "emails": emails[:5],
        "words": len(text.split()),
        "images_without_alt": sum(1 for i in soup.find_all("img") if not i.get("alt")),
    }
    return {"title": title[:300], "description": description[:1000], "signals": signals,
            "opportunities": opportunities(signals), "text": text[:8000],
            "content_hash": hashlib.sha256(text.encode()).hexdigest()}


def opportunities(s: dict) -> list[str]:
    out = []
    if not s["https"]:
        out.append("Site is not served over HTTPS. Browsers mark it as not secure.")
    if not s["mobile_viewport"]:
        out.append("No mobile viewport tag, so the site likely renders poorly on phones.")
    if s["load_seconds"] > 3:
        out.append(f"Slow first response ({s['load_seconds']}s). A faster build could reduce bounce.")
    if s["page_kb"] > 3000:
        out.append(f"Heavy page ({s['page_kb']} KB). Images or scripts could be optimized.")
    year = s.get("copyright_year")
    if year and year < date.today().year - 1:
        out.append(f"Footer says {year}. The site may not have been updated recently.")
    if not s["has_description"]:
        out.append("Missing meta description, which hurts how the site appears in search results.")
    if not s["has_contact_form"] and not s["has_booking"]:
        out.append("No contact form or booking flow found. Visitors have no easy way to get in touch.")
    if s["images_without_alt"] > 5:
        out.append(f"{s['images_without_alt']} images have no alt text (accessibility and SEO).")
    if s["platform"] in ("Wix", "Squarespace") and s["has_shop"]:
        out.append(f"Shop runs on {s['platform']}; a custom storefront could be an upgrade path as they grow.")
    return out
