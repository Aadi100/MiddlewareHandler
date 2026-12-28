"""Reads Excel, CSV, PDF or pasted cells into (column titles, rows of text)."""
import csv, datetime, io, re

from openpyxl import load_workbook
import pdfplumber

# Column title (letters and digits only, lowercase) -> field.
COLUMNS = {
    'gym': 'gym', 'gymname': 'gym', 'branch': 'branch', 'location': 'location', 'ip': 'ip', 'ipaddress': 'ip', 'port': 'port',
    'department': 'department', 'serialno': 'serial', 'serialnumber': 'serial', 'model': 'model',
    'installer': 'installer', 'machineno': 'machineNo', 'machinenumber': 'machineNo', 'installationdate': 'installDate',
    'serverpassword': 'serverPass', 'adminid': 'adminId', 'adminpassbackupcode': 'adminPass', 'adminpassword': 'adminPass',
    'userid': 'userId', 'userpassbackupcode': 'userPass', 'userpassword': 'userPass', 'deviceid': 'deviceId',
    'devicepass': 'devicePass', 'devicepassword': 'devicePass', 'apikey': 'apiKey', 'accountemail': 'accountEmail',
    'accountpass': 'accountPass', 'accountpassword': 'accountPass',
}
MAX_ROWS = 2000
# A PDF wraps long values over several lines. These never contain spaces.
NO_SPACES = ('ip', 'apiKey', 'serial', 'accountEmail', 'serverPass', 'devicePass', 'accountPass')


def field_of(title):
    return COLUMNS.get(re.sub(r'[^a-z0-9]', '', str(title).lower()), '')


def _text(value):
    if value is None:
        return ''
    if isinstance(value, (datetime.date, datetime.datetime)):
        return value.strftime('%d/%m/%Y')
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return str(value).strip()


def _table(rows):
    """Finds the title row (it may not be the first) and returns what follows it."""
    rows = [[_text(c) for c in row] for row in rows]
    for i, row in enumerate(rows[:15]):
        if {'gym', 'ip'} <= {field_of(c) for c in row}:
            break
    else:
        i = next((i for i, row in enumerate(rows[:15]) if sum(bool(field_of(c)) for c in row) >= 2), None)
        if i is None:
            return None
    body = [r for r in rows[i + 1:] if any(r)][:MAX_ROWS]
    return rows[i], body


def _excel(data):
    book = load_workbook(io.BytesIO(data), data_only=True)
    best = None
    for sheet in book.worksheets:
        # A merged cell (for example one gym name over several rows) counts for every row it covers.
        for area in list(sheet.merged_cells.ranges):
            value = sheet.cell(area.min_row, area.min_col).value
            sheet.unmerge_cells(str(area))
            for row in sheet.iter_rows(area.min_row, area.max_row, area.min_col, area.max_col):
                for cell in row:
                    cell.value = value
        found = _table(sheet.iter_rows(values_only=True, max_row=MAX_ROWS + 20))
        if found:
            if {'gym', 'ip'} <= {field_of(c) for c in found[0]}:
                return found
            best = best or found
    return best


def _delimited(data):
    try:
        text = data.decode('utf-8-sig')
    except UnicodeDecodeError:
        text = data.decode('cp1252', 'replace')
    text = text.strip('\r\n')
    first = text.split('\n', 1)[0]
    delimiter = max(('\t', ',', ';'), key=first.count)
    return _table(csv.reader(io.StringIO(text), delimiter=delimiter))


def _pdf(data):
    """A wide sheet is often split over pages: rows first, or the right-hand columns on later pages."""
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        tables = [t for page in pdf.pages[:100] for t in page.extract_tables() if t]
    titles, rows, block = [], [], (0, 0)      # block: the rows that side columns belong to
    for table in tables:
        table = [[(c or '').strip() for c in r] for r in table]
        head = [c.replace('\n', ' ') for c in table[0]]
        fields = [field_of(c) for c in head]
        if 'ip' in fields or 'gym' in fields:                       # main columns
            if not titles:
                titles = head
            start = len(rows)
            body = table[1:] if fields.count('') < len(fields) else table
            rows += [dict(zip(map(field_of, head), r)) for r in body]
            block = (start, start)
        elif any(fields) and titles:                                # right-hand columns of the same rows
            titles += [h for h in head if h not in titles]
            start = block[1]
            for i, r in enumerate(table[1:]):
                if start + i < len(rows):
                    rows[start + i].update({f: v for f, v in zip(fields, r) if f})
            block = (block[0], start + len(table) - 1)
        elif titles and len(head) == len(titles):                   # next page without repeated titles
            rows += [dict(zip(map(field_of, titles), r)) for r in table]
    if not titles:
        return None
    def clean(row, field):
        value = row.get(field, '')
        return value.replace('\n', '' if field in NO_SPACES else ' ')
    body = [[clean(r, field_of(t)) for t in titles] for r in rows]
    return titles, [r for r in body if any(r)][:MAX_ROWS]


def read(name, data):
    ext = name.lower().rsplit('.', 1)[-1]
    try:
        if ext in ('xlsx', 'xlsm'):
            found = _excel(data)
        elif ext == 'pdf':
            found = _pdf(data)
        elif ext in ('csv', 'tsv', 'txt'):
            found = _delimited(data)
        else:
            raise ValueError('Use an Excel (.xlsx), CSV or PDF file. Save an old .xls file as .xlsx first.')
    except ValueError:
        raise
    except Exception as e:      # a damaged file can fail anywhere inside the readers
        raise ValueError(f'This file could not be read ({type(e).__name__}).')
    if not found or not found[1]:
        raise ValueError('No table with column titles such as Gym and ip was found in this file.')
    titles, rows = found
    return {'titles': titles, 'fields': [field_of(t) for t in titles], 'rows': rows}
