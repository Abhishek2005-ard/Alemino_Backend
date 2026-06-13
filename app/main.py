import os
import uuid
import json
import shutil
import logging
from fastapi import FastAPI, UploadFile, File, HTTPException, Depends, Query
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker, Session
from .models import Base, Job, Transaction
from .tasks import process_ingestion_job

DATABASE_URL = os.environ.get('DATABASE_URL', 'postgresql://postgres:postgres@db:5432/postgres')
engine = create_engine(DATABASE_URL)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# Auto migrate on startup
Base.metadata.create_all(bind=engine)

# Check & add columns if they do not exist
try:
    with engine.connect() as conn:
        # 1. Update jobs table
        job_columns = {
            'filename': 'VARCHAR',
            'row_count': 'INTEGER DEFAULT 0',
            'row_count_raw': 'INTEGER DEFAULT 0',
            'row_count_clean': 'INTEGER DEFAULT 0',
            'completed_at': 'TIMESTAMP'
        }
        for col_name, col_type in job_columns.items():
            res = conn.execute(text(f"SELECT column_name FROM information_schema.columns WHERE table_name='jobs' AND column_name='{col_name}'"))
            if not res.fetchone():
                conn.execute(text(f"ALTER TABLE jobs ADD COLUMN {col_name} {col_type}"))
                conn.commit()
                
        # 2. Update transactions table
        txn_columns = {
            'txn_id': 'VARCHAR',
            'merchant': 'VARCHAR',
            'amount': 'FLOAT',
            'currency': 'VARCHAR',
            'llm_category': 'VARCHAR',
            'llm_raw_response': 'VARCHAR',
            'llm_failed': 'BOOLEAN DEFAULT FALSE'
        }
        for col_name, col_type in txn_columns.items():
            res = conn.execute(text(f"SELECT column_name FROM information_schema.columns WHERE table_name='transactions' AND column_name='{col_name}'"))
            if not res.fetchone():
                conn.execute(text(f"ALTER TABLE transactions ADD COLUMN {col_name} {col_type}"))
                conn.commit()
except Exception as e:
    logging.error(f"Migration error: {e}")

app = FastAPI(title="Financial Transaction Processor API")

# Dependency for DB session
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

# Ensure uploads dir exists
UPLOADS_DIR = "/app/uploads"
os.makedirs(UPLOADS_DIR, exist_ok=True)

@app.get("/health")
def health_check():
    return {
        "status": "healthy",
        "service": "FastAPI Transaction Processor"
    }

@app.post("/jobs/upload")
def upload_csv(file: UploadFile = File(...), db: Session = Depends(get_db)):
    filename = file.filename
    ext = os.path.splitext(filename)[1].lower()
    if ext != '.csv':
        raise HTTPException(status_code=400, detail="Only CSV files are allowed.")
    
    # Create Job ID
    job_id = str(uuid.uuid4())
    save_path = os.path.join(UPLOADS_DIR, f"{job_id}{ext}")
    
    # Save file
    try:
        with open(save_path, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to save uploaded file: {e}")
    
    # Create Job in PostgreSQL
    job = Job(id=job_id, file_path=save_path, filename=filename, status='PENDING', progress=0)
    db.add(job)
    db.commit()
    db.refresh(job)
    
    # Kickoff Celery task
    process_ingestion_job.delay(job_id, save_path)
    
    return {
        "success": True,
        "job_id": job_id,
        "jobId": job_id,
        "status": "pending",
        "message": "CSV file accepted. Processing started asynchronously."
    }

@app.post("/api/upload")
def upload_csv_api(file: UploadFile = File(...), db: Session = Depends(get_db)):
    return upload_csv(file, db)

@app.get("/jobs/{job_id}/status")
def get_job_status(job_id: str, db: Session = Depends(get_db)):
    job = db.query(Job).filter(Job.id == job_id).first()
    if not job:
        raise HTTPException(status_code=404, detail=f"Job with ID '{job_id}' not found.")
    
    status_lower = job.status.lower()
    
    response = {
        "job_id": job.id,
        "jobId": job.id,
        "status": status_lower,
        "progress": job.progress
    }
    
    if status_lower == 'completed' and job.result:
        report = json.loads(job.result)
        summary_data = report.get('summary_stats', {})
        response["summary"] = {
            "total_records": summary_data.get('total_records', 0),
            "row_count": job.row_count or summary_data.get('row_count', 0),
            "duplicates_removed": summary_data.get('duplicates_removed', 0),
            "anomalies_flagged": summary_data.get('anomalies_flagged', 0),
            "total_volume_usd": summary_data.get('total_volume_usd', 0.0),
            "average_transaction_value_usd": summary_data.get('average_transaction_value_usd', 0.0)
        }
    elif status_lower == 'failed':
        response["error"] = job.error_message
        
    return response

@app.get("/api/jobs/{job_id}")
def get_job_status_api(job_id: str, db: Session = Depends(get_db)):
    job = db.query(Job).filter(Job.id == job_id).first()
    if not job:
        raise HTTPException(status_code=404, detail=f"Job with ID '{job_id}' not found.")
    
    response = {
        "success": True,
        "jobId": job.id,
        "status": job.status,
        "progress": job.progress,
        "created_at": job.created_at.isoformat() if job.created_at else None,
        "updated_at": job.updated_at.isoformat() if job.updated_at else None
    }
    
    if job.status == 'COMPLETED':
        response["result"] = json.loads(job.result) if job.result else None
    elif job.status == 'FAILED':
        response["error"] = job.error_message
    else:
        response["result"] = None
        
    return response

@app.get("/jobs/{job_id}/results")
def get_job_results(job_id: str, db: Session = Depends(get_db)):
    job = db.query(Job).filter(Job.id == job_id).first()
    if not job:
        raise HTTPException(status_code=404, detail=f"Job with ID '{job_id}' not found.")
    
    if job.status.lower() != 'completed':
        raise HTTPException(
            status_code=400, 
            detail=f"Results cannot be retrieved yet. Job is in status '{job.status.lower()}'."
        )
        
    report = json.loads(job.result) if job.result else {}
    
    # Retrieve all transaction records
    txs = db.query(Transaction).filter(Transaction.job_id == job_id).all()
    
    cleaned_transactions = []
    flagged_anomalies = []
    
    for tx in txs:
        formatted_tx = {
            "id": tx.id,
            "date": tx.date,
            "description": tx.description,
            "original_amount": tx.original_amount,
            "original_currency": tx.original_currency,
            "amount_usd": tx.amount_usd,
            "status": tx.status,
            "category": tx.category,
            "account_id": tx.account_id,
            "notes": tx.notes,
            "is_anomaly": tx.is_anomaly == 1,
            "anomaly_reason": tx.anomaly_reason,
            "severity": tx.severity
        }
        cleaned_transactions.append(formatted_tx)
        if tx.is_anomaly == 1:
            flagged_anomalies.append({
                "transaction_id": tx.id,
                "date": tx.date,
                "description": tx.description,
                "amount_usd": tx.amount_usd,
                "original_currency": tx.original_currency,
                "reason": tx.anomaly_reason,
                "severity": tx.severity
            })
            
    category_breakdown = report.get('category_breakdown', {})
    llm_summary = report.get('llm_summary', {})
    narrative_summary = llm_summary.get('spending_narrative', '')
    
    return {
        "success": True,
        "job_id": job_id,
        "cleaned_transactions": cleaned_transactions,
        "flagged_anomalies": flagged_anomalies,
        "category_breakdown": category_breakdown,
        "narrative_summary": narrative_summary,
        "llm_summary": llm_summary
    }

@app.get("/api/jobs/{job_id}/transactions")
def get_transactions(job_id: str, db: Session = Depends(get_db)):
    job = db.query(Job).filter(Job.id == job_id).first()
    if not job:
        raise HTTPException(status_code=404, detail=f"Job with ID '{job_id}' not found.")
    
    if job.status != 'COMPLETED':
        raise HTTPException(
            status_code=400, 
            detail=f"Transactions cannot be retrieved yet. Job is in state '{job.status}' (progress: {job.progress}%)."
        )
        
    txs = db.query(Transaction).filter(Transaction.job_id == job_id).all()
    formatted = []
    for tx in txs:
        formatted.append({
            "id": tx.id,
            "date": tx.date,
            "description": tx.description,
            "original_amount": tx.original_amount,
            "original_currency": tx.original_currency,
            "amount_usd": tx.amount_usd,
            "status": tx.status,
            "category": tx.category,
            "account_id": tx.account_id,
            "notes": tx.notes,
            "is_anomaly": tx.is_anomaly == 1,
            "anomaly_reason": tx.anomaly_reason
        })
        
    return {
        "success": True,
        "jobId": job_id,
        "count": len(formatted),
        "transactions": formatted
    }

@app.get("/jobs")
def list_jobs(status: str = Query(None), db: Session = Depends(get_db)):
    query = db.query(Job)
    if status:
        query = query.filter(Job.status.ilike(status))
    jobs = query.order_by(Job.created_at.desc()).all()
    
    formatted = []
    for job in jobs:
        formatted.append({
            "job_id": job.id,
            "status": job.status.lower(),
            "filename": job.filename,
            "row_count": job.row_count or 0,
            "created_at": job.created_at.isoformat() if job.created_at else None
        })
        
    return {
        "success": True,
        "jobs": formatted
    }
