/**
 * Integration Test & Verification Script
 */

const fs = require('fs');
const path = require('path');

const PORT = 3000;
const CSV_FILE_PATH = path.join(__dirname, 'transactions.csv');

function sleep(ms) {
  return new Promise(resolve => setTimeout(resolve, ms));
}

async function runVerification() {
  console.log('Checking server health...');
  
  let serverStarted = false;
  try {
    const checkRes = await fetch(`http://localhost:${PORT}/health`);
    if (checkRes.ok) {
      console.log('Detected running server on port 3000. Skipping local Node.js server startup.');
      serverStarted = true;
    }
  } catch (e) {
    console.log('No active server detected on port 3000. Starting local Node.js server...');
    const app = require('./server');
    await app.startServer();
    await sleep(1500);
    serverStarted = true;
  }

  console.log('\n--- Step 1: Uploading CSV file ---');
  if (!fs.existsSync(CSV_FILE_PATH)) {
    console.error(`Error: Mock file not found at ${CSV_FILE_PATH}`);
    process.exit(1);
  }

  // Create FormData for upload using Node 20+ globals
  const formData = new FormData();
  const fileBuffer = fs.readFileSync(CSV_FILE_PATH);
  const blob = new Blob([fileBuffer], { type: 'text/csv' });
  formData.append('file', blob, 'transactions.csv');

  let jobId;
  try {
    const uploadRes = await fetch(`http://localhost:${PORT}/api/upload`, {
      method: 'POST',
      body: formData
    });

    const uploadData = await uploadRes.json();
    console.log('Upload Response:', JSON.stringify(uploadData, null, 2));

    if (!uploadData.success) {
      throw new Error(uploadData.error || 'Upload failed');
    }

    jobId = uploadData.jobId;
  } catch (err) {
    console.error('Failed to upload CSV:', err);
    process.exit(1);
  }

  console.log(`\n--- Step 2: Polling job status for jobId: ${jobId} ---`);
  let jobCompleted = false;
  let attempts = 0;
  const maxAttempts = 30;

  while (!jobCompleted && attempts < maxAttempts) {
    attempts++;
    console.log(`Poll Attempt #${attempts}...`);

    try {
      const pollRes = await fetch(`http://localhost:${PORT}/api/jobs/${jobId}`);
      const jobStatus = await pollRes.json();

      console.log(`Status: ${jobStatus.status} | Progress: ${jobStatus.progress}%`);

      if (jobStatus.status === 'COMPLETED') {
        jobCompleted = true;
        console.log('\n==================================================');
        console.log('SUCCESS: Ingestion Job Completed!');
        console.log('Structured Summary Report:');
        console.log(JSON.stringify(jobStatus.result, null, 2));
        console.log('==================================================\n');
        break;
      } else if (jobStatus.status === 'FAILED') {
        console.error('Job failed with error:', jobStatus.error);
        process.exit(1);
      }
    } catch (err) {
      console.error('Error polling job status:', err);
    }

    await sleep(2000);
  }

  if (!jobCompleted) {
    console.error('Job did not complete within the timeout period.');
    process.exit(1);
  }

  console.log('--- Step 3: Fetching Cleaned Transactions List ---');
  try {
    const txRes = await fetch(`http://localhost:${PORT}/api/jobs/${jobId}/transactions`);
    const txData = await txRes.json();

    console.log(`Cleaned transactions count: ${txData.count}`);
    console.log('Sample of processed transactions:');
    console.log(JSON.stringify(txData.transactions.slice(0, 5), null, 2));
    
    // Check if anomalies were flagged
    const anomalies = txData.transactions.filter(t => t.is_anomaly);
    console.log(`\nFlagged Anomalies Count: ${anomalies.length}`);
    console.log('Flagged Anomalies:');
    console.log(JSON.stringify(anomalies, null, 2));

  } catch (err) {
    console.error('Failed to retrieve transactions:', err);
    process.exit(1);
  }

  console.log('\nVerification completed successfully. Exiting.');
  process.exit(0);
}

// Kickoff verification
runVerification();
