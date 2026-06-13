import re
import datetime
import random
import time

EXCHANGE_RATES = {
    'USD': 1.0,
    'EUR': 1.08,
    'GBP': 1.27,
    'INR': 0.012,
    'CAD': 0.73,
    'JPY': 0.0064,
    'AUD': 0.66
}

SYMBOL_TO_CODE = {
    '$': 'USD',
    '€': 'EUR',
    '£': 'GBP',
    '₹': 'INR',
    '¥': 'JPY'
}

def parse_and_standardize_date(date_str):
    if not date_str:
        return None
    trimmed = date_str.strip()
    if trimmed == '':
        return None

    # 1. Epoch timestamp
    if re.match(r'^\d+$', trimmed):
        try:
            val = int(trimmed)
            # check if seconds or milliseconds
            dt = datetime.datetime.fromtimestamp(val / 1000.0 if val > 10000000000 else val)
            return dt.strftime('%Y-%m-%d')
        except Exception:
            pass

    # 2. YYYY/MM/DD or YYYY-MM-DD
    ymd_match = re.match(r'^(\d{4})[-/](\d{1,2})[-/](\d{1,2})$', trimmed)
    if ymd_match:
        try:
            dt = datetime.date(int(ymd_match.group(1)), int(ymd_match.group(2)), int(ymd_match.group(3)))
            return dt.strftime('%Y-%m-%d')
        except ValueError:
            pass

    # 3. DD-MM-YYYY or DD/MM/YYYY
    dmy_match = re.match(r'^(\d{1,2})[-/](\d{1,2})[-/](\d{4})$', trimmed)
    if dmy_match:
        try:
            dt = datetime.date(int(dmy_match.group(3)), int(dmy_match.group(2)), int(dmy_match.group(1)))
            return dt.strftime('%Y-%m-%d')
        except ValueError:
            pass

    # 4. Fallback parser
    for fmt in ('%B %d, %Y', '%b %d, %Y', '%d %B %Y', '%Y-%m-%d %H:%M:%S', '%Y-%m-%dT%H:%M:%SZ'):
        try:
            dt = datetime.datetime.strptime(trimmed, fmt)
            return dt.strftime('%Y-%m-%d')
        except ValueError:
            continue

    try:
        # Generic fallback
        dt = datetime.datetime.fromisoformat(trimmed.replace('Z', '+00:00'))
        return dt.strftime('%Y-%m-%d')
    except ValueError:
        pass

    return None

def clean_description(desc):
    if not desc:
        return 'Unknown Transaction'
    cleaned = desc.strip()
    cleaned = re.sub(r'\s+', ' ', cleaned)
    # Capitalize each word
    return cleaned.title()

def parse_currency_and_amount(amount_field, currency_field):
    raw_amount = 0.0
    currency = 'USD'

    if amount_field is not None and amount_field != '':
        amt_str = str(amount_field).strip()
        for symbol, code in SYMBOL_TO_CODE.items():
            if symbol in amt_str:
                currency = code
                amt_str = amt_str.replace(symbol, '')
                break
        
        # Keep digits, dot, and minus sign
        amt_str = re.sub(r'[^0-9.-]', '', amt_str)
        try:
            raw_amount = float(amt_str)
        except ValueError:
            raw_amount = 0.0

    if currency_field:
        cur_str = str(currency_field).strip().upper()
        if len(cur_str) == 3:
            currency = cur_str

    rate = EXCHANGE_RATES.get(currency, 1.0)
    amount_usd = round(raw_amount * rate, 2)

    return raw_amount, currency, amount_usd

def clean_transaction_row(row, index):
    result = {
        'id': None,
        'date': None,
        'description': None,
        'originalAmount': 0.0,
        'originalCurrency': 'USD',
        'amountUsd': 0.0,
        'status': 'PENDING',
        'category': None,
        'accountId': None,
        'notes': None,
        'isDirty': False,
        'dirtyFields': []
    }

    # Normalize row keys to lowercase
    normalized_row = {k.lower().strip(): v for k, v in row.items()}

    # 1. Resolve ID
    id_key = next((k for k in normalized_row if k == 'id' or k == 'txn_id' or 'id' in k), None)
    raw_id = normalized_row.get(id_key) if id_key else None
    if raw_id and str(raw_id).strip() != '':
        result['id'] = str(raw_id).strip()
    else:
        result['id'] = f"tx_{int(time.time() * 1000)}_{index}_{random.randint(0, 999)}"
        result['isDirty'] = True
        result['dirtyFields'].append('missing_id')

    # 2. Resolve Date
    date_key = next((k for k in normalized_row if 'date' in k or k == 'time'), None)
    raw_date = normalized_row.get(date_key) if date_key else None
    cleaned_date = parse_and_standardize_date(raw_date)
    if cleaned_date:
        result['date'] = cleaned_date
        if raw_date and str(raw_date).strip() != cleaned_date:
            result['isDirty'] = True
            result['dirtyFields'].append('date_format')
    else:
        result['date'] = datetime.date.today().strftime('%Y-%m-%d')
        result['isDirty'] = True
        result['dirtyFields'].append('missing_date')

    # 3. Resolve Description
    desc_key = next((k for k in normalized_row if 'desc' in k or 'memo' in k or 'merchant' in k), None)
    raw_desc = normalized_row.get(desc_key) if desc_key else None
    cleaned_desc = clean_description(raw_desc)
    result['description'] = cleaned_desc
    if not raw_desc or str(raw_desc).strip() == '':
        result['isDirty'] = True
        result['dirtyFields'].append('missing_description')
    elif str(raw_desc) != cleaned_desc:
        result['isDirty'] = True
        result['dirtyFields'].append('casing')

    # 4. Resolve Amount & Currency
    amount_key = next((k for k in normalized_row if 'amt' in k or 'amount' in k or k == 'value'), None)
    currency_key = next((k for k in normalized_row if 'curr' in k or 'currency' in k), None)
    raw_amount = normalized_row.get(amount_key) if amount_key else None
    raw_currency = normalized_row.get(currency_key) if currency_key else None

    orig_amt, orig_curr, amt_usd = parse_currency_and_amount(raw_amount, raw_currency)
    result['originalAmount'] = orig_amt
    result['originalCurrency'] = orig_curr
    result['amountUsd'] = amt_usd

    if raw_amount is None or str(raw_amount).strip() == '':
        result['isDirty'] = True
        result['dirtyFields'].append('missing_amount')
    if orig_curr != 'USD' and orig_curr not in EXCHANGE_RATES:
        result['isDirty'] = True
        result['dirtyFields'].append('unknown_currency')

    # 5. Resolve Status
    status_key = next((k for k in normalized_row if k == 'status'), None)
    raw_status = normalized_row.get(status_key) if status_key else None
    if raw_status and str(raw_status).strip() != '':
        clean_status = str(raw_status).strip().upper()
        result['status'] = clean_status
    else:
        result['status'] = 'PENDING'

    # 6. Resolve Category
    cat_key = next((k for k in normalized_row if k == 'category'), None)
    raw_cat = normalized_row.get(cat_key) if cat_key else None
    if raw_cat and str(raw_cat).strip() != '':
        result['category'] = str(raw_cat).strip()
    else:
        result['category'] = 'Uncategorised'

    # 7. Resolve Account Reference
    acc_key = next((k for k in normalized_row if 'account' in k or 'acc' in k), None)
    result['accountId'] = str(normalized_row.get(acc_key)).strip() if (acc_key and normalized_row.get(acc_key) is not None) else None

    # 8. Resolve Notes
    notes_key = next((k for k in normalized_row if 'note' in k), None)
    result['notes'] = str(normalized_row.get(notes_key)).strip() if (notes_key and normalized_row.get(notes_key) is not None) else None

    return result
