# verify.py
import time
import requests
import json

PORT = 3000
URL = f"http://localhost:{PORT}"

def test_flow():
    print("Checking health check...")
    try:
        res = requests.get(f"{URL}/health")
        print("Health check status:", res.status_code, res.json())
    except Exception as e:
        print("Failed to connect to server. Is Docker running? Error:", e)
        return

    print("\n--- Step 1: Uploading CSV file ---")
    try:
        with open("transactions.csv", "rb") as f:
            files = {"file": ("transactions.csv", f, "text/csv")}
            res = requests.post(f"{URL}/api/upload", files=files)
            upload_data = res.json()
            print("Upload Response:", upload_data)
            if not upload_data.get("success"):
                print("Upload failed!")
                return
            job_id = upload_data["jobId"]
    except Exception as e:
        print("Upload request failed:", e)
        return

    print(f"\n--- Step 2: Polling job status for jobId: {job_id} ---")
    completed = False
    for attempt in range(1, 31):
        time.sleep(2)
        try:
            res = requests.get(f"{URL}/api/jobs/{job_id}")
            job_status = res.json()
            print(f"Poll Attempt #{attempt}: Status: {job_status.get('status')} | Progress: {job_status.get('progress')}%")
            if job_status.get("status") == "COMPLETED":
                completed = True
                print("\n==================================================")
                print("SUCCESS: Ingestion Job Completed!")
                print("Structured Summary Report:")
                print(json.dumps(job_status.get("result"), indent=2))
                print("==================================================\n")
                break
            elif job_status.get("status") == "FAILED":
                print("Job failed with error:", job_status.get("error"))
                return
        except Exception as e:
            print("Polling request failed:", e)

    if not completed:
        print("Job did not complete within the timeout period.")
        return

    print("--- Step 3: Fetching Cleaned Transactions List ---")
    try:
        res = requests.get(f"{URL}/api/jobs/{job_id}/transactions")
        tx_data = res.json()
        print(f"Cleaned transactions count: {tx_data.get('count')}")
        print("Sample of processed transactions:")
        print(json.dumps(tx_data.get("transactions")[:5], indent=2))
        
        anomalies = [t for t in tx_data.get("transactions", []) if t.get("is_anomaly")]
        print(f"\nFlagged Anomalies Count: {len(anomalies)}")
        print("Sample Anomalies:")
        print(json.dumps(anomalies[:5], indent=2))
    except Exception as e:
        print("Fetching transactions failed:", e)

if __name__ == "__main__":
    test_flow()
