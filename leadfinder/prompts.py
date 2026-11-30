"""Prompts sent to Gemini. Search is done by our own code; the model only reads results."""
import json

DISCOVER = """You are a lead researcher for {agency}, a web design and development agency.
Below are web search results for "{niche}" businesses in {place}.

From these results, pick up to {n} real, independent, currently operating businesses that would
benefit from a new website: they have NO website (only Facebook/Instagram/Google Maps), or their site
looks outdated, broken or very basic. We want businesses that CAN PAY for a professional website:
established, premium or growing (many followers or reviews, several branches, upscale location,
premium prices, well-known locally). Skip tiny home-based shops, single tutors/coaching centres,
roadside stalls, wholesalers of raw materials, big international chains/franchises, marketplaces,
directories/listing sites themselves, government bodies and NGOs.
Do NOT include: {exclude}

Use only names that appear in the results. Never invent names, links or details. If a result is a
"top 10" or directory page, you may take business names listed in its snippet.

SEARCH RESULTS:
{results}

Return ONLY a JSON array (no prose, no code fences). Each item:
{{"name": "", "category": "", "area": "", "city": "", "country": "",
  "website": "url or null", "facebook": "url or null", "instagram": "url or null",
  "activity_signals": "followers / reviews / branches / price level, from the results",
  "why_needs_website": "short"}}
"""

ENRICH = """Find the official links and the decision maker of this business, using ONLY the text below.

Business: {name} ({category})
Location: {area}, {city}, {country}
Known website: {website}
Known Facebook: {facebook}

SEARCH RESULTS:
{results}

TEXT FROM THEIR WEBSITE (may be empty):
{site_text}

Emails found on their website: {site_emails}

Tasks:
1. official website: the business's own domain (not Facebook, directories, marketplaces or news). null if none.
2. Facebook / Instagram page URLs if present.
3. Decision maker: owner, founder, co-founder, CEO, managing director, director, general manager or
   marketing manager, with their PERSONAL/DIRECT contact if shown: their own email, direct mobile or
   WhatsApp, LinkedIn profile URL. Generic inboxes (info@, help@, support@, contact@, hello@, sales@,
   admin@) are NOT personal: put them only under "generic_email".
4. Business contact: their public phone/WhatsApp number and email (generic is fine here).
5. Size signals, only from the text (use 0 / false when not shown, never guess):
   followers = social media follower or like count; reviews = number of Google/Facebook/Tripadvisor
   reviews; branches = number of outlets/branches; premium = true if prices, location or brand are
   clearly upscale; home_based = true if it is clearly a home kitchen / one-person / page-only shop.
   budget_reason = one short line with the evidence.
6. has_own_website: true if the results show the business already has its own website domain.
Rules: only report what appears in the text above. Do NOT guess or construct emails or phone numbers.
Use null when not found.

Return ONLY a JSON object (no prose, no code fences):
{{"website": "", "facebook": "", "instagram": "", "decision_maker": "", "role": "",
  "personal_email": "", "direct_phone": "", "linkedin": "", "generic_email": "",
  "business_phone": "", "has_own_website": false,
  "followers": 0, "reviews": 0, "branches": 0, "premium": false, "home_based": false,
  "budget_reason": "short",
  "sources": ["urls from the results you used"], "confidence": "high | medium | low", "notes": "short"}}
"""

PITCH = """You write outreach for {agency} ({website}), a web design and development agency from
Bangladesh. It builds modern, international-standard websites (Next.js, custom admin panels so the
client can edit content themselves) and also offers Meta ads, AI product photoshoots and branding.

Lead:
{lead}

Website audit findings: {issues}

Write:
1. pitch_angle: 1-2 sentences on the specific business reason this lead needs a new website
   (e.g. more table bookings, online orders, trust for property buyers, showing the catalogue).
2. dm: first message for Facebook/Instagram/WhatsApp in {language}. Max 70 words. Friendly and
   personal (use the decision maker's first name if known). Mention one specific, kind observation
   about their current online presence and offer to show a free demo homepage designed for them.
3. email_subject: max 8 words, English.
4. email_body: English, max 120 words, same idea, sign off as:
   {sender}
   {agency} | {website}
5. demo_idea: a short plan for the free demo site: pages, visual style (colours/mood that fit their
   brand), hero section concept, and 2-3 key features (e.g. menu with WhatsApp ordering, property
   listings with filters, product catalogue with inquiry button).
6. inspiration: 3 real, well-known websites of similar businesses (same niche, any country,
   independent brands known for great design, not template marketplaces or big chains) that we can
   use as design inspiration. Give each homepage URL and one short line on what to borrow
   (layout, typography, hero, photography, etc.). Only well-known sites you are sure exist.

Rules: no delivery timelines, no speed scores, no traffic/sales numbers or guarantees, never insult
their current site, no buzzword spam, never say something cannot be done.

Return ONLY a JSON object (no prose, no code fences):
{{"pitch_angle": "", "dm": "", "email_subject": "", "email_body": "", "demo_idea": "",
  "inspiration": [{{"url": "", "why": ""}}]}}
"""


def lead_json(c):
    keep = ["name", "category", "area", "city", "country", "website", "facebook", "instagram",
            "activity_signals", "why_needs_website", "decision_maker", "role"]
    return json.dumps({k: c.get(k) for k in keep if c.get(k)}, ensure_ascii=False, indent=1)
