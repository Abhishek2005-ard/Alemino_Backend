/**
 * Queue Service
 */

const fs = require('fs');
const csv = require('csv-parser');
const jobModel = require('../models/jobModel');
const transactionModel = require('../models/transactionModel');
const cleanerService = require('./cleanerService');
const geminiService = require('./geminiService');

let isWorkerRunning = false;
let workerIntervalId = null;

function getRowHash(tx) {
  const dateStr = tx.date || '';
  const descStr = (tx.description || '').toLowerCase().trim();
  const amtStr = String(tx.originalAmount || 0);
  const curStr = (tx.originalCurrency || 'USD').toUpperCase().trim();
  return `${dateStr}|${descStr}|${amtStr}|${curStr}`;
}

function parseCsvFile(filePath) {
  return new Promise((resolve, reject) => {
    const results = [];
    if (!fs.existsSync(filePath)) {
      return reject(new Error(`File not found: ${filePath}`));
    }
    fs.createReadStream(filePath)
      .pipe(csv())
      .on('data', (data) => results.push(data))
      .on('end', () => resolve(results))
      .on('error', (err) => reject(err));
  });
}

async function processJob(job) {
  console.log(`[Worker] Starting job ${job.id}`);
  
  try {
    // 1. Mark status to PROCESSING
    await jobModel.markProcessing(job.id, 5);

    // 2. Parse CSV
    const rawRows = await parseCsvFile(job.file_path);
    if (rawRows.length === 0) {
      throw new Error('CSV file is empty or headers are invalid.');
    }

    await jobModel.updateProgress(job.id, 10);

    // 3. Clean and pre-filter rows
    const cleanedTransactions = [];
    const seenHashes = new Set();
    
    let duplicatesCount = 0;
    let missingOrDirtyFieldsCount = 0;
    let totalVolumeUsd = 0;

    rawRows.forEach((row, index) => {
      const cleaned = cleanerService.cleanTransactionRow(row, index);
      const hash = getRowHash(cleaned);

      if (seenHashes.has(hash)) {
        duplicatesCount++;
      } else {
        seenHashes.add(hash);
        cleanedTransactions.push(cleaned);
        
        if (cleaned.isDirty) {
          missingOrDirtyFieldsCount++;
        }
        totalVolumeUsd += cleaned.amountUsd;
      }
    });

    await jobModel.updateProgress(job.id, 20);

    // 4. Batch transactions and send to LLM
    const batchSize = 25;
    const finalTransactions = [];
    const totalTransactions = cleanedTransactions.length;

    for (let i = 0; i < totalTransactions; i += batchSize) {
      const batch = cleanedTransactions.slice(i, i + batchSize);
      console.log(`[Worker] Classifying batch ${Math.floor(i / batchSize) + 1}/${Math.ceil(totalTransactions / batchSize)} for job ${job.id}`);
      
      const processedBatch = await geminiService.classifyBatchWithGemini(batch);
      finalTransactions.push(...processedBatch);

      const currentProgress = Math.min(85, Math.floor(20 + (i + batch.length) / totalTransactions * 65));
      await jobModel.updateProgress(job.id, currentProgress);
    }

    // 5. Bulk insert transactions to DB using model
    await transactionModel.bulkCreate(job.id, finalTransactions);
    await jobModel.updateProgress(job.id, 90);

    // 6. Generate structured summary report
    const categoryBreakdown = {};
    const anomaliesList = [];

    finalTransactions.forEach(tx => {
      if (!categoryBreakdown[tx.category]) {
        categoryBreakdown[tx.category] = { count: 0, total_usd: 0 };
      }
      categoryBreakdown[tx.category].count++;
      categoryBreakdown[tx.category].total_usd = parseFloat((categoryBreakdown[tx.category].total_usd + tx.amountUsd).toFixed(2));

      if (tx.is_anomaly) {
        anomaliesList.push({
          transaction_id: tx.id,
          date: tx.date,
          description: tx.description,
          amount_usd: tx.amountUsd,
          original_currency: tx.originalCurrency,
          reason: tx.anomaly_reason,
          severity: tx.severity || 'Medium'
        });
      }
    });

    const averageTransactionUsd = totalTransactions > 0 
      ? parseFloat((totalVolumeUsd / totalTransactions).toFixed(2)) 
      : 0;

    const resultReport = {
      summary: {
        total_records_processed: rawRows.length,
        duplicates_removed: duplicatesCount,
        records_with_missing_fields_reconstructed: missingOrDirtyFieldsCount,
        total_volume_usd: parseFloat(totalVolumeUsd.toFixed(2)),
        average_transaction_value_usd: averageTransactionUsd
      },
      category_breakdown: categoryBreakdown,
      anomalies: anomaliesList
    };

    // 7. Complete job
    await jobModel.markComplete(job.id, resultReport);
    console.log(`[Worker] Job ${job.id} completed successfully.`);

  } catch (err) {
    console.error(`[Worker] Error processing job ${job.id}:`, err);
    await jobModel.markFailed(job.id, err.message);
  }
}

async function pollAndProcessJobs() {
  if (isWorkerRunning) return;
  isWorkerRunning = true;

  try {
    const pendingJob = await jobModel.findPending();
    if (pendingJob) {
      await processJob(pendingJob);
    }
  } catch (err) {
    console.error('[Worker] Error in polling loop:', err);
  } finally {
    isWorkerRunning = false;
  }
}

function startWorker(intervalMs = 1500) {
  if (workerIntervalId) {
    console.warn('[Worker] Worker is already started.');
    return;
  }
  console.log('[Worker] Starting background worker polling loop...');
  workerIntervalId = setInterval(pollAndProcessJobs, intervalMs);
}

function stopWorker() {
  if (workerIntervalId) {
    clearInterval(workerIntervalId);
    workerIntervalId = null;
    console.log('[Worker] Stopped background worker polling loop.');
  }
}

module.exports = {
  startWorker,
  stopWorker,
  processJob
};
