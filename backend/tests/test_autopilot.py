"""Autopilot: discovery sources, crypto/waitlist research, the find → research → draft pipeline, batch approval."""
import time

from app.db import SessionLocal
from app.models import Lead, Message
from app.services import discovery, pipeline, research

WAITLIST_DAPP = """<html><head><title>Orbit Finance</title><meta name="viewport" content="width=device-width">
<meta name="description" content="Yield vaults on Solana"></head><body>
<h1>Orbit: on-chain yield vaults</h1><p>Connect wallet soon. Built on Solana with audited smart contracts.</p>
<form><input type="email" placeholder="you@mail.com"><button>Join the waitlist</button></form>
<a href="https://x.com/orbitfi">X</a> <a href="https://t.me/orbitfi_chat">Telegram</a>
<a href="/contact">Contact</a> <footer>© 2026 Orbit</footer></body></html>"""
CONTACT_PAGE = "<html><body>Reach the team: founders@orbit.fi or press@2x.png</body></html>"

HIRING_POST = ('Chainly | Senior Solidity / Web3 Engineer | REMOTE | Contract<p>We build DeFi tooling on Ethereum. '
               'Email jobs@chainly.xyz or visit <a href="https://chainly.xyz">https://chainly.xyz</a></p>')
OTHER_POST = 'Bakery Co | Backend Engineer | NYC<p>Python and Postgres. <a href="https://bakery.example">site</a></p>'


def fake_fetch(url):
    page = CONTACT_PAGE if "contact" in url else WAITLIST_DAPP
    return url, page, len(page), 0.4, True


def test_research_finds_waitlist_crypto_email_and_socials(monkeypatch):
    monkeypatch.setattr(research, "fetch", fake_fetch)
    r = research.analyze_html(WAITLIST_DAPP, "https://orbit.fi/", 900, 0.4, True)
    s = r["signals"]
    assert s["waitlist"] and not s["has_referral"] and s["web3"] and not s["has_docs"]
    assert s["socials"] == {"x": "https://x.com/orbitfi", "telegram": "https://t.me/orbitfi_chat"}
    assert any("referral" in o for o in r["opportunities"])
    assert r["contact_pages"] == ["https://orbit.fi/contact"]
    # Junk like retina image names is never treated as an email.
    assert research.find_email_on_pages(r["contact_pages"], "orbit.fi") == ["founders@orbit.fi"]


def test_hn_hiring_filters_by_keyword(monkeypatch):
    def fake(url, params=None):
        if "search_by_date" in url:
            return {"hits": [{"title": "Ask HN: Who is hiring? (December 2026)", "objectID": "1"}]}
        return {"children": [{"id": 11, "text": HIRING_POST}, {"id": 12, "text": OTHER_POST}]}

    monkeypatch.setattr(discovery, "_get_json", fake)
    out = discovery.hn_hiring(["solidity", "web3", "defi"])
    assert len(out) == 1
    c = out[0]
    assert c["company"] == "Chainly" and c["email"] == "jobs@chainly.xyz" and c["website"] == "https://chainly.xyz"
    assert c["source_detail"].endswith("id=11")


def test_defillama_keeps_new_small_projects(monkeypatch):
    now = time.time()
    monkeypatch.setattr(discovery, "_get_json", lambda url, params=None: [
        {"name": "Orbit", "url": "https://orbit.fi", "twitter": "orbitfi", "category": "Yield", "chains": ["Solana"],
         "tvl": 120_000, "listedAt": now - 5 * 86400, "slug": "orbit"},
        {"name": "Giant", "url": "https://giant.fi", "category": "Dexes", "tvl": 9e9, "listedAt": now - 86400},
        {"name": "Old", "url": "https://old.fi", "category": "Dexes", "tvl": 1000, "listedAt": now - 400 * 86400},
    ])
    out = discovery.defillama(days=45, max_tvl=5_000_000)
    assert [c["company"] for c in out] == ["Orbit"] and out[0]["socials"]["x"] == "https://x.com/orbitfi"


def test_url_list_skips_duplicates_and_social_sites():
    out = discovery.url_list("orbit.fi\nhttps://www.orbit.fi/about, https://x.com/someone  chainly.xyz")
    assert [c["website"] for c in out] == ["https://orbit.fi", "https://chainly.xyz"]


def test_autopilot_finds_researches_and_drafts(client, monkeypatch):
    monkeypatch.setattr(research, "fetch", fake_fetch)
    monkeypatch.setattr(discovery, "_get_json", lambda url, params=None: (
        {"hits": [{"title": "Ask HN: Who is hiring? (December 2026)", "objectID": "1"}]} if "search_by_date" in url
        else {"children": [{"id": 11, "text": HIRING_POST}]}))
    db = SessionLocal()
    summary = pipeline.run_autopilot(db, pasted="https://orbit.fi", sources=["hn_hiring"])
    db.close()
    assert summary["state"] == "done" and summary["added"] == 2 and summary["researched"] == 2
    leads = {lead["company"]: lead for lead in client.get("/api/leads").json()["leads"]}
    orbit = leads["orbit.fi"]
    assert orbit["email"] == "founders@orbit.fi" and orbit["socials"]["x"] == "https://x.com/orbitfi"
    assert orbit["status"] == "qualified"
    # Drafts wait for approval; nothing was sent.
    pending = [a for a in client.get("/api/approvals").json() if a["kind"] == "message"]
    assert len(pending) == summary["drafted"] >= 1
    assert all(a["message"]["status"] == "needs_review" for a in pending)
    # Running again doesn't add the same companies twice.
    db = SessionLocal()
    again = pipeline.run_autopilot(db, pasted="https://orbit.fi", sources=["hn_hiring"])
    db.close()
    assert again["added"] == 0
    assert client.get("/api/autopilot").json()["last_run"]["state"] == "done"


def test_approve_all_first_emails(client, monkeypatch):
    monkeypatch.setattr(research, "fetch", fake_fetch)
    for site in ("orbit.fi", "nova.fi"):
        lead = client.post("/api/leads", json={"company": site, "website": site, "email": f"hi@{site}"}).json()
        client.post(f"/api/leads/{lead['id']}/research")
        assert client.post(f"/api/leads/{lead['id']}/draft").status_code == 200
    r = client.post("/api/approvals/approve-all", json={}).json()
    # Gmail isn't connected, so approved emails wait to be sent by hand (counted as queued).
    assert r["queued"] == 2 and r["skipped"] == 0
    db = SessionLocal()
    assert db.query(Message).filter(Message.status == "needs_review").count() == 0
    db.close()


def test_dm_draft_without_ai(client, monkeypatch):
    monkeypatch.setattr(research, "fetch", fake_fetch)
    lead = client.post("/api/leads", json={"company": "Orbit", "website": "orbit.fi"}).json()
    client.post(f"/api/leads/{lead['id']}/research")
    r = client.post(f"/api/leads/{lead['id']}/dm").json()
    assert "Orbit" in r["text"] and r["socials"]["telegram"].startswith("https://t.me/")


def test_missing_columns_are_added():
    from sqlalchemy import inspect, text
    from app.db import add_missing_columns, engine
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE IF NOT EXISTS leads_probe (id INTEGER PRIMARY KEY)"))
    add_missing_columns()  # must not fail on tables that already match
    assert "socials" in {c["name"] for c in inspect(engine).get_columns("leads")}
    db = SessionLocal()
    assert db.query(Lead).count() >= 0
    db.close()


# ------------------------------------------------------------------ local businesses (maps)

OSM_RESPONSE = {"elements": [
    {"type": "node", "id": 1, "tags": {"name": "Mama Put Kitchen", "amenity": "restaurant", "phone": "+234 801 234 5678",
                                       "addr:street": "Admiralty Way", "addr:city": "Lagos"}},
    {"type": "node", "id": 2, "tags": {"name": "Grill House", "amenity": "restaurant", "website": "grillhouse.ng"}},
    {"type": "way", "id": 3, "tags": {"name": "Big Chain Burger", "brand:wikidata": "Q1", "amenity": "fast_food"}},
    {"type": "node", "id": 4, "tags": {"amenity": "restaurant"}},
]}


def _fake_osm(monkeypatch):
    monkeypatch.setattr(discovery, "_get_json", lambda url, params=None: [{"lat": "6.44", "lon": "3.47"}])
    monkeypatch.setattr(discovery, "_post_form", lambda url, data: OSM_RESPONSE)


def test_osm_finds_businesses_without_websites_first(monkeypatch):
    _fake_osm(monkeypatch)
    items, provider = discovery.local_businesses("restaurants", "Lekki, Lagos", 5)
    assert provider == "osm"
    assert [i["company"] for i in items] == ["Mama Put Kitchen", "Grill House"]  # chain and nameless skipped
    first = items[0]
    assert first["website"] == "" and first["phone"] == "+234 801 234 5678"
    assert first["address"] == "Admiralty Way, Lagos" and "google.com/maps" in first["maps_url"]


def test_google_places_used_when_key_saved(monkeypatch):
    class Resp:
        status_code = 200

        def json(self):
            return {"places": [
                {"id": "a", "displayName": {"text": "Sunset Realty"}, "internationalPhoneNumber": "+1 512-555-0100",
                 "rating": 4.6, "userRatingCount": 87, "googleMapsUri": "https://maps.google.com/?cid=1",
                 "businessStatus": "OPERATIONAL"},
                {"id": "b", "displayName": {"text": "Closed Homes"}, "businessStatus": "CLOSED_PERMANENTLY"},
            ]}

    sent = {}
    monkeypatch.setattr(discovery.httpx, "post", lambda url, json, timeout, headers: sent.update(headers) or Resp())
    items, provider = discovery.local_businesses("real_estate", "Austin, TX", 5, google_key="g-key")
    assert provider == "google" and sent["X-Goog-Api-Key"] == "g-key"
    assert len(items) == 1 and items[0]["place"]["reviews"] == 87


def test_local_search_scores_and_suggests_calls(client, monkeypatch):
    _fake_osm(monkeypatch)
    monkeypatch.setattr(research, "fetch", fake_fetch)
    client.put("/api/settings", json={"local.area": "Lekki, Lagos", "local.category": "restaurants"})
    db = SessionLocal()
    summary = pipeline.run_autopilot(db, sources=["maps"])
    db.close()
    assert summary["sources"]["maps"]["no_website"] == 1
    leads = {lead["company"]: lead for lead in client.get("/api/leads").json()["leads"]}
    mama = leads["Mama Put Kitchen"]
    assert mama["status"] == "qualified" and mama["phone"].startswith("+234")
    assert any("No website" in r["reason"] for r in mama["score_reasons"])
    assert summary["to_call"] >= 1
    # The same map listing is not added twice.
    db = SessionLocal()
    assert pipeline.run_autopilot(db, sources=["maps"])["added"] == 0
    db.close()
    # Call script and text message are drafted for you to use yourself.
    call = client.post(f"/api/leads/{mama['id']}/dm?channel=call").json()
    assert "OPENING" in call["text"] and "Mama Put Kitchen" in call["text"]
    text = client.post(f"/api/leads/{mama['id']}/dm?channel=text").json()
    assert "mock-up" in text["text"] and text["phone"].startswith("+234")


def test_local_search_needs_an_area(client):
    db = SessionLocal()
    summary = pipeline.run_autopilot(db, sources=["maps"])
    db.close()
    assert "area" in summary["sources"]["maps"]["error"]


def test_osm_tries_the_next_map_server_when_one_is_busy(monkeypatch):
    monkeypatch.setattr(discovery, "_get_json", lambda url, params=None: [{"lat": "6.44", "lon": "3.47"}])
    tried = []

    def flaky(url, data):
        tried.append(url)
        if len(tried) < 3:
            raise discovery.SourceError("busy")
        return OSM_RESPONSE

    monkeypatch.setattr(discovery, "_post_form", flaky)
    items, _ = discovery.local_businesses("restaurants", "Lekki, Lagos", 5)
    assert len(items) == 2 and tried[:3] == discovery.OVERPASS_SERVERS[:3]

    monkeypatch.setattr(discovery, "_post_form", lambda url, data: (_ for _ in ()).throw(discovery.SourceError("x")))
    try:
        discovery.local_businesses("restaurants", "Lekki, Lagos", 5)
        raise AssertionError("expected an error")
    except discovery.SourceError as e:
        assert "Google Places key" in str(e)


def test_geocode_accepts_my_location_coordinates(monkeypatch):
    monkeypatch.setattr(discovery, "_get_json", lambda url, params=None: (_ for _ in ()).throw(AssertionError("no")))
    assert discovery.geocode("6.4474, 3.4553") == (6.4474, 3.4553)


def test_local_search_rotates_through_saved_areas(client, monkeypatch):
    _fake_osm(monkeypatch)
    monkeypatch.setattr(research, "fetch", fake_fetch)
    client.put("/api/settings", json={"local.auto_areas": "Lekki, Lagos\nIkeja, Lagos",
                                      "local.auto_categories": ["restaurants", "salons"], "local.per_run": 2})
    db = SessionLocal()
    first = pipeline.run_autopilot(db, sources=["maps"])["sources"]["maps"]["searched"]
    second = pipeline.run_autopilot(db, sources=["maps"])["sources"]["maps"]["searched"]
    db.close()
    assert [s.split(":")[0] for s in first] == ["Restaurants in Lekki, Lagos", "Hair and beauty salons in Lekki, Lagos"]
    assert [s.split(":")[0] for s in second] == ["Restaurants in Ikeja, Lagos", "Hair and beauty salons in Ikeja, Lagos"]


DEX_PROFILE = [{"chainId": "solana", "tokenAddress": "AbcPump", "url": "https://dexscreener.com/solana/abc",
                "description": "The friendliest frog on Solana", "links": [{"type": "twitter", "url": "https://x.com/frog"},
                                                                          {"type": "telegram", "url": "https://t.me/frog"}]},
               {"chainId": "solana", "tokenAddress": "DeadCoin", "links": [{"type": "twitter", "url": "https://x.com/d"}]}]
DEX_BOOSTS = [{"chainId": "base", "tokenAddress": "0xBEEF", "totalAmount": 30,
               "links": [{"label": "Website", "url": "https://linktr.ee/beef"}, {"url": "https://beef.fun"},
                         {"type": "twitter", "url": "https://x.com/beef"}]}]


def _fake_dex(url, params=None):
    if "token-profiles" in url:
        return DEX_PROFILE
    if "token-boosts/latest" in url:
        return DEX_BOOSTS
    if "token-boosts/top" in url:
        return []
    if "/tokens/v1/solana/" in url:
        return [{"url": "https://dexscreener.com/solana/pair1", "baseToken": {"address": "AbcPump", "name": "Frog",
                 "symbol": "FROG"}, "liquidity": {"usd": 42000}, "marketCap": 900000, "pairCreatedAt": 0},
                {"url": "https://dexscreener.com/solana/pair2", "baseToken": {"address": "DeadCoin", "name": "Dead",
                 "symbol": "DED"}, "liquidity": {"usd": 300}}]
    if "/tokens/v1/base/" in url:
        return [{"url": "https://dexscreener.com/base/pair3", "baseToken": {"address": "0xbeef", "name": "Beef",
                 "symbol": "BEEF"}, "liquidity": {"usd": 80000}, "marketCap": 2_000_000}]
    raise AssertionError(url)


def test_dexscreener_finds_tokens_with_a_budget(monkeypatch):
    monkeypatch.setattr(discovery, "_get_json", _fake_dex)
    out = discovery.dexscreener(min_liquidity=10_000)
    assert [c["company"] for c in out] == ["Beef ($BEEF)", "Frog ($FROG)"]  # boosted first, dead coin skipped
    beef, frog = out
    assert beef["website"] == "https://beef.fun" and beef["details"]["boosts"] == 30  # link page skipped
    assert frog["website"] == "" and frog["socials"] == {"x": "https://x.com/frog", "telegram": "https://t.me/frog"}


def test_token_without_website_qualifies_for_a_dm(client, monkeypatch):
    monkeypatch.setattr(discovery, "_get_json", _fake_dex)
    monkeypatch.setattr(research, "fetch", fake_fetch)
    db = SessionLocal()
    summary = pipeline.run_autopilot(db, sources=["dexscreener"])
    db.close()
    assert summary["added"] == 2 and summary["to_dm"] >= 1
    frog = next(lead for lead in client.get("/api/leads").json()["leads"] if lead["company"] == "Frog ($FROG)")
    assert frog["status"] == "qualified" and frog["details"]["type"] == "token"
    dm = client.post(f"/api/leads/{frog['id']}/dm").json()["text"]
    assert "website" in dm


REMOTEOK = [{"legal": "link back"},
            {"company": "Chainly", "position": "Solidity Developer (Contract)", "tags": ["web3", "solidity"],
             "description": "<p>Build our DeFi vaults. Write to hire@chainly.xyz</p>", "url": "https://remoteok.com/j/1",
             "apply_url": "https://remoteok.com/apply/1", "salary_min": 90000, "salary_max": 120000},
            {"company": "BigBank", "position": "Senior Java Engineer", "tags": ["java"], "description": "Full-time",
             "url": "https://remoteok.com/j/2"},
            {"company": "ShopCo", "position": "React Developer", "tags": ["react"], "description": "Full time role",
             "url": "https://remoteok.com/j/3"}]
REMOTIVE = {"jobs": [{"company_name": "Lumen", "title": "Freelance Next.js developer", "url": "https://remotive.com/j/9",
                      "job_type": "freelance", "tags": ["react", "next.js"], "description": "Landing page work"}]}
WWR = """<?xml version="1.0"?><rss><channel><item><title>Nova Labs: Smart Contract Engineer</title>
<link>https://weworkremotely.com/jobs/7</link><region>Anywhere</region><type>Full-Time</type>
<description>&lt;strong&gt;URL:&lt;/strong&gt; &lt;a href="https://novalabs.io"&gt;novalabs.io&lt;/a&gt; Solidity, DeFi on Ethereum
</description></item></channel></rss>"""


def _fake_jobs(monkeypatch):
    monkeypatch.setattr(discovery, "_get_json", lambda url, params=None: REMOTEOK if "remoteok" in url else REMOTIVE)
    monkeypatch.setattr(discovery, "_get_text", lambda url: WWR)


def test_job_boards_keep_contract_and_web3_work(monkeypatch):
    _fake_jobs(monkeypatch)
    words = discovery.keyword_list("solidity, react, next.js, smart contract, java")
    items, stats = discovery.job_boards(words)
    names = [c["company"] for c in items]
    # Full-time non-crypto jobs are skipped; "smart contract" is not a contract job.
    assert "BigBank" not in names and "ShopCo" not in names
    assert set(names) == {"Chainly", "Lumen", "Nova Labs"}
    chainly = next(c for c in items if c["company"] == "Chainly")
    assert chainly["email"] == "hire@chainly.xyz" and chainly["details"]["contract"]
    assert chainly["details"]["apply_url"] == "https://remoteok.com/apply/1"
    nova = next(c for c in items if c["company"] == "Nova Labs")
    assert nova["website"] == "https://novalabs.io" and not nova["details"]["contract"] and nova["details"]["web3"]
    assert stats == {"Remote OK": 1, "Remotive": 1, "We Work Remotely": 1}
    everything, _ = discovery.job_boards(words, include_fulltime=True)
    assert {"BigBank", "ShopCo"} <= {c["company"] for c in everything}


def test_job_leads_get_an_application_draft(client, monkeypatch):
    _fake_jobs(monkeypatch)
    monkeypatch.setattr(research, "fetch", fake_fetch)
    client.put("/api/settings", json={"autopilot.job_keywords": "solidity, react, next.js, defi"})
    db = SessionLocal()
    summary = pipeline.run_autopilot(db, sources=["job_boards"])
    db.close()
    assert summary["added"] == 3 and summary["sources"]["job_boards"]["boards"]["Remotive"] == 1
    leads = {lead["company"]: lead for lead in client.get("/api/leads").json()["leads"]}
    lumen = leads["Lumen"]
    assert lumen["status"] == "qualified" and lumen["details"]["board"] == "Remotive"
    assert summary["to_apply"] >= 1
    letter = client.post(f"/api/leads/{lumen['id']}/dm?channel=apply").json()["text"]
    assert "Freelance Next.js developer" in letter and "milestone" in letter
    # A job with an email gets a first email waiting for approval, like any lead.
    assert any(a["kind"] == "message" for a in client.get("/api/approvals").json())
    db = SessionLocal()
    assert pipeline.run_autopilot(db, sources=["job_boards"])["added"] == 0
    db.close()


def test_sources_interleave_so_one_cannot_fill_the_limit():
    a = [{"n": f"a{i}"} for i in range(5)]
    b = [{"n": "b0"}]
    assert [x["n"] for x in pipeline._round_robin([a, b])][:3] == ["a0", "b0", "a1"]


def test_find_everything_and_new_settings(client):
    r = client.put("/api/settings", json={"autopilot.sources": ["dexscreener", "job_boards", "bogus"],
                                          "local.auto_categories": ["cafes", "nope"]}).json()["values"]
    assert r["autopilot.sources"] == ["dexscreener", "job_boards"] and r["local.auto_categories"] == ["cafes"]
    assert client.put("/api/settings", json={"autopilot.runs_per_day": 3}).status_code == 400
    keys = [s["key"] for s in client.get("/api/autopilot").json()["sources"]]
    assert {"dexscreener", "job_boards", "maps"} <= set(keys)
