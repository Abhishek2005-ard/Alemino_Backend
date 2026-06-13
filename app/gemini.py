import os
import json
import logging

VALID_CATEGORIES = [
    'Food',
    'Shopping',
    'Travel',
    'Transport',
    'Utilities',
    'Cash Withdrawal',
    'Entertainment',
    'Other'
]

def local_fallback_classifier(tx):
    desc = str(tx.get('description') or '').lower()
    category = 'Other'
    
    # Simple keyword routing
    if any(w in desc for w in ('netflix', 'spotify', 'hulu', 'disney', 'steam', 'cinema', 'movie', 'bookmyshow')):
        category = 'Entertainment'
    elif any(w in desc for w in ('walmart', 'target', 'grocery', 'market', 'food', 'restaurant', 'uber eats', 'cafe', 'starbucks', 'swiggy', 'zomato')):
        category = 'Food'
    elif any(w in desc for w in ('electric', 'water', 'gas', 'power', 'utility', 'phone', 'internet', 'comcast', 'verizon', 'jio')):
        category = 'Utilities'
    elif any(w in desc for w in ('irctc', 'makemytrip', 'flight', 'airline', 'hotel', 'airbnb', 'travel')):
        category = 'Travel'
    elif any(w in desc for w in ('ola', 'uber', 'lyft', 'taxi', 'cab', 'transport')):
        category = 'Transport'
    elif any(w in desc for w in ('amazon', 'flipkart', 'shopping', 'store', 'purchase')):
        category = 'Shopping'
    elif any(w in desc for w in ('atm', 'hdfc atm', 'withdrawal', 'cash')):
        category = 'Cash Withdrawal'

    return {
        'category': category
    }

def classify_batch_with_gemini(transactions):
    api_key = os.environ.get('GEMINI_API_KEY')
    if not api_key or api_key == 'YOUR_GEMINI_API_KEY':
        logging.warning("GEMINI_API_KEY is not set. Using local rule-based fallback classifier.")
        return [{**tx, **local_fallback_classifier(tx)} for tx in transactions]

    try:
        import google.generativeai as genai
        genai.configure(api_key=api_key)
        
        generation_config = {
            "response_mime_type": "application/json"
        }
        
        model = genai.GenerativeModel(
            model_name="gemini-1.5-flash",
            generation_config=generation_config
        )
        
        clean_input = [{
            'index': idx,
            'description': tx.get('description'),
            'amount_usd': tx.get('amountUsd'),
            'original_currency': tx.get('originalCurrency'),
            'notes': tx.get('notes')
        } for idx, tx in enumerate(transactions)]

        prompt = f"""
You are a financial transaction classification engine. Assign the most appropriate category to each transaction.
You must choose exactly one of: {", ".join(VALID_CATEGORIES)}.

For each transaction in the input array, return an object containing the "index" and its assigned "category".

Example output format:
[
  {{
    "index": 0,
    "category": "Entertainment"
  }}
]

Input data to process:
{json.dumps(clean_input, indent=2)}
"""
        response = model.generate_content(prompt)
        classclass = json.loads(response.text)

        result = []
        for idx, tx in enumerate(transactions):
            classification = next((c for c in classclass if c.get('index') == idx), None)
            if classification:
                cat = classification.get('category')
                result.append({
                    **tx,
                    'category': cat if cat in VALID_CATEGORIES else 'Other'
                })
            else:
                result.append({**tx, **local_fallback_classifier(tx)})
        return result
    except Exception as e:
        logging.error(f"Gemini API call failed in classify_batch_with_gemini. Error: {e}")
        raise e

def generate_json_narrative_summary(transactions):
    total_spend_by_currency = {}
    merchant_counts = {}
    anomaly_count = 0
    for tx in transactions:
        curr = tx.get('originalCurrency') or 'USD'
        total_spend_by_currency[curr] = round(total_spend_by_currency.get(curr, 0.0) + (tx.get('originalAmount') or 0.0), 2)
        desc = tx.get('description') or 'Unknown'
        merchant_counts[desc] = merchant_counts.get(desc, 0) + 1
        if tx.get('is_anomaly') == 1:
            anomaly_count += 1
            
    top_merchants = sorted(merchant_counts.items(), key=lambda x: x[1], reverse=True)
    top_3_merchants = [m[0] for m in top_merchants[:3]]

    risk_level = "low"
    if anomaly_count > 5:
        risk_level = "high"
    elif anomaly_count > 0:
        risk_level = "medium"
        
    top_desc = ", ".join(top_3_merchants)
    fallback_narrative = (
        f"A total of {len(transactions)} transactions were processed across {len(total_spend_by_currency)} currencies. "
        f"The top merchants by transaction frequency were {top_desc}. "
        f"We identified {anomaly_count} compliance anomalies requiring further review."
    )
    
    fallback_json = {
        "total_spend_by_currency": total_spend_by_currency,
        "top_3_merchants": top_3_merchants,
        "anomaly_count": anomaly_count,
        "spending_narrative": fallback_narrative,
        "risk_level": risk_level
    }

    api_key = os.environ.get('GEMINI_API_KEY')
    if not api_key or api_key == 'YOUR_GEMINI_API_KEY':
        logging.warning("GEMINI_API_KEY not configured. Using local fallback JSON summary.")
        return fallback_json

    try:
        import google.generativeai as genai
        genai.configure(api_key=api_key)
        
        generation_config = {
            "response_mime_type": "application/json"
        }
        model = genai.GenerativeModel(
            model_name="gemini-1.5-flash",
            generation_config=generation_config
        )
        
        brief_txs = [{
            'description': tx.get('description'),
            'amount_usd': tx.get('amountUsd'),
            'currency': tx.get('originalCurrency'),
            'category': tx.get('category'),
            'is_anomaly': tx.get('is_anomaly') == 1,
            'anomaly_reason': tx.get('anomaly_reason')
        } for tx in transactions]

        prompt = f"""
You are a financial analyst. Analyze the following list of transactions and output a structured JSON summary.
The JSON must contain EXACTLY the following keys:
1. "total_spend_by_currency": A dictionary mapping each currency code (e.g. "USD", "INR") to the sum of "originalAmount" spent in that currency.
2. "top_3_merchants": An array of the top 3 merchants (descriptions) by transaction volume/count.
3. "anomaly_count": The total number of transactions flagged as anomalies.
4. "spending_narrative": A 2-3 sentence professional explanation summarizing the overall spending behavior and any notable compliance alerts.
5. "risk_level": One of "low", "medium", or "high" based on the frequency and severity of anomalies.

Transactions data:
{json.dumps(brief_txs[:50], indent=2)}

Format your output exactly as a JSON object matching this schema.
"""
        response = model.generate_content(prompt)
        parsed_res = json.loads(response.text.strip())
        
        # Ensure all required keys exist
        required_keys = ["total_spend_by_currency", "top_3_merchants", "anomaly_count", "spending_narrative", "risk_level"]
        for key in required_keys:
            if key not in parsed_res:
                parsed_res[key] = fallback_json[key]
        return parsed_res
    except Exception as e:
        logging.error(f"Gemini JSON summary generation failed: {e}")
        # Return fallback if LLM narrative summary generation completely fails
        return fallback_json
