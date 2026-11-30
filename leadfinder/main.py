"""Dropdown Digital — daily website lead finder.

Run:  python -m leadfinder.main            (writes to Google Sheet)
      python -m leadfinder.main --dry-run  (writes CSV to output/, no sheet)
"""
import argparse
import csv
import datetime as dt
import logging
import os
import random
import re
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

from . import audit as auditor
from . import prompts
from .gemini import Gemini
from .search import Search, fmt
from .sheet import HEADERS, Sheet, norm

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("leadfinder")
# NOTE: logs never print contact details (Actions logs of a public repo are public).

ROOT = Path(__file__).resolve().parent.parent
PERSONAL_FIELDS = ("personal_email", "direct_phone", "linkedin")
CONTACT_FIELDS = PERSONAL_FIELDS + ("generic_email", "business_phone", "facebook", "instagram", "phone")


def val(x):
    if x is None:
        return ""
    if isinstance(x, list):
        return "\n".join(str(i) for i in x if i)
    s = str(x).strip()
    return "" if s.lower() in ("null", "none", "n/a", "unknown", "not found") else s


def num(x):
    try:
        return int(float(str(x).replace(",", "").strip() or 0))
    except ValueError:
        m = __import__("re").search(r"\d[\d,]*", str(x))
        return int(m.group().replace(",", "")) if m else 0


PREMIUM_AREAS = ("gulshan", "banani", "baridhara", "bashundhara", "dhanmondi", "dohs", "niketan",
                 "lalmatia", "uttara", "baily road", "purbachal")


def truthy(x):
    return str(x).strip().lower() in ("true", "yes", "1")


_NUM = r"(\d{1,3}(?:[,.]\d{3})+|\d+(?:\.\d+)?)\s*([kKmM])?"


def _to_int(n, unit):
    v = float(n.replace(",", "")) if n.count(".") <= 1 and "," not in n[-3:] else float(n.replace(",", "").replace(".", ""))
    if unit and unit.lower() == "k":
        v *= 1000
    elif unit and unit.lower() == "m":
        v *= 1_000_000
    return int(v)


def size_from_text(text):
    """Largest follower/like count and review count mentioned in search snippets."""
    fol = [_to_int(n, u) for n, u in re.findall(_NUM + r"\s*(?:followers|likes|people like this|people follow)", text, re.I)]
    rev = [_to_int(n, u) for n, u in re.findall(_NUM + r"\s*(?:\+\s*)?(?:google\s+)?(?:reviews|ratings|recommend)", text, re.I)]
    return (max(fol) if fol else 0), (max(rev) if rev else 0)


def budget_score(c, e):
    """Evidence-based 1-10 score: starts at 4, each real size signal adds points."""
    score, signs = 4, []
    sf, sr = size_from_text(c.get("_evidence", ""))
    f = max(num(e.get("followers")), sf)
    r = max(num(e.get("reviews")), sr)
    b = num(e.get("branches"))
    e["followers"], e["reviews"] = f, r
    if f >= 20000:
        score += 2; signs.append(f"{f:,} followers")
    elif f >= 5000:
        score += 1; signs.append(f"{f:,} followers")
    if r >= 200:
        score += 2; signs.append(f"{r} reviews")
    elif r >= 40:
        score += 1; signs.append(f"{r} reviews")
    if b >= 2:
        score += 1; signs.append(f"{b} branches")
    if truthy(e.get("premium")):
        score += 1; signs.append("premium")
    place = f"{c.get('area', '')} {c.get('slot_place', '')}".lower()
    if any(a in place for a in PREMIUM_AREAS):
        score += 1; signs.append("premium area")
    if c.get("website") and c["audit"]["status"] not in ("No website", "Social page only"):
        score += 1; signs.append("already paid for a site once")
    if truthy(e.get("home_based")):
        score -= 3; signs.append("home-based")
    return max(1, min(score, 10)), signs or ["no size signals found"]


# ---------------------------------------------------------------- planning
class Planner:
    def __init__(self, cfg, rng):
        self.cfg, self.rng = cfg, rng
        self.niches = list(cfg["niches"])
        rng.shuffle(self.niches)
        self.ni = 0
        self.markets = list(cfg["intl_markets"])
        rng.shuffle(self.markets)
        self.mi = 0

    def niche(self):
        n = self.niches[self.ni % len(self.niches)]
        self.ni += 1
        return n

    def bd_slot(self):
        places = self.cfg["bd_places"]
        p = self.rng.choices(places, weights=[x.get("weight", 1) for x in places])[0]
        area = self.rng.choice(p["areas"]) + ", " if p.get("areas") else ""
        return {"market": "BD", "place": f"{area}{p['city']}, Bangladesh", "niche": self.niche()}

    def intl_slot(self):
        m = self.markets[self.mi % len(self.markets)]
        self.mi += 1
        return {"market": "INTL", "place": self.rng.choice(m["places"]), "niche": self.niche()}


# ---------------------------------------------------------------- pipeline
class Finder:
    def __init__(self, cfg, gem, seen_keys, seen_domains, seen_names, search=None):
        self.cfg, self.g = cfg, gem
        self.s = search or Search()
        self.keys, self.domains = set(seen_keys), set(seen_domains)
        self.exclude = list(seen_names)[-80:]
        self.min_score = cfg["daily"]["min_opportunity_score"]

    def is_dup(self, c):
        k = norm(c.get("name")) + "|" + norm(c.get("country"))
        d = auditor.domain_of(c.get("website"))
        return (not norm(c.get("name"))) or k in self.keys or (d and d in self.domains)

    def remember(self, c):
        self.keys.add(norm(c.get("name")) + "|" + norm(c.get("country")))
        d = auditor.domain_of(c.get("website"))
        if d:
            self.domains.add(d)
        self.exclude.append(c.get("name", ""))

    def discover(self, slot):
        q1 = f"{slot['niche']} in {slot['place']}"
        q2 = f"{slot['niche']} {slot['place']} facebook page"
        seen, results = set(), []
        for r in self.s.query(q1, 10) + self.s.query(q2, 8):
            if r["url"] not in seen:
                seen.add(r["url"])
                results.append(r)
        if not results:
            log.warning("No search results for %s / %s", slot["niche"], slot["place"])
            return []
        prompt = prompts.DISCOVER.format(
            agency=self.cfg["sender"]["agency"], n=self.cfg["daily"]["candidates_per_search"],
            niche=slot["niche"], place=slot["place"], results=fmt(results, 5000),
            exclude=", ".join(x for x in self.exclude[-60:] if x) or "none")
        try:
            items = self.g.ask_json(prompt, expect=list)
        except Exception as e:  # noqa: BLE001
            log.warning("Discovery failed for %s / %s: %s", slot["niche"], slot["place"], e)
            return []
        out = []
        for c in items:
            if not isinstance(c, dict):
                continue
            c = {k: val(v) for k, v in c.items()}
            if not c.get("country"):
                c["country"] = slot["place"].split(",")[-1].strip()
            if not c.get("city"):
                c["city"] = slot["place"].split(",")[-2].strip() if "," in slot["place"] else ""
            c.update(market=slot["market"], niche=slot["niche"], slot_place=slot["place"])
            if not self.is_dup(c):
                out.append(c)
        return out

    def enrich(self, c):
        """Search the business, find its official links + decision maker, then audit its site."""
        name, city = c.get("name", ""), c.get("city", "")
        results = self.s.query(f'"{name}" {city}', 8)
        results += self.s.query(f'"{name}" owner OR founder OR CEO OR "managing director"', 6)
        results += self.s.query(f'"{name}" {city} phone OR contact OR email', 5)
        results += self.s.query(f'"{name}" {city} facebook followers reviews', 5)
        c["_evidence"] = " ".join(f"{r['title']} {r['snippet']}" for r in results) + " " + c.get("activity_signals", "")
        a = auditor.audit(c.get("website")) if c.get("website") else None
        prompt = prompts.ENRICH.format(
            name=name, category=c.get("category") or c["niche"], area=c.get("area") or "-",
            city=city or "-", country=c.get("country"), website=c.get("website") or "unknown",
            facebook=c.get("facebook") or "unknown", results=fmt(results, 4500),
            site_text=(a or {}).get("text", "") or "(none)",
            site_emails=", ".join((a or {}).get("emails", [])) or "none")
        try:
            e = self.g.ask_json(prompt, expect=dict)
        except Exception as ex:  # noqa: BLE001
            log.warning("Enrichment failed: %s", ex)
            e = {}
        e = {k: (val(v) if k != "sources" else v) for k, v in e.items()}

        # adopt a newly found official website and audit it
        site = e.get("website")
        if site and not auditor.is_social_only(site) and auditor.domain_of(site) != auditor.domain_of(c.get("website")):
            c["website"] = site
            a = auditor.audit(site)
        if a is None:
            a = auditor.audit(c.get("website"))
        c["audit"] = a

        pe = e.get("personal_email", "")
        if pe and auditor.is_generic_email(pe):
            e["generic_email"] = e.get("generic_email") or pe
            e["personal_email"] = ""
        site_personal = [m for m in a["emails"] if not auditor.is_generic_email(m)]
        site_generic = [m for m in a["emails"] if auditor.is_generic_email(m)]
        if not e.get("personal_email") and site_personal:
            e["personal_email"] = site_personal[0]
        if not e.get("generic_email") and site_generic:
            e["generic_email"] = site_generic[0]
        for k in ("facebook", "instagram"):
            if not e.get(k) and c.get(k):
                e[k] = c[k]
        c["enrich"] = e
        return e

    @staticmethod
    def has_personal(e):
        return any(e.get(f) for f in PERSONAL_FIELDS)

    @staticmethod
    def contactable(e):
        return any(e.get(f) for f in CONTACT_FIELDS)

    def qualifies(self, c):
        """All checks a lead must pass. Sets c['why'] to the reason it passed or failed."""
        e, a, q = c.get("enrich", {}), c["audit"], self.cfg.get("qualify", {})
        if self.is_dup(c):
            c["why"] = "duplicate"; return False
        if a["score"] < self.min_score:
            c["why"] = f"website OK or unknown ({a['status']})"; return False
        if a["status"] == "No website" and str(e.get("has_own_website", "")).lower() == "true":
            c["why"] = "may already have a website"; return False
        budget, signs = budget_score(c, e)
        e["budget_score"] = budget
        evidence = [x for x in signs if x not in ("premium area", "no size signals found")]
        if budget < q.get("min_budget_score", 0) or not evidence:
            c["why"] = f"low budget {budget}/10" + ("" if evidence else " (no proof of size)"); return False
        followers = num(e.get("followers"))
        if q.get("min_followers") and 0 < followers < q["min_followers"]:
            c["why"] = f"only {followers} followers"; return False
        has_line = any(e.get(f) for f in ("personal_email", "direct_phone", "generic_email", "business_phone"))
        if q.get("require_phone_or_email") and not has_line:
            c["why"] = "no phone or email"; return False
        if not self.contactable(e):
            c["why"] = "no contact"; return False
        c["why"] = f"budget {budget}/10 ({', '.join(signs)})"
        return True

    def pitch(self, c):
        e = c.get("enrich", {})
        lead = dict(c, decision_maker=e.get("decision_maker"), role=e.get("role"))
        s = self.cfg["sender"]
        prompt = prompts.PITCH.format(
            agency=s["agency"], website=s["website"], sender=s["name"],
            lead=prompts.lead_json(lead), issues="; ".join(c["audit"]["issues"]),
            language=self.cfg["dm_language"][c["market"]])
        try:
            p = self.g.ask_json(prompt, expect=dict, temperature=0.7)
        except Exception as ex:  # noqa: BLE001
            log.warning("Pitch failed: %s", ex)
            p = {}
        insp = p.pop("inspiration", None) or []
        p = {k: val(v) for k, v in p.items()}
        live = []
        for item in insp if isinstance(insp, list) else []:
            if not isinstance(item, dict):
                continue
            url = auditor.clean_url(item.get("url"))
            if url and auditor.is_live(url):
                live.append(url + (" | " + val(item.get("why")) if item.get("why") else ""))
            if len(live) == 2:
                break
        p["inspiration"] = "\n".join(live)
        c["pitch"] = p

    def pick_from_slot(self, cands, reserve):
        """Enrich up to 3 candidates; take the first with a personal contact,
        else the best contactable one. Other good ones go to the reserve."""
        good = []
        for c in cands[: self.cfg["daily"].get("enrich_per_search", 3)]:
            if self.is_dup(c):
                continue
            e = self.enrich(c)
            if not self.qualifies(c):
                log.info("    skipped a candidate: %s", c.get("why"))
                continue
            if self.has_personal(e):
                reserve.extend(good)
                return c
            good.append(c)
        if not good:
            return None
        good.sort(key=lambda c: (num(c["enrich"].get("budget_score")), c["audit"]["score"]), reverse=True)
        reserve.extend(good[1:])
        return good[0]


def to_row(c, today):
    a, e, p = c["audit"], c.get("enrich", {}), c.get("pitch", {})
    direct = " / ".join(x for x in (e.get("direct_phone"), e.get("whatsapp")) if x)
    generic = " / ".join(x for x in (e.get("generic_email"), e.get("business_phone")) if x)
    sources = e.get("sources") or []
    if isinstance(sources, str):
        sources = [sources]
    sources = [s for s in sources if s][:5]
    if c.get("google_maps"):
        sources.append(c["google_maps"])
    area = ", ".join(dict.fromkeys(x.strip() for x in (c.get("area"), c.get("city")) if x and x.strip()))
    if c.get("area") and c.get("city") and c["city"].lower() in c["area"].lower():
        area = c["area"]
    row = {
        "Date": today.isoformat(), "Market": "Bangladesh" if c["market"] == "BD" else "International",
        "Country": c.get("country", ""), "City / Area": area, "Niche": c["niche"],
        "Business": c.get("name", ""), "Website status": a["status"],
        "Website": c.get("website") or a.get("final_url", ""), "Opportunity score": a["score"],
        "Website issues": "; ".join(a["issues"]), "Decision maker": e.get("decision_maker", ""),
        "Role": e.get("role", ""), "Personal email": e.get("personal_email", ""),
        "Direct phone / WhatsApp": direct, "LinkedIn": e.get("linkedin", ""),
        "Facebook": e.get("facebook", ""), "Instagram": e.get("instagram", ""),
        "Generic email / phone": generic,
        "Contact confidence": e.get("confidence", "") + (" (no personal contact found)" if not Finder.has_personal(e) else ""),
        "Activity signals": c.get("activity_signals", ""), "Pitch angle": p.get("pitch_angle", ""),
        "DM draft": p.get("dm", ""), "Email subject": p.get("email_subject", ""),
        "Email body": p.get("email_body", ""), "Demo site idea": p.get("demo_idea", ""),
        "Inspiration site": p.get("inspiration", ""),
        "Sources": "\n".join(sources), "Status": "New", "Notes": e.get("notes", ""),
        "Budget score": num(e.get("budget_score")), "Why qualified": c.get("why", ""),
    }
    return [row[h] if isinstance(row[h], (int, float)) else str(row[h])[:49000] for h in HEADERS]


def run(args):
    cfg = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
    today = dt.datetime.now(ZoneInfo("Asia/Dhaka")).date()
    rng = random.Random(today.isoformat() + os.environ.get("RUN_SALT", ""))
    need = {"BD": args.bd if args.bd is not None else cfg["daily"]["bd_count"],
            "INTL": args.intl if args.intl is not None else cfg["daily"]["intl_count"]}

    sheet = None
    if args.dry_run:
        keys, domains, names = set(), set(), []
    else:
        sheet = Sheet()
        keys, domains, names = sheet.seen()
    log.info("Already in sheet: %d leads", len(names))

    g = Gemini()
    f = Finder(cfg, g, keys, domains, names)
    planner = Planner(cfg, rng)
    found = {"BD": [], "INTL": []}
    reserve = []

    for rnd in range(1 + cfg["daily"]["max_extra_rounds"]):
        slots = [planner.bd_slot() for _ in range(need["BD"] - len(found["BD"]))]
        slots += [planner.intl_slot() for _ in range(need["INTL"] - len(found["INTL"]))]
        if not slots:
            break
        log.info("Round %d: %d searches", rnd + 1, len(slots))
        for s in slots:
            if len(found[s["market"]]) >= need[s["market"]]:
                continue
            cands = [c for c in f.discover(s) if not f.is_dup(c)]
            log.info("  %s | %s | %s -> %d candidates", s["market"], s["niche"], s["place"], len(cands))
            c = f.pick_from_slot(cands, reserve) if cands else None
            if c:
                f.remember(c)
                found[s["market"]].append(c)
        # fill gaps from leftovers only on the last round, so new niches are searched first
        if rnd < cfg["daily"]["max_extra_rounds"] and not all(len(found[m]) >= need[m] for m in need):
            continue
        for market in ("BD", "INTL"):
            used = {c["niche"] for c in found[market]}
            # keep the daily niche mix: leftovers from a niche we already have go last
            pool = sorted((c for c in reserve if c["market"] == market and not f.is_dup(c)),
                          key=lambda c: (c["niche"] in used, -c["audit"]["score"]))
            for c in pool:
                if len(found[market]) >= need[market]:
                    break
                if f.qualifies(c):
                    f.remember(c)
                    found[market].append(c)
            reserve = [c for c in reserve if not f.is_dup(c)]
        if all(len(found[m]) >= need[m] for m in need):
            break

    leads = found["BD"] + found["INTL"]
    log.info("Writing pitches for %d leads", len(leads))
    for c in leads:
        f.pitch(c)
    rows = [to_row(c, today) for c in leads]

    note = "" if all(len(found[m]) >= need[m] for m in need) else "Fewer leads than target today"
    if args.dry_run:
        out = ROOT / "output"
        out.mkdir(exist_ok=True)
        path = out / f"leads-{today.isoformat()}.csv"
        with path.open("w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(HEADERS)
            w.writerows(rows)
        log.info("Dry run: saved %s", path)
    else:
        sheet.append(rows)
        sheet.log_run([today.isoformat(), len(found["BD"]), len(found["INTL"]), g.calls, note])
    log.info("Done: %d BD + %d international leads, %d Gemini calls, search %s",
             len(found["BD"]), len(found["INTL"]), g.calls, f.s.stats)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write(f"### {today}: {len(found['BD'])} BD + {len(found['INTL'])} international leads added\n")
    return 0 if leads else 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true", help="save CSV in output/ instead of the sheet")
    ap.add_argument("--bd", type=int, help="override Bangladesh lead count")
    ap.add_argument("--intl", type=int, help="override international lead count")
    sys.exit(run(ap.parse_args()))


if __name__ == "__main__":
    main()
