import os
import csv
import json
import time
import random
import logging
import datetime
from collections import defaultdict
from celery import Celery
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from .models import Job, Transaction, JobSummary
from .cleaner import clean_transaction_row
from .gemini import classify_batch_with_gemini, generate_json_narrative_summary

REDIS_URL = os.environ.get('REDIS_URL', 'redis://localhost:6379/0')
celery_app = Celery('tasks', broker=REDIS_URL, backend=REDIS_URL)

DATABASE_URL = os.environ.get('DATABASE_URL', 'postgresql://postgres:postgres@db:5432/postgres')
engine = create_engine(DATABASE_URL)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

def call_llm_with_retry(func, *args, max_retries=3, initial_backoff=1.0, **kwargs):
    backoff = initial_backoff
    for attempt in range(max_retries + 1):
        try:
            return func(*args, **kwargs)
        except Exception as e:
            if attempt == max_retries:
                logging.error(f"All {max_retries} retries failed for LLM call: {e}")
                raise e
            sleep_time = backoff * (2 ** attempt) + random.uniform(0.0, 0.1)
            logging.warning(f"LLM call failed (attempt {attempt + 1}/{max_retries + 1}). Retrying in {sleep_time:.2f}s... Error: {e}")
            time.sleep(sleep_time)

@celery_app.task(bind=True)
def process_ingestion_job(self, job_id, file_path):
    logging.info(f"Starting Celery job {job_id} for file {file_path}")
    db_session = SessionLocal()
    try:
        # 1. Update job status to PROCESSING
        job = db_session.query(Job).filter(Job.id == job_id).first()
        if not job:
            logging.error(f"Job {job_id} not found in DB.")
            return
        job.status = 'PROCESSING'
        job.progress = 5
        db_session.commit()

        # 2. Parse CSV
        if not os.path.exists(file_path):
            raise FileNotFoundError(f"CSV file not found at {file_path}")

        raw_rows = []
        with open(file_path, 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            for row in reader:
                raw_rows.append(row)

        if not raw_rows:
            raise ValueError("CSV file is empty or headers are invalid.")

        job.row_count = len(raw_rows)
        job.progress = 10
        db_session.commit()

        # 3. Clean, pre-filter, and remove exact duplicates
        cleaned_transactions = []
        seen_raw_hashes = set()
        duplicates_count = 0
        missing_or_dirty_count = 0
        total_volume_usd = 0.0

        for idx, row in enumerate(raw_rows):
            # Check exact duplicates based on all field values
            row_items = tuple(sorted((k, str(v or '')) for k, v in row.items()))
            if row_items in seen_raw_hashes:
                duplicates_count += 1
                continue
            seen_raw_hashes.add(row_items)

            cleaned = clean_transaction_row(row, idx)
            cleaned_transactions.append(cleaned)
            if cleaned.get('isDirty'):
                missing_or_dirty_count += 1
            total_volume_usd += cleaned.get('amountUsd') or 0.0

        job.progress = 20
        db_session.commit()

        # 4. Anomaly Detection (Statistical Outlier & Domestic Brands in USD)
        # Group by accountId to compute median
        account_txs = defaultdict(list)
        for tx in cleaned_transactions:
            acc_id = tx.get('accountId') or 'unknown'
            account_txs[acc_id].append(tx)

        account_medians = {}
        for acc_id, tx_list in account_txs.items():
            amounts = [t['amountUsd'] for t in tx_list if t['amountUsd'] is not None]
            if amounts:
                sorted_amounts = sorted(amounts)
                n = len(sorted_amounts)
                if n % 2 == 1:
                    median = sorted_amounts[n // 2]
                else:
                    median = (sorted_amounts[n // 2 - 1] + sorted_amounts[n // 2]) / 2.0
                account_medians[acc_id] = median
            else:
                account_medians[acc_id] = 0.0

        anomalies_list = []
        for tx in cleaned_transactions:
            acc_id = tx.get('accountId') or 'unknown'
            median = account_medians.get(acc_id, 0.0)
            amt = tx['amountUsd']
            desc_lower = (tx.get('description') or '').lower()
            
            is_anomaly = 0
            anomaly_reason = None
            severity = 'Low'

            # Rule 1: Exceeds 3x the account's median
            if median > 0 and (amt > 3 * median):
                is_anomaly = 1
                anomaly_reason = f"Statistical outlier: amount (${amt}) exceeds 3x the account's median (${round(median, 2)})"
                severity = 'High'
            
            # Rule 2: Domestic-only brand paid in USD
            is_domestic_brand = any(brand in desc_lower for brand in ('swiggy', 'ola', 'irctc'))
            if tx.get('originalCurrency') == 'USD' and is_domestic_brand:
                is_anomaly = 1
                brand_name = [b for b in ('swiggy', 'ola', 'irctc') if b in desc_lower][0].title()
                anomaly_reason = f"Domestic-only brand {brand_name} paid in USD"
                severity = 'High'

            # Rule 3: High value transactions >= 5000 USD
            if amt >= 5000:
                is_anomaly = 1
                anomaly_reason = f"Transaction amount (${amt}) is unusually high (>= $5000)"
                severity = 'High'
            
            # Rule 4: Suspicious/Duplicate notes
            notes_str = str(tx.get('notes') or '').lower()
            if 'suspicious' in notes_str:
                is_anomaly = 1
                anomaly_reason = 'Flagged as suspicious in transaction notes'
                severity = 'High'
            elif 'duplicate' in notes_str:
                is_anomaly = 1
                anomaly_reason = 'Flagged as potential duplicate in transaction notes'
                severity = 'Medium'
                
            # Rule 5: Description keywords check
            if any(w in desc_lower for w in ('suspicious', 'offshore', 'gambling', 'shell', 'tax haven')):
                is_anomaly = 1
                anomaly_reason = f"High risk keywords detected in description: \"{tx.get('description')}\""
                severity = 'High'

            # Rule 6: Category specific thresholds
            cat = tx.get('category')
            if cat == 'Food' and amt > 500:
                is_anomaly = 1
                anomaly_reason = f"Unusually high amount (${amt}) for food delivery / restaurant services"
                severity = 'High'
            elif cat == 'Transport' and amt > 500:
                is_anomaly = 1
                anomaly_reason = f"Unusually high amount (${amt}) for taxi ride / transport services"
                severity = 'High'
            elif cat == 'Utilities' and amt > 500:
                is_anomaly = 1
                anomaly_reason = f"Unusually high amount (${amt}) for utility / mobile recharge bill payment"
                severity = 'High'
            elif cat == 'Travel' and 'irctc' in desc_lower and amt > 1000:
                is_anomaly = 1
                anomaly_reason = f"Unusually high amount (${amt}) for train ticketing services"
                severity = 'High'

            tx['is_anomaly'] = is_anomaly
            tx['anomaly_reason'] = anomaly_reason
            tx['severity'] = severity

            if is_anomaly == 1:
                anomalies_list.append({
                    'transaction_id': tx['id'],
                    'date': tx['date'],
                    'description': tx['description'],
                    'amount_usd': tx['amountUsd'],
                    'original_currency': tx['originalCurrency'],
                    'reason': tx['anomaly_reason'],
                    'severity': tx['severity']
                })

        # 5. Batch Classify only Uncategorised transactions with LLM retry mechanism
        to_classify = [tx for tx in cleaned_transactions if tx['category'] == 'Uncategorised']
        classified_txs = []
        batch_size = 25

        if to_classify:
            for i in range(0, len(to_classify), batch_size):
                batch = to_classify[i:i + batch_size]
                try:
                    processed = call_llm_with_retry(classify_batch_with_gemini, batch)
                    classified_txs.extend(processed)
                except Exception as e:
                    logging.error(f"All retries failed for classification batch {i // batch_size + 1}. Marking as llm_failed. Error: {e}")
                    for tx in batch:
                        tx['category'] = 'llm_failed'
                    classified_txs.extend(batch)
        
        # Merge classified transactions back
        final_transactions = []
        classified_map = {tx['id']: tx for tx in classified_txs}
        for tx in cleaned_transactions:
            if tx['id'] in classified_map:
                final_transactions.append(classified_map[tx['id']])
            else:
                final_transactions.append(tx)

        # 6. Bulk insert transactions to PostgreSQL
        for tx in final_transactions:
            # Check if this was classified by LLM or fallback
            llm_cat = None
            llm_f = False
            if tx['id'] in classified_map:
                llm_cat = tx['category']
                if tx['category'] == 'llm_failed':
                    llm_f = True

            db_tx = Transaction(
                id=tx['id'],
                job_id=job_id,
                txn_id=tx['id'],
                date=tx['date'],
                merchant=tx['description'],
                amount=tx['originalAmount'],
                currency=tx['originalCurrency'],
                status=tx['status'],
                category=tx['category'],
                account_id=tx['accountId'],
                is_anomaly=tx['is_anomaly'],
                anomaly_reason=tx['anomaly_reason'],
                
                # LLM fields
                llm_category=llm_cat,
                llm_raw_response=json.dumps({'category': llm_cat}) if llm_cat else None,
                llm_failed=llm_f,

                # Backward compatibility
                description=tx['description'],
                original_amount=tx['originalAmount'],
                original_currency=tx['originalCurrency'],
                amount_usd=tx['amountUsd'],
                notes=tx['notes'],
                severity=tx['severity']
            )
            db_session.merge(db_tx) # inserts or updates
        
        job.progress = 85
        db_session.commit()

        # 7. Generate category spend breakdown and compile LLM narrative summary
        category_breakdown = {}
        for tx in final_transactions:
            cat = tx['category']
            if cat not in category_breakdown:
                category_breakdown[cat] = {'count': 0, 'total_usd': 0.0}
            category_breakdown[cat]['count'] += 1
            category_breakdown[cat]['total_usd'] = round(category_breakdown[cat]['total_usd'] + tx['amountUsd'], 2)

        # LLM Narrative Summary with retry
        llm_summary = call_llm_with_retry(generate_json_narrative_summary, final_transactions)

        avg_val = round(total_volume_usd / len(final_transactions), 2) if final_transactions else 0.0
        
        report = {
            'summary_stats': {
                'total_records': len(raw_rows),
                'row_count': len(raw_rows),
                'duplicates_removed': duplicates_count,
                'records_with_missing_fields_reconstructed': missing_or_dirty_count,
                'total_volume_usd': round(total_volume_usd, 2),
                'average_transaction_value_usd': avg_val,
                'anomalies_flagged': len(anomalies_list)
            },
            'category_breakdown': category_breakdown,
            'llm_summary': llm_summary
        }

        # 8. Complete job and create JobSummary
        job.status = 'COMPLETED'
        job.progress = 100
        job.result = json.dumps(report)
        job.row_count_raw = len(raw_rows)
        job.row_count_clean = len(final_transactions)
        job.completed_at = datetime.datetime.utcnow()

        # Insert JobSummary record
        usd_spend = round(total_volume_usd, 2)
        inr_spend = round(total_volume_usd / 0.012, 2)

        db_summary = JobSummary(
            id=f"summary_{job_id}",
            job_id=job_id,
            total_spend_inr=inr_spend,
            total_spend_usd=usd_spend,
            top_merchants=json.dumps(llm_summary.get('top_3_merchants', [])),
            anomaly_count=llm_summary.get('anomaly_count', 0),
            narrative=llm_summary.get('spending_narrative', ''),
            risk_level=llm_summary.get('risk_level', 'low')
        )
        db_session.merge(db_summary)

        db_session.commit()
        logging.info(f"Celery job {job_id} completed successfully.")

    except Exception as e:
        logging.error(f"Error processing job {job_id}: {e}", exc_info=True)
        db_session.rollback()
        job = db_session.query(Job).filter(Job.id == job_id).first()
        if job:
            job.status = 'FAILED'
            job.progress = 0
            job.error_message = str(e)
            db_session.commit()
    finally:
        db_session.close()
