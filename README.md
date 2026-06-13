# Financial Transaction Processor

An asynchronous, containerized financial transaction ingestion and auditing pipeline built using **FastAPI**, **Celery**, **Redis**, and **PostgreSQL**. The system parses uploaded CSV financial records, cleans the data, runs rule-based and statistical anomaly detection, batches transaction categorization using Gemini 1.5 Flash, and creates LLM compliance summaries.

---

## 🛠️ Technology Stack
- **API Framework**: FastAPI (Python)
- **Task Worker**: Celery
- **Message Broker / Cache**: Redis
- **Database**: PostgreSQL (SQLAlchemy ORM)
- **Containerization**: Docker & Docker Compose
- **LLM Engine**: Google Gemini 1.5 Flash API (with robust offline rule-based fallback)

---

## 🚀 Setup & Execution

Everything (database, Redis, task queue, worker, and FastAPI webserver) is fully orchestrated via Docker Compose. No manual installation or host dependency configuration is required.

### 1. Environment Variable Setup
Create a `.env` file in the root directory and add your Gemini API key:
```env
GEMINI_API_KEY=your_actual_gemini_api_key
```
*(If the key is omitted or left as `YOUR_GEMINI_API_KEY`, the application will seamlessly fall back to an intelligent, local, rule-based auditing and narrative generator.)*

### 2. Boot the Entire Stack
Run the following command in the project root:
```bash
docker compose up --build -d
```
This will:
1. Start PostgreSQL (with a health check).
2. Start Redis.
3. Start the FastAPI web application (waiting for PG/Redis healthiness).
4. Start the Celery task worker.
5. Auto-run database schema migrations to set up and extend the schema.

---

## 📡 API Endpoints & `curl` Examples

### 1. Health Check
Checks API container readiness.
```bash
curl -X GET http://localhost:3000/health
```

### 2. Upload Transactions CSV (`POST /jobs/upload`)
Ingests a CSV file, validates it, schedules processing, and returns a tracking job ID.
```bash
curl -X POST http://localhost:3000/jobs/upload \
  -F "file=@transactions.csv"
```
**Response Format**:
```json
{
  "success": true,
  "job_id": "7bf8e714-abf1-4b92-b5b8-764ef9350296",
  "jobId": "7bf8e714-abf1-4b92-b5b8-764ef9350296",
  "status": "pending",
  "message": "CSV file accepted. Processing started asynchronously."
}
```

### 3. Check Job Status (`GET /jobs/{job_id}/status`)
Returns lowercase job status (`pending`, `processing`, `completed`, or `failed`). If completed, returns high-level summary metrics.
```bash
curl -X GET http://localhost:3000/jobs/7bf8e714-abf1-4b92-b5b8-764ef9350296/status
```
**Response Format (completed)**:
```json
{
  "job_id": "7bf8e714-abf1-4b92-b5b8-764ef9350296",
  "jobId": "7bf8e714-abf1-4b92-b5b8-764ef9350296",
  "status": "completed",
  "progress": 100,
  "summary": {
    "total_records": 95,
    "row_count": 95,
    "duplicates_removed": 10,
    "anomalies_flagged": 33,
    "total_volume_usd": 90264.2,
    "average_transaction_value_usd": 1061.93
  }
}
```

### 4. Fetch Job Results (`GET /jobs/{job_id}/results`)
Retrieves the complete set of processed transactions, flagged compliance anomalies, category spent breakdowns, and the LLM structured narrative report.
```bash
curl -X GET http://localhost:3000/jobs/7bf8e714-abf1-4b92-b5b8-764ef9350296/results
```
**Response Format**:
```json
{
  "success": true,
  "job_id": "7bf8e714-abf1-4b92-b5b8-764ef9350296",
  "cleaned_transactions": [
    {
      "id": "TXN1013",
      "date": "2024-09-05",
      "description": "Swiggy",
      "original_amount": 1722.42,
      "original_currency": "INR",
      "amount_usd": 20.67,
      "status": "SUCCESS",
      "category": "Food",
      "account_id": "ACC002",
      "is_anomaly": false,
      "anomaly_reason": null,
      "severity": "Low"
    }
    // ...
  ],
  "flagged_anomalies": [
    {
      "transaction_id": "TXN1023",
      "date": "2024-10-23",
      "description": "Makemytrip",
      "amount_usd": 961.32,
      "original_currency": "USD",
      "reason": "Statistical outlier: amount ($961.32) exceeds 3x the account's median ($151.6)",
      "severity": "High"
    }
    // ...
  ],
  "category_breakdown": {
    "Food": { "count": 14, "total_usd": 43866.77 }
    // ...
  },
  "narrative_summary": "A total of 85 transactions were processed across 2 currencies. The top merchants by transaction frequency were Ola, Flipkart, Jio Recharge. We identified 33 compliance anomalies requiring further review.",
  "llm_summary": {
    "total_spend_by_currency": {
      "INR": 1339923.0,
      "USD": 74185.14
    },
    "top_3_merchants": ["Ola", "Flipkart", "Jio Recharge"],
    "anomaly_count": 33,
    "spending_narrative": "A total of 85 transactions were processed across 2 currencies...",
    "risk_level": "high"
  }
}
```

### 5. List All Jobs (`GET /jobs`)
Retrieves all historical upload jobs in the system.
```bash
curl -X GET http://localhost:3000/jobs
# Filter by status:
curl -X GET http://localhost:3000/jobs?status=completed
```

---

## 🏗️ Architectural Flow
1. **API Upload**: The user uploads a CSV file through `POST /jobs/upload`. The API records a `pending` job state in PostgreSQL, saves the file locally in `/app/uploads/`, and dispatches a background task payload containing the job ID to Redis.
2. **Worker Processing**: Celery picks up the job from Redis:
   - **Data Cleaning**: Strips currency symbols, standardizes date strings to ISO 8601, and filters exact duplicate raw rows.
   - **Outlier & Brand Anomalies**: Calculates the median spending per account ID dynamically and flags any transaction exceeding $3 \times \text{median}$. Flags any `USD` transactions utilizing domestic brands (`Swiggy`, `Ola`, `IRCTC`).
   - **LLM Classification**: Batches any transactions without a category and classifies them via Gemini 1.5 Flash (with exponential backoff retries).
   - **Structured Narrative**: A single structured LLM summary creates overall analytics (`total_spend_by_currency`, `top_3_merchants`, `anomaly_count`, narrative, `risk_level`) and stores this in the `job_summaries` table.
3. **Completion**: Updates status to `COMPLETED` and marks `completed_at` timestamp.
