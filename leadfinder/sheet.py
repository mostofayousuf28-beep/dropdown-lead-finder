"""Google Sheets storage: Leads tab + Run Log tab."""
import json
import os
import re

import gspread

LEADS_TAB = "Leads"
LOG_TAB = "Run Log"

HEADERS = [
    "Date", "Market", "Country", "City / Area", "Niche", "Business", "Website status",
    "Website", "Opportunity score", "Website issues", "Decision maker", "Role",
    "Personal email", "Direct phone / WhatsApp", "LinkedIn", "Facebook", "Instagram",
    "Generic email / phone", "Contact confidence", "Activity signals", "Pitch angle",
    "DM draft", "Email subject", "Email body", "Demo site idea", "Inspiration site", "Sources", "Status", "Notes",
    "Budget score", "Why qualified",  # added later: keep new columns at the end
]
LOG_HEADERS = ["Date", "BD leads", "International leads", "Gemini calls", "Notes"]
STATUS_OPTIONS = ["New", "Demo building", "Contacted", "Replied", "Meeting", "Won", "Lost", "Skip"]


def norm(s):
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


class Sheet:
    def __init__(self, sheet_id=None, sa_json=None):
        creds = json.loads(sa_json or os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"])
        self.gc = gspread.service_account_from_dict(creds)
        self.sh = self.gc.open_by_key(sheet_id or os.environ["SHEET_ID"])
        self.leads = self._tab(LEADS_TAB, HEADERS, status_col=HEADERS.index("Status"))
        self.log = self._tab(LOG_TAB, LOG_HEADERS)

    def _tab(self, title, headers, status_col=None):
        try:
            ws = self.sh.worksheet(title)
        except gspread.WorksheetNotFound:
            # reuse the default empty first tab if present
            first = self.sh.sheet1
            if title == LEADS_TAB and not any(first.get_all_values()):
                first.update_title(title)
                ws = first
            else:
                ws = self.sh.add_worksheet(title=title, rows=2000, cols=len(headers))
        if ws.row_values(1) != headers:
            if ws.col_count < len(headers):
                ws.add_cols(len(headers) - ws.col_count)
            ws.update(range_name="A1", values=[headers])
            ws.format("1:1", {"backgroundColor": {"red": 0.067, "green": 0.067, "blue": 0.059},
                              "textFormat": {"bold": True, "foregroundColor": {"red": 0.725, "green": 0.953, "blue": 0.306}}})
            ws.freeze(rows=1)
            if status_col is not None:
                self._status_dropdown(ws, status_col)
        return ws

    def _status_dropdown(self, ws, col):
        self.sh.batch_update({"requests": [{
            "setDataValidation": {
                "range": {"sheetId": ws.id, "startRowIndex": 1, "startColumnIndex": col, "endColumnIndex": col + 1},
                "rule": {"condition": {"type": "ONE_OF_LIST",
                                       "values": [{"userEnteredValue": v} for v in STATUS_OPTIONS]},
                         "showCustomUi": True, "strict": False},
            }}]})

    def seen(self):
        """Return (name_keys, domains, names_list) of every lead already in the sheet."""
        rows = self.leads.get_all_values()[1:]
        bi, ci, wi = HEADERS.index("Business"), HEADERS.index("Country"), HEADERS.index("Website")
        keys, domains, names = set(), set(), []
        for r in rows:
            r = r + [""] * (len(HEADERS) - len(r))
            keys.add(norm(r[bi]) + "|" + norm(r[ci]))
            if r[wi]:
                d = re.sub(r"^https?://(www\.)?", "", r[wi].lower()).split("/")[0]
                if d and "facebook" not in d and "instagram" not in d:
                    domains.add(d)
            names.append(r[bi])
        return keys, domains, names

    def append(self, rows):
        if rows:
            # RAW so text from the web is never treated as a formula
            self.leads.append_rows(rows, value_input_option="RAW", insert_data_option="INSERT_ROWS")

    def log_run(self, row):
        self.log.append_row(row, value_input_option="RAW")
