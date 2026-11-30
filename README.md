# Dropdown Digital — Daily Website Lead Finder

Protidin dupur ~12:00 (Dhaka) 15 ta notun lead khuje Google Sheet-e boshay: **10 ta Dhaka + 5 ta international** (USA, UK, Canada, Australia, Middle East). Ei lead-gulor hoy website nai, othoba thakleo weak.

Proti lead-e thake:
- Business, niche, location
- Website audit: SSL, mobile, speed, builder, puran design, contact button. Sathe **Opportunity score** (0-100, beshi = website beshi kharap = better lead).
- Decision maker: owner/founder/manager-er naam, role, **personal email**, direct phone/WhatsApp, LinkedIn. info@/help@ dhoroner mail alada column-e jay.
- Pitch angle, DM draft (BD = Bangla, international = English), email subject + body
- Free demo site-er idea, sathe ekta **inspiration website** (same type-er bhalo design-er live site, ar ki ki nite paro)
- Status dropdown: New → Demo building → Contacted → Replied → Meeting → Won/Lost

Ager kono lead abar ashbe na (naam + desh ar website domain diye check kore).

## Qualified lead mane (config.yaml → `qualify`)
- Website nai / weak (bot-protection-e atka site bad deya hoy)
- **Budget score ≥ 6/10**: followers, reviews, branch, location, price level dekhe AI bichar kore
- Follower count jana thakle ≥ 5,000
- Phone ba email thakte hobe (sudhu Facebook page cholbe na)
- Choto home business, tutor/coaching, raw-material wholesaler, boro chain bad

Sheet-er sesh-e **Budget score** ar **Why qualified** column-e karon lekha thake.

## Kivabe kaj kore
1. `config.yaml` theke ajker jonno 15 ta slot banay. Prottekta slot-e ekta niche ar ekta jayga thake, ar proti din niche mix hoy.
2. Code nijei web search kore (DuckDuckGo/ddgs free; kaj na korle **Tavily** free plan). Gemini-r free tier-e Google Search grounding nai, tai search Gemini-ke diye kora hoy na.
3. **Gemini Flash-Lite** (free: din-e ~500 request) search result pore candidate business ber kore.
4. Prottek candidate-er jonno abar search + tader website-er About/Contact page pore decision maker-er contact khuje, ar website audit kore. Personal contact pele oi lead-ke age rakhe.
5. Pitch, DM, email ar demo idea likhe Sheet-e append kore. "Run Log" tab-e din-er hisab thake.

## Setup (ekbar korlei hobe)

### 1. Gemini API key
1. https://aistudio.google.com/apikey → **Create API key**
2. Repo → **Settings → Secrets and variables → Actions → New repository secret**
   - Name: `GEMINI_API_KEY`, Value: key-ta

### 1b. Tavily key (free, card lage na)
1. https://app.tavily.com → Google diye sign up → dashboard theke API key copy
2. GitHub secret: Name `TAVILY_API_KEY`
(Mashe 1000 search free. Code din-e max 30 ta Tavily search kore, baki free DuckDuckGo diye.)

### 2. Google service account (Sheet-e lekhar jonno; billing lage na)
1. https://console.cloud.google.com → upore project dropdown → **New project** (naam: `lead-finder`)
2. **APIs & Services → Library** → "Google Sheets API" → **Enable**
3. **IAM & Admin → Service Accounts → Create service account** (naam: `lead-finder`) → Done
4. Service account-e click → **Keys → Add key → Create new key → JSON** → file download hobe
5. GitHub secret: Name `GOOGLE_SERVICE_ACCOUNT_JSON`, Value: JSON file-er **puro text** paste
6. JSON-er `client_email` (…@…iam.gserviceaccount.com) copy koro

> Org policy-te "key creation disabled" dekhale personal Gmail diye notun project khulo.

### 3. Google Sheet
Sheet ready: **Dropdown Digital — Website Leads**
1. Sheet open → **Share** → service account email paste → **Editor** → Send
2. GitHub secret: Name `SHEET_ID`, Value: `1J248LtWec0kqyGDIOE9eno5Kqjl_slyDHOSkj1Xk5hI`

### 4. Test run
Repo → **Actions → Daily Lead Finder → Run workflow**. Choto test-er jonno `bd = 2`, `intl = 1` dao. 10-15 min-e Sheet-e lead chole ashbe.

Ar kichu lagbe na. Protidin Dhaka somoy 11:00-e nijei start hobe, ar 12:00-er moddhe lead chole ashbe.

## Customize
Sob `config.yaml`-e:
- `bd_count`, `intl_count`: protidin koyta lead
- `bd_places` / `intl_markets`: city, area, desh
- `niches`: business type list
- `min_opportunity_score`: weak website-er threshold
- `dm_language`, `sender`: DM-er bhasha, sign-off naam

Code protibar nijei check kore kon notun Gemini Flash model available, tarpor seta use kore. Nirdishto model chaile repo **Settings → Variables → `GEMINI_MODEL`** set koro.

## Note
- Proti run-e Gemini-te ~60-80 call lage (Flash-Lite free limit-er bhitore), run prai 40-55 min chole.
- AI-er deya contact info pathanor age ekbar check kore nio. "Sources" column-e link deya thake.
- Actions log-e kono contact info print hoy na. Tobu lead data private rakhte repo **private** kore rakha bhalo.

## Local run
```bash
pip install -r requirements.txt
export GEMINI_API_KEY=...
python -m leadfinder.main --dry-run --bd 2 --intl 1   # output/leads-DATE.csv
```
