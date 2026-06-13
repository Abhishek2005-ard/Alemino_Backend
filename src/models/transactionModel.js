/**
 * Transaction Model
 */

const db = require('../config/db');

class TransactionModel {
  /**
   * Save multiple cleaned transactions in bulk under a single SQL transaction block
   */
  async bulkCreate(jobId, transactions) {
    await db.run('BEGIN TRANSACTION');
    try {
      const sql = `
        INSERT OR REPLACE INTO transactions (
          id, job_id, date, description, original_amount, original_currency, amount_usd, status, category, account_id, notes, is_anomaly, anomaly_reason, severity
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
      `;
      for (const tx of transactions) {
        await db.run(sql, [
          tx.id,
          jobId,
          tx.date,
          tx.description,
          tx.originalAmount,
          tx.originalCurrency,
          tx.amountUsd,
          tx.status,
          tx.category,
          tx.accountId,
          tx.notes,
          tx.is_anomaly,
          tx.anomaly_reason,
          tx.severity
        ]);
      }
      await db.run('COMMIT');
    } catch (err) {
      await db.run('ROLLBACK');
      throw err;
    }
  }

  /**
   * Get all transactions associated with a job
   */
  async findByJobId(jobId) {
    const sql = `
      SELECT id, date, description, original_amount, original_currency, amount_usd, status, category, account_id, notes, is_anomaly, anomaly_reason, severity
      FROM transactions
      WHERE job_id = ?
    `;
    return db.all(sql, [jobId]);
  }
}

module.exports = new TransactionModel();
