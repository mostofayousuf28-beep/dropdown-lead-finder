"""Quick, free website audit. Gives an 'opportunity score' 0-100:
higher = weaker web presence = better lead for a new website."""
import datetime as dt
import re
import time
from urllib.parse import urljoin, urlparse

import requests

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")

SOCIAL_ONLY = ("facebook.com", "fb.com", "instagram.com", "linktr.ee", "business.site",
               "wa.me", "whatsapp.com", "tiktok.com", "youtube.com", "google.com/maps",
               "maps.app.goo.gl", "goo.gl", "x.com", "twitter.com", "linkedin.com")

BUILDERS = {
    "wix": "Wix", "blogspot": "Blogger", "wordpress.com": "WordPress.com free site",
    "weebly": "Weebly", "godaddysites": "GoDaddy builder", "jimdo": "Jimdo",
    "sites.google": "Google Sites", "webnode": "Webnode", "site123": "SITE123",
    "strikingly": "Strikingly", "yolasite": "Yola", "000webhost": "free hosting",
}

GENERIC_PREFIXES = {
    "info", "help", "support", "contact", "hello", "hi", "admin", "sales", "office",
    "enquiry", "enquiries", "inquiry", "inquiries", "mail", "booking", "bookings",
    "reservation", "reservations", "team", "noreply", "no-reply", "service", "services",
    "customercare", "care", "marketing", "hr", "career", "careers", "jobs", "accounts",
    "billing", "order", "orders", "shop", "store", "general", "reception", "feedback",
    "webmaster", "media", "press", "partners",
}

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


def is_generic_email(email):
    local = email.split("@")[0].lower()
    local = re.sub(r"[\d._-]+$", "", local)
    return local in GENERIC_PREFIXES


def clean_url(url):
    if not url or not isinstance(url, str):
        return None
    url = url.strip()
    if url.lower() in ("null", "none", "n/a", "-", ""):
        return None
    if not url.startswith(("http://", "https://")):
        url = "http://" + url
    return url


def is_social_only(url):
    u = (url or "").lower()
    return any(s in u for s in SOCIAL_ONLY)


def _fetch(url, timeout=15):
    t0 = time.time()
    r = requests.get(url, headers={"User-Agent": UA}, timeout=timeout, allow_redirects=True)
    return r, time.time() - t0


def audit(url):
    """Returns dict: status, score, issues[list], emails[list], final_url."""
    url = clean_url(url)
    if not url:
        return {"status": "No website", "score": 90, "issues": ["No website found"],
                "emails": [], "final_url": ""}
    if is_social_only(url):
        return {"status": "Social page only", "score": 88,
                "issues": ["Only a social/maps page, no own website"], "emails": [], "final_url": url}

    issues, score = [], 0
    try:
        r, secs = _fetch(url)
    except requests.exceptions.SSLError:
        try:
            r, secs = _fetch(url.replace("https://", "http://"))
            issues.append("Broken SSL certificate")
            score += 25
        except Exception:  # noqa: BLE001
            return {"status": "Website down", "score": 85, "issues": ["Website not loading (SSL error)"],
                    "emails": [], "final_url": url}
    except Exception:  # noqa: BLE001
        r = None
        host = urlparse(url).netloc
        alt = url.replace(host, host[4:] if host.startswith("www.") else "www." + host, 1)
        for u in (alt, alt.replace("http://", "https://", 1)):
            try:
                r, secs = _fetch(u, timeout=20)
                break
            except Exception:  # noqa: BLE001
                continue
        if r is None:
            return {"status": "Website down", "score": 85, "issues": ["Website not loading"],
                    "emails": [], "final_url": url}

    if r.status_code in (401, 403, 406, 429, 503):
        # bot protection on our server, not proof of a bad site: can't judge
        return {"status": "Blocked (can't check)", "score": 0, "issues": [f"HTTP {r.status_code} to our checker"],
                "emails": [], "final_url": r.url}
    if r.status_code >= 400:
        return {"status": f"Website error {r.status_code}", "score": 85,
                "issues": [f"Website returns HTTP {r.status_code}"], "emails": [], "final_url": r.url}

    html = r.text or ""
    low = html.lower()
    final = r.url

    if final.startswith("http://"):
        issues.append("No HTTPS (shows 'Not secure')"); score += 20
    if 'name="viewport"' not in low and "name='viewport'" not in low and "name=viewport" not in low:
        issues.append("Not mobile friendly (no viewport)"); score += 20
    if secs > 6:
        issues.append("Very slow to load"); score += 20
    elif secs > 3:
        issues.append("Slow to load"); score += 10
    if len(r.content) > 3_000_000:
        issues.append("Heavy homepage"); score += 5
    for key, label in BUILDERS.items():
        if key in final.lower() or f"{key}." in low[:20000]:
            issues.append(f"Built on {label}"); score += 12
            break
    years = [int(y) for y in re.findall(r"(?:©|&copy;|copyright)\s*(?:\d{4}\s*[-–]\s*)?(20\d{2}|19\d{2})", low)]
    this_year = dt.date.today().year
    if years and max(years) <= this_year - 3:
        issues.append(f"Copyright year {max(years)} (looks unmaintained)"); score += 15
    if re.search(r"<marquee|<blink|<font |\.swf|jquery[-.]1\.\d|bgcolor=", low):
        issues.append("Outdated code (old HTML/jQuery)"); score += 12
    if low.count("<table") >= 4 and "<div" not in low[:5000]:
        issues.append("Table-based old layout"); score += 10
    if "<title>" not in low or re.search(r"<title>\s*(home|untitled|index)?\s*</title>", low):
        issues.append("Missing/weak page title"); score += 5
    if 'name="description"' not in low:
        issues.append("No meta description (weak SEO)"); score += 5
    if 'property="og:image"' not in low:
        issues.append("No social share image"); score += 3
    if len(re.sub(r"<[^>]+>", " ", low).split()) < 120:
        issues.append("Very little content"); score += 10
    if not re.search(r"wa\.me|whatsapp|tel:|<form", low):
        issues.append("No clear contact/WhatsApp/booking action"); score += 8

    emails = set(EMAIL_RE.findall(html))
    texts = [visible_text(html)[:1200]]
    for path in ("/contact", "/contact-us", "/about", "/about-us", "/team"):
        try:
            rr, _ = _fetch(urljoin(final, path), timeout=8)
            if rr.status_code < 400 and rr.url.rstrip("/") != final.rstrip("/"):
                emails.update(EMAIL_RE.findall(rr.text or ""))
                texts.append(f"--- {path} ---\n" + visible_text(rr.text or "")[:1000])
        except Exception:  # noqa: BLE001
            pass
    emails = sorted(e for e in emails if not e.lower().endswith((".png", ".jpg", ".webp", ".gif", ".svg"))
                    and "example." not in e.lower() and "sentry" not in e.lower())

    status = "Weak website" if score >= 35 else "Decent website"
    return {"status": status, "score": min(score, 100), "issues": issues or ["Looks OK"],
            "emails": emails[:6], "final_url": final, "text": "\n".join(texts)[:3500]}


def visible_text(html):
    html = re.sub(r"(?is)<(script|style|noscript|svg)[^>]*>.*?</\1>", " ", html or "")
    html = re.sub(r"(?s)<[^>]+>", " ", html)
    html = re.sub(r"&nbsp;|&amp;|&#\d+;", " ", html)
    return re.sub(r"\s+", " ", html).strip()


def is_live(url):
    """True if the URL loads (used to drop made-up inspiration links)."""
    try:
        r, _ = _fetch(url, timeout=12)
        return r.status_code < 400 and not is_social_only(r.url)
    except Exception:  # noqa: BLE001
        return False


def domain_of(url):
    url = clean_url(url)
    if not url or is_social_only(url):
        return ""
    host = urlparse(url).netloc.lower()
    return host[4:] if host.startswith("www.") else host
