/**
 * API Routes Configuration
 */

const express = require('express');
const multer = require('multer');
const path = require('path');
const fs = require('fs');
const { v4: uuidv4 } = require('uuid');

const jobController = require('../controllers/jobController');

const router = express.Router();

// Resolve upload directory to root of workspace
const UPLOADS_DIR = path.resolve(__dirname, '../../uploads');
if (!fs.existsSync(UPLOADS_DIR)) {
  fs.mkdirSync(UPLOADS_DIR, { recursive: true });
}

// Multer storage engine
const storage = multer.diskStorage({
  destination: (req, file, cb) => {
    cb(null, UPLOADS_DIR);
  },
  filename: (req, file, cb) => {
    const jobId = uuidv4();
    const ext = path.extname(file.originalname) || '.csv';
    cb(null, `${jobId}${ext}`);
  }
});

// CSV format filter
const fileFilter = (req, file, cb) => {
  const ext = path.extname(file.originalname).toLowerCase();
  if (ext === '.csv' || file.mimetype === 'text/csv' || file.mimetype === 'application/vnd.ms-excel') {
    cb(null, true);
  } else {
    cb(new Error('Only CSV files are allowed.'), false);
  }
};

const upload = multer({ storage, fileFilter });

// Define MVC routes
router.post('/upload', upload.single('file'), jobController.uploadCsv.bind(jobController));
router.get('/jobs/:jobId', jobController.getJobStatus.bind(jobController));
router.get('/jobs/:jobId/transactions', jobController.getTransactions.bind(jobController));

module.exports = router;
