/**
 * Cleaner Service
 */

const EXCHANGE_RATES = {
  USD: 1.0,
  EUR: 1.08,
  GBP: 1.27,
  INR: 0.012,
  CAD: 0.73,
  JPY: 0.0064,
  AUD: 0.66
};

const SYMBOL_TO_CODE = {
  '$': 'USD',
  '€': 'EUR',
  '£': 'GBP',
  '₹': 'INR',
  '¥': 'JPY'
};

function parseAndStandardizeDate(dateStr) {
  if (!dateStr) return null;
  
  let trimmed = dateStr.trim();
  if (trimmed === '') return null;

  // 1. Check for numeric epoch timestamp
  if (/^\d+$/.test(trimmed)) {
    const num = parseInt(trimmed, 10);
    const dateObj = new Date(num < 10000000000 ? num * 1000 : num);
    if (!isNaN(dateObj.getTime())) {
      return dateObj.toISOString().split('T')[0];
    }
  }

  // 2. Check for YYYY/MM/DD or YYYY-MM-DD explicitly
  const ymdMatch = trimmed.match(/^(\d{4})[-/](\d{1,2})[-/](\d{1,2})$/);
  if (ymdMatch) {
    const year = parseInt(ymdMatch[1], 10);
    const month = parseInt(ymdMatch[2], 10);
    const day = parseInt(ymdMatch[3], 10);
    const dateObj = new Date(year, month - 1, day);
    if (!isNaN(dateObj.getTime())) {
      return dateObj.toISOString().split('T')[0];
    }
  }

  // 3. Check for DD-MM-YYYY or DD/MM/YYYY explicitly
  const dmyMatch = trimmed.match(/^(\d{1,2})[-/](\d{1,2})[-/](\d{4})$/);
  if (dmyMatch) {
    const day = parseInt(dmyMatch[1], 10);
    const month = parseInt(dmyMatch[2], 10);
    const year = parseInt(dmyMatch[3], 10);
    
    const dateObj = new Date(year, month - 1, day);
    if (!isNaN(dateObj.getTime())) {
      return dateObj.toISOString().split('T')[0];
    }
  }

  // 4. General fallback
  const parsedDate = new Date(trimmed);
  if (!isNaN(parsedDate.getTime())) {
    return parsedDate.toISOString().split('T')[0];
  }

  return null;
}

function cleanDescription(desc) {
  if (!desc) return 'Unknown Transaction';
  
  let cleaned = desc.trim();
  cleaned = cleaned.replace(/\s+/g, ' ');
  cleaned = cleaned
    .toLowerCase()
    .split(' ')
    .map(word => word.charAt(0).toUpperCase() + word.slice(1))
    .join(' ');
    
  return cleaned;
}

function parseCurrencyAndAmount(amountField, currencyField) {
  let rawAmount = 0;
  let currency = 'USD';
  
  if (amountField !== undefined && amountField !== null) {
    let amtStr = String(amountField).trim();
    
    for (const [symbol, code] of Object.entries(SYMBOL_TO_CODE)) {
      if (amtStr.includes(symbol)) {
        currency = code;
        amtStr = amtStr.replace(symbol, '');
        break;
      }
    }
    
    amtStr = amtStr.replace(/[^0-9.-]/g, '');
    rawAmount = parseFloat(amtStr) || 0;
  }
  
  if (currencyField) {
    const curStr = String(currencyField).trim().toUpperCase();
    if (curStr && curStr.length === 3) {
      currency = curStr;
    }
  }
  
  const rate = EXCHANGE_RATES[currency] || 1.0;
  const amountUsd = parseFloat((rawAmount * rate).toFixed(2));
  
  return {
    originalAmount: rawAmount,
    originalCurrency: currency,
    amountUsd
  };
}

function cleanTransactionRow(row, index) {
  const result = {
    id: null,
    date: null,
    description: null,
    originalAmount: 0,
    originalCurrency: 'USD',
    amountUsd: 0,
    status: 'PENDING',
    category: null,
    accountId: null,
    notes: null,
    isDirty: false,
    dirtyFields: []
  };

  // 1. Resolve ID
  const idKey = Object.keys(row).find(k => k.toLowerCase() === 'id' || k.toLowerCase() === 'txn_id' || k.toLowerCase().includes('id'));
  const rawId = idKey ? row[idKey] : null;
  if (rawId && rawId.trim() !== '') {
    result.id = rawId.trim();
  } else {
    result.id = `tx_${Date.now()}_${index}_${Math.floor(Math.random() * 1000)}`;
    result.isDirty = true;
    result.dirtyFields.push('missing_id');
  }

  // 2. Resolve Date
  const dateKey = Object.keys(row).find(k => k.toLowerCase().includes('date') || k.toLowerCase() === 'time');
  const rawDate = dateKey ? row[dateKey] : null;
  const cleanedDate = parseAndStandardizeDate(rawDate);
  
  if (cleanedDate) {
    result.date = cleanedDate;
    if (rawDate && rawDate.trim() !== cleanedDate) {
      result.isDirty = true;
      result.dirtyFields.push('date_format');
    }
  } else {
    result.date = new Date().toISOString().split('T')[0];
    result.isDirty = true;
    result.dirtyFields.push('missing_date');
  }

  // 3. Resolve Description
  const descKey = Object.keys(row).find(k => k.toLowerCase().includes('desc') || k.toLowerCase().includes('memo') || k.toLowerCase().includes('merchant'));
  const rawDesc = descKey ? row[descKey] : null;
  const cleanedDesc = cleanDescription(rawDesc);
  result.description = cleanedDesc;
  if (!rawDesc || rawDesc.trim() === '') {
    result.isDirty = true;
    result.dirtyFields.push('missing_description');
  } else if (rawDesc !== cleanedDesc) {
    result.isDirty = true;
    result.dirtyFields.push('casing');
  }

  // 4. Resolve Amount & Currency
  const amountKey = Object.keys(row).find(k => k.toLowerCase().includes('amt') || k.toLowerCase().includes('amount') || k.toLowerCase() === 'value');
  const currencyKey = Object.keys(row).find(k => k.toLowerCase().includes('curr') || k.toLowerCase().includes('currency'));
  
  const rawAmount = amountKey ? row[amountKey] : null;
  const rawCurrency = currencyKey ? row[currencyKey] : null;
  
  const parsedMoney = parseCurrencyAndAmount(rawAmount, rawCurrency);
  result.originalAmount = parsedMoney.originalAmount;
  result.originalCurrency = parsedMoney.originalCurrency;
  result.amountUsd = parsedMoney.amountUsd;

  if (rawAmount === null || rawAmount === undefined || String(rawAmount).trim() === '') {
    result.isDirty = true;
    result.dirtyFields.push('missing_amount');
  }
  
  if (parsedMoney.originalCurrency !== 'USD') {
    if (!EXCHANGE_RATES[parsedMoney.originalCurrency]) {
      result.isDirty = true;
      result.dirtyFields.push('unknown_currency');
    }
  }

  // 5. Resolve Status
  const statusKey = Object.keys(row).find(k => k.toLowerCase() === 'status');
  const rawStatus = statusKey ? row[statusKey] : null;
  if (rawStatus && rawStatus.trim() !== '') {
    const cleanStatus = rawStatus.trim().toUpperCase();
    if (['SUCCESS', 'FAILED', 'PENDING'].includes(cleanStatus)) {
      result.status = cleanStatus;
      if (rawStatus !== cleanStatus) {
        result.isDirty = true;
        result.dirtyFields.push('status_casing');
      }
    } else {
      result.status = 'PENDING';
      result.isDirty = true;
      result.dirtyFields.push('invalid_status');
    }
  } else {
    result.status = 'PENDING';
  }

  // 6. Resolve Category
  const catKey = Object.keys(row).find(k => k.toLowerCase() === 'category');
  const rawCategory = catKey ? row[catKey] : null;
  if (rawCategory && rawCategory.trim() !== '') {
    result.category = rawCategory.trim();
  }

  // 7. Resolve Account Reference
  const accKey = Object.keys(row).find(k => k.toLowerCase().includes('account') || k.toLowerCase().includes('acc'));
  result.accountId = accKey && row[accKey] ? String(row[accKey]).trim() : null;

  // 8. Resolve Notes
  const notesKey = Object.keys(row).find(k => k.toLowerCase().includes('note'));
  result.notes = notesKey && row[notesKey] ? String(row[notesKey]).trim() : null;

  return result;
}

module.exports = {
  parseAndStandardizeDate,
  cleanDescription,
  parseCurrencyAndAmount,
  cleanTransactionRow,
  EXCHANGE_RATES
};
