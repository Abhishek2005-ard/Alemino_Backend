/**
 * Job Controller
 */

const path = require('path');
const jobModel = require('../models/jobModel');
const transactionModel = require('../models/transactionModel');

class JobController {
  /**
   * Upload CSV file handler
   */
  async uploadCsv(req, res) {
    try {
      if (!req.file) {
        return res.status(400).json({
          success: false,
          error: 'No file uploaded. Please upload a CSV file with the key "file".'
        });
      }

      // Multer stores the generated jobId as the file basename
      const jobId = path.basename(req.file.filename, path.extname(req.file.filename));
      const filePath = req.file.path;

      // Create the job in SQLite via Model
      const job = await jobModel.create({ id: jobId, filePath });

      return res.status(202).json({
        success: true,
        jobId: job.id,
        status: job.status,
        message: 'CSV file accepted. Processing started asynchronously.'
      });
    } catch (err) {
      console.error('JobController.uploadCsv error:', err);
      return res.status(500).json({
        success: false,
        error: 'An internal server error occurred while queuing the job.'
      });
    }
  }

  /**
   * Get job status and summary report handler
   */
  async getJobStatus(req, res) {
    const { jobId } = req.params;

    try {
      const job = await jobModel.findById(jobId);
      
      if (!job) {
        return res.status(404).json({
          success: false,
          error: `Job with ID '${jobId}' not found.`
        });
      }

      const response = {
        success: true,
        jobId: job.id,
        status: job.status,
        progress: job.progress,
        created_at: job.created_at,
        updated_at: job.updated_at
      };

      if (job.status === 'COMPLETED') {
        response.result = JSON.parse(job.result);
      } else if (job.status === 'FAILED') {
        response.error = job.error_message;
      } else {
        response.result = null;
      }

      return res.json(response);
    } catch (err) {
      console.error('JobController.getJobStatus error:', err);
      return res.status(500).json({
        success: false,
        error: 'An error occurred while fetching the job status.'
      });
    }
  }

  /**
   * Get job cleaned transactions handler
   */
  async getTransactions(req, res) {
    const { jobId } = req.params;

    try {
      const job = await jobModel.findById(jobId);
      
      if (!job) {
        return res.status(404).json({
          success: false,
          error: `Job with ID '${jobId}' not found.`
        });
      }

      if (job.status !== 'COMPLETED') {
        return res.status(400).json({
          success: false,
          error: `Transactions cannot be retrieved yet. Job is in state '${job.status}' (progress: ${job.progress}%).`
        });
      }

      const transactions = await transactionModel.findByJobId(jobId);

      // Map DB numeric boolean back to true/false for API consumer
      const formattedTransactions = transactions.map(tx => ({
        ...tx,
        is_anomaly: tx.is_anomaly === 1
      }));

      return res.json({
        success: true,
        jobId,
        count: formattedTransactions.length,
        transactions: formattedTransactions
      });
    } catch (err) {
      console.error('JobController.getTransactions error:', err);
      return res.status(500).json({
        success: false,
        error: 'An error occurred while retrieving transactions.'
      });
    }
  }
}

module.exports = new JobController();
