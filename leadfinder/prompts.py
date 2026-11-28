"""Prompts sent to Gemini."""
import json

DISCOVER = """You are a lead researcher for {agency}, a web design and development agency.
Use Google Search to find {n} real, currently operating "{niche}" businesses in {place}.

We want businesses that would clearly benefit from a new website:
- they have NO website (only a Facebook/Instagram page or Google Maps listing), OR
- their website is outdated, broken, not mobile friendly, very basic, or made on a cheap free builder.

Prefer small and mid-sized independent businesses that show real activity and some budget
(good reviews, active social media, several branches, premium products or services).
Skip big chains, franchises, marketplaces, government bodies, NGOs, and anyone whose website is already modern.
Do NOT include these businesses (already in our list): {exclude}

Only include businesses you actually found in the search results. Never invent names, links or details.

Return ONLY a JSON array (no prose, no code fences). Each item:
{{"name": "", "category": "", "area": "", "city": "", "country": "",
  "website": "url or null", "facebook": "url or null", "instagram": "url or null",
  "google_maps": "url or null", "phone": "or null",
  "activity_signals": "short, e.g. 4.6 stars from 300 reviews, active Facebook page",
  "why_needs_website": "short"}}
"""

ENRICH = """Find the decision maker of this business so a web agency can contact them directly.

Business: {name} ({category})
Location: {area}, {city}, {country}
Website: {website}
Facebook: {facebook}
Instagram: {instagram}
Emails found on their website: {site_emails}

Use Google Search. Look for the owner, founder, co-founder, CEO, managing director, director,
general manager or marketing manager. Check LinkedIn, the Facebook page About/Transparency section,
the website's About/Team pages, news articles, interviews, business directories and licence listings.

Goal: a PERSONAL/DIRECT contact: the named person's own email (like firstname@company.com or a
personal address they list publicly), their direct mobile or WhatsApp, and their LinkedIn profile.
Generic inboxes such as info@, help@, support@, contact@, hello@, sales@, admin@ are NOT personal:
put those only under "generic_email".

Rules: report only what is publicly listed in sources you found. Do NOT guess or construct email
addresses or phone numbers. Use null when not found.

Return ONLY a JSON object (no prose, no code fences):
{{"decision_maker": "name or null", "role": "or null", "personal_email": "or null",
  "direct_phone": "mobile/WhatsApp of that person or null", "linkedin": "profile url or null",
  "facebook": "url or null", "instagram": "url or null",
  "generic_email": "or null", "business_phone": "or null",
  "sources": ["urls you used"], "confidence": "high | medium | low", "notes": "short"}}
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
6. inspiration_url and inspiration_why: use Google Search to find ONE real, live, beautifully designed
   website of a similar business (same niche, ideally a well-known independent brand in any country,
   not a template marketplace or a big chain) that we can use as design inspiration for the demo.
   Give its homepage URL and one short line on what to borrow from it (layout, typography, hero, etc.).
   Only give a URL you actually found in search results.

Rules: no delivery timelines, no speed scores, no traffic/sales numbers or guarantees, never insult
their current site, no buzzword spam, never say something cannot be done.

Return ONLY a JSON object (no prose, no code fences):
{{"pitch_angle": "", "dm": "", "email_subject": "", "email_body": "", "demo_idea": "",
  "inspiration_url": "", "inspiration_why": ""}}
"""


def lead_json(c):
    keep = ["name", "category", "area", "city", "country", "website", "facebook", "instagram",
            "activity_signals", "why_needs_website", "decision_maker", "role"]
    return json.dumps({k: c.get(k) for k in keep if c.get(k)}, ensure_ascii=False, indent=1)
