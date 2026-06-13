/**
 * Job Model
 */

const db = require('../config/db');

class JobModel {
  /**
   * Insert a new ingestion job
   */
  async create({ id, filePath }) {
    const nowIso = new Date().toISOString();
    const sql = `
      INSERT INTO jobs (id, file_path, status, progress, created_at, updated_at)
      VALUES (?, ?, ?, ?, ?, ?)
    `;
    await db.run(sql, [id, filePath, 'PENDING', 0, nowIso, nowIso]);
    return this.findById(id);
  }

  /**
   * Find a job by ID
   */
  async findById(id) {
    const sql = `SELECT * FROM jobs WHERE id = ?`;
    return db.get(sql, [id]);
  }

  /**
   * Find the oldest pending job
   */
  async findPending() {
    const sql = `SELECT * FROM jobs WHERE status = 'PENDING' ORDER BY created_at ASC LIMIT 1`;
    return db.get(sql);
  }

  /**
   * Update job progress
   */
  async updateProgress(id, progress) {
    const sql = `UPDATE jobs SET progress = ?, updated_at = ? WHERE id = ?`;
    await db.run(sql, [progress, new Date().toISOString(), id]);
  }

  /**
   * Mark job as processing
   */
  async markProcessing(id, progress = 5) {
    const sql = `UPDATE jobs SET status = 'PROCESSING', progress = ?, updated_at = ? WHERE id = ?`;
    await db.run(sql, [progress, new Date().toISOString(), id]);
  }

  /**
   * Mark job as completed and save report result
   */
  async markComplete(id, resultReport) {
    const sql = `UPDATE jobs SET status = 'COMPLETED', progress = 100, result = ?, updated_at = ? WHERE id = ?`;
    await db.run(sql, [JSON.stringify(resultReport), new Date().toISOString(), id]);
  }

  /**
   * Mark job as failed with an error message
   */
  async markFailed(id, errorMessage) {
    const sql = `UPDATE jobs SET status = 'FAILED', progress = 0, error_message = ?, updated_at = ? WHERE id = ?`;
    await db.run(sql, [errorMessage, new Date().toISOString(), id]);
  }
}

module.exports = new JobModel();
