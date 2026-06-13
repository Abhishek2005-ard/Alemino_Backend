/**
 * Gemini LLM Service
 */

const { GoogleGenerativeAI } = require('@google/generative-ai');
require('dotenv').config();

const VALID_CATEGORIES = [
  'Food',
  'Utilities',
  'Entertainment',
  'Travel',
  'Salary',
  'Software/SaaS',
  'Transfer',
  'Shopping',
  'Transport',
  'Cash Withdrawal',
  'Miscellaneous'
];

function localFallbackClassifier(tx) {
  const desc = (tx.description || '').toLowerCase();
  const amt = tx.amountUsd || tx.amount_usd || 0;
  const notes = (tx.notes || '').toLowerCase();
  
  let category = 'Miscellaneous';
  
  // 1. Preserve/Standardize existing valid category if present
  if (tx.category) {
    const matched = VALID_CATEGORIES.find(c => c.toLowerCase() === tx.category.trim().toLowerCase());
    if (matched) {
      category = matched;
    }
  }

  // 2. If category was not mapped from existing, perform rule-based classification
  if (category === 'Miscellaneous') {
    if (desc.includes('netflix') || desc.includes('spotify') || desc.includes('hulu') || desc.includes('disney') || desc.includes('steam') || desc.includes('cinema') || desc.includes('movie') || desc.includes('bookmyshow')) {
      category = 'Entertainment';
    } else if (desc.includes('walmart') || desc.includes('target') || desc.includes('grocery') || desc.includes('market') || desc.includes('food') || desc.includes('restaurant') || desc.includes('uber eats') || desc.includes('cafe') || desc.includes('starbucks') || desc.includes('swiggy') || desc.includes('zomato')) {
      category = 'Food';
    } else if (desc.includes('electric') || desc.includes('water') || desc.includes('gas') || desc.includes('power') || desc.includes('utility') || desc.includes('phone') || desc.includes('internet') || desc.includes('comcast') || desc.includes('verizon') || desc.includes('jio')) {
      category = 'Utilities';
    } else if (desc.includes('salary') || desc.includes('paycheck') || desc.includes('payroll') || desc.includes('direct deposit')) {
      category = 'Salary';
    } else if (desc.includes('irctc') || desc.includes('makemytrip') || desc.includes('flight') || desc.includes('airline') || desc.includes('hotel') || desc.includes('airbnb') || desc.includes('travel')) {
      category = 'Travel';
    } else if (desc.includes('ola') || desc.includes('uber') || desc.includes('lyft') || desc.includes('taxi') || desc.includes('cab') || desc.includes('transport')) {
      category = 'Transport';
    } else if (desc.includes('aws') || desc.includes('github') || desc.includes('slack') || desc.includes('zoom') || desc.includes('google cloud') || desc.includes('vercel') || desc.includes('subscription')) {
      category = 'Software/SaaS';
    } else if (desc.includes('transfer') || desc.includes('wire') || desc.includes('paypal') || desc.includes('venmo') || desc.includes('ach')) {
      category = 'Transfer';
    } else if (desc.includes('amazon') || desc.includes('flipkart') || desc.includes('shopping') || desc.includes('store') || desc.includes('purchase')) {
      category = 'Shopping';
    } else if (desc.includes('atm') || desc.includes('hdfc atm') || desc.includes('withdrawal') || desc.includes('cash')) {
      category = 'Cash Withdrawal';
    }
  }

  // 3. Anomaly detection logic
  let isAnomaly = 0;
  let anomalyReason = null;
  let severity = 'Low';

  if (amt >= 5000) {
    isAnomaly = 1;
    anomalyReason = `Transaction amount ($${amt}) is unusually high (>= $5000)`;
    severity = 'High';
  } else if (notes.includes('suspicious')) {
    isAnomaly = 1;
    anomalyReason = 'Flagged as suspicious in transaction notes';
    severity = 'High';
  } else if (notes.includes('duplicate')) {
    isAnomaly = 1;
    anomalyReason = 'Flagged as potential duplicate in transaction notes';
    severity = 'Medium';
  } else if (desc.includes('suspicious') || desc.includes('offshore') || desc.includes('gambling') || desc.includes('shell') || desc.includes('tax haven')) {
    isAnomaly = 1;
    anomalyReason = `High risk keywords detected in description: "${tx.description}"`;
    severity = 'High';
  } else {
    // Category-specific thresholds
    const lowDesc = desc.toLowerCase();
    if (category === 'Food' && amt > 500) {
      isAnomaly = 1;
      anomalyReason = `Unusually high amount ($${amt}) for food delivery / restaurant services`;
      severity = 'High';
    } else if (category === 'Transport' && amt > 500) {
      isAnomaly = 1;
      anomalyReason = `Unusually high amount ($${amt}) for taxi ride / transport services`;
      severity = 'High';
    } else if (category === 'Utilities' && amt > 500) {
      isAnomaly = 1;
      anomalyReason = `Unusually high amount ($${amt}) for utility / mobile recharge bill payment`;
      severity = 'High';
    } else if (category === 'Travel' && lowDesc.includes('irctc') && amt > 1000) {
      isAnomaly = 1;
      anomalyReason = `Unusually high amount ($${amt}) for train ticketing services`;
      severity = 'High';
    }
  }

  return {
    category,
    is_anomaly: isAnomaly,
    anomaly_reason: anomalyReason,
    severity
  };
}

async function classifyBatchWithGemini(transactions) {
  const apiKey = process.env.GEMINI_API_KEY;
  if (!apiKey || apiKey === 'YOUR_GEMINI_API_KEY') {
    console.warn('GEMINI_API_KEY is not set. Using local rule-based fallback classifier.');
    return transactions.map(tx => ({ ...tx, ...localFallbackClassifier(tx) }));
  }

  try {
    const genAI = new GoogleGenerativeAI(apiKey);
    const model = genAI.getGenerativeModel({ 
      model: 'gemini-1.5-flash',
      generationConfig: { 
        responseMimeType: 'application/json' 
      }
    });

    const cleanInput = transactions.map((tx, idx) => ({
      index: idx,
      date: tx.date,
      description: tx.description,
      amount_usd: tx.amountUsd,
      original_currency: tx.originalCurrency,
      existing_category: tx.category || null,
      notes: tx.notes || null
    }));

    const prompt = `
You are a financial transaction analyzer and compliance officer. Your job is to classify each transaction and flag anomalies.
You are given a JSON array of transactions.

For each transaction, return:
1. "category": Choose the most appropriate category. Must be exactly one of: ${VALID_CATEGORIES.join(', ')}. If "existing_category" is provided and is one of the valid categories, you should preserve it.
2. "is_anomaly": A boolean (true/false) indicating if the transaction is suspicious or an anomaly. Flag anomalies for:
   - Amounts >= $5000.
   - Descriptions containing keywords indicating high risk (e.g., offshore, suspicious, gambling, shell, tax haven).
   - "notes" containing "SUSPICIOUS" or "Duplicate?".
   - Mismatched or unusually large amounts for everyday transactions (e.g. taxi rides, mobile recharges, food deliveries exceeding $500 USD, or train tickets exceeding $1000 USD).
3. "anomaly_reason": A short string explaining why it was flagged as an anomaly, or null if is_anomaly is false.
4. "severity": One of "Low", "Medium", "High". If is_anomaly is true, set to "Medium" or "High" accordingly. Otherwise set to "Low".

Format your output exactly as a JSON array of objects. Each object must contain the "index" matching the input, and the classified/flagged fields.
Example output format:
[
  {
    "index": 0,
    "category": "Entertainment",
    "is_anomaly": false,
    "anomaly_reason": null,
    "severity": "Low"
  }
]

Input data to process:
${JSON.stringify(cleanInput, null, 2)}
`;

    const result = await model.generateContent(prompt);
    const responseText = result.response.text();
    const classifications = JSON.parse(responseText);

    return transactions.map((tx, idx) => {
      const classification = classifications.find(c => c.index === idx);
      if (classification) {
        return {
          ...tx,
          category: VALID_CATEGORIES.includes(classification.category) ? classification.category : 'Miscellaneous',
          is_anomaly: classification.is_anomaly ? 1 : 0,
          anomaly_reason: classification.is_anomaly ? (classification.anomaly_reason || 'Flagged by LLM') : null,
          severity: classification.severity || 'Low'
        };
      }
      return { ...tx, ...localFallbackClassifier(tx) };
    });
  } catch (error) {
    console.error('Gemini API call failed, falling back to rule-based classification. Error:', error.message);
    return transactions.map(tx => ({ ...tx, ...localFallbackClassifier(tx) }));
  }
}

module.exports = {
  classifyBatchWithGemini,
  localFallbackClassifier,
  VALID_CATEGORIES
};
