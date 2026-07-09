"""
Excel CRM integration layer.
Standalone -- no telephony or LLM dependencies -- so it's testable on its own.
"""
from datetime import datetime
from openpyxl import load_workbook

LEADS_SHEET = 'Leads'
LOG_SHEET = 'Call_Log'
KB_SHEET = 'Knowledge_Base'
SCRIPT_SHEET = 'Qualification_Script'
CONFIG_SHEET = 'Config'


def _sheet_rows_as_dicts(ws):
    headers = [c.value for c in ws[1]]
    rows = []
    for r in range(2, ws.max_row + 1):
        vals = [ws.cell(row=r, column=c + 1).value for c in range(len(headers))]
        if all(v is None for v in vals):
            continue
        rows.append(dict(zip(headers, vals)))
    return rows


def load_config(path):
    wb = load_workbook(path)
    ws = wb[CONFIG_SHEET]
    cfg = {}
    for r in range(2, ws.max_row + 1):
        key = ws.cell(row=r, column=1).value
        val = ws.cell(row=r, column=2).value
        if key:
            cfg[key] = val
    return cfg


def load_knowledge_base(path):
    return _sheet_rows_as_dicts(load_workbook(path)[KB_SHEET])


def load_qualification_script(path):
    rows = _sheet_rows_as_dicts(load_workbook(path)[SCRIPT_SHEET])
    rows.sort(key=lambda r: r.get('Step') or 0)
    return rows


def get_all_leads(path):
    return _sheet_rows_as_dicts(load_workbook(path)[LEADS_SHEET])


def get_pending_leads(path):
    return [r for r in get_all_leads(path) if r.get('Lead Status') == 'Pending']


def get_due_pending_leads(path, now=None):
    """Pending leads whose Scheduled Call Time has arrived (or is blank -> treated as due)."""
    now = now or datetime.now()
    due = []
    for lead in get_pending_leads(path):
        sched = lead.get('Scheduled Call Time')
        if not sched:
            due.append(lead)
            continue
        if isinstance(sched, str):
            try:
                sched = datetime.strptime(sched, '%Y-%m-%d %H:%M')
            except ValueError:
                due.append(lead)
                continue
        if sched <= now:
            due.append(lead)
    return due


def get_lead_by_id(path, lead_id):
    for lead in get_all_leads(path):
        if lead.get('Lead ID') == lead_id:
            return lead
    return None


def update_lead(path, lead_id, updates: dict):
    wb = load_workbook(path)
    ws = wb[LEADS_SHEET]
    headers = [c.value for c in ws[1]]
    id_col = headers.index('Lead ID') + 1

    target_row = None
    for r in range(2, ws.max_row + 1):
        if ws.cell(row=r, column=id_col).value == lead_id:
            target_row = r
            break
    if target_row is None:
        raise ValueError(f'Lead ID {lead_id} not found')

    updates = dict(updates)
    updates.setdefault('Last Contacted Timestamp', datetime.now().strftime('%Y-%m-%d %H:%M'))

    for col_name, value in updates.items():
        if col_name not in headers:
            continue
        col_idx = headers.index(col_name) + 1
        ws.cell(row=target_row, column=col_idx).value = value

    wb.save(path)


def increment_no_answer(path, lead_id):
    lead = get_lead_by_id(path, lead_id)
    count = (lead.get('No-Answer Attempts') or 0) + 1
    update_lead(path, lead_id, {'No-Answer Attempts': count, 'Call Status': 'No Answer'})
    return count


def append_call_log(path, entry: dict):
    wb = load_workbook(path)
    ws = wb[LOG_SHEET]
    headers = [c.value for c in ws[1]]
    next_row = ws.max_row + 1
    call_id = f"C{next_row - 1:04d}"
    entry = dict(entry)
    entry.setdefault('Call ID', call_id)
    entry.setdefault('Timestamp', datetime.now().strftime('%Y-%m-%d %H:%M'))
    ws.append([entry.get(h, '') for h in headers])
    wb.save(path)
    return call_id


if __name__ == '__main__':
    import sys
    path = sys.argv[1] if len(sys.argv) > 1 else 'leads_crm.xlsx'
    print('Due pending leads:', get_due_pending_leads(path))
