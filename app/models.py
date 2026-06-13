import datetime
from sqlalchemy import Column, String, Integer, Float, ForeignKey, DateTime, Boolean
from sqlalchemy.orm import relationship, declarative_base

Base = declarative_base()

class Job(Base):
    __tablename__ = 'jobs'
    
    id = Column(String, primary_key=True)
    file_path = Column(String, nullable=True)
    filename = Column(String, nullable=True)
    row_count = Column(Integer, nullable=True, default=0)
    
    # Suggested Schema Fields
    row_count_raw = Column(Integer, nullable=True, default=0)
    row_count_clean = Column(Integer, nullable=True, default=0)
    status = Column(String, nullable=False, default='PENDING')  # PENDING, PROCESSING, COMPLETED, FAILED
    progress = Column(Integer, default=0)
    error_message = Column(String, nullable=True)
    result = Column(String, nullable=True)  # JSON string of summary report
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.datetime.utcnow, onupdate=datetime.datetime.utcnow)
    completed_at = Column(DateTime, nullable=True)

class Transaction(Base):
    __tablename__ = 'transactions'
    
    id = Column(String, primary_key=True)
    job_id = Column(String, ForeignKey('jobs.id'), nullable=False)
    
    # Suggested Schema Fields
    txn_id = Column(String, nullable=True)
    date = Column(String, nullable=True)
    merchant = Column(String, nullable=True)
    amount = Column(Float, nullable=True)
    currency = Column(String, nullable=True)
    status = Column(String, nullable=True)
    category = Column(String, nullable=True)
    account_id = Column(String, nullable=True)
    is_anomaly = Column(Integer, default=0)
    anomaly_reason = Column(String, nullable=True)
    
    # LLM category auditing columns
    llm_category = Column(String, nullable=True)
    llm_raw_response = Column(String, nullable=True)
    llm_failed = Column(Boolean, default=False)
    
    # Backward Compatibility Fields
    description = Column(String, nullable=True)
    original_amount = Column(Float, nullable=True)
    original_currency = Column(String, nullable=True)
    amount_usd = Column(Float, nullable=True)
    notes = Column(String, nullable=True)
    severity = Column(String, nullable=True)

class JobSummary(Base):
    __tablename__ = 'job_summaries'
    
    id = Column(String, primary_key=True)
    job_id = Column(String, ForeignKey('jobs.id'), nullable=False)
    total_spend_inr = Column(Float, nullable=True)
    total_spend_usd = Column(Float, nullable=True)
    top_merchants = Column(String, nullable=True)  # JSON string or plain text
    anomaly_count = Column(Integer, nullable=True)
    narrative = Column(String, nullable=True)
    risk_level = Column(String, nullable=True)
