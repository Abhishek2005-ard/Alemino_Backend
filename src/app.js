/**
 * Express Application Configurer
 */

const express = require('express');
const multer = require('multer');
const apiRoutes = require('./routes/apiRoutes');

const app = express();

// Express middlewares
app.use(express.json());

// Mount MVC API routes
app.use('/api', apiRoutes);

// Health check endpoint
app.get('/health', (req, res) => {
  res.json({
    status: 'healthy',
    timestamp: new Date().toISOString(),
    uptime: process.uptime()
  });
});

// Multer and general error-handling middleware
app.use((err, req, res, next) => {
  if (err instanceof multer.MulterError) {
    return res.status(400).json({ success: false, error: `Multer upload error: ${err.message}` });
  }
  if (err) {
    return res.status(400).json({ success: false, error: err.message });
  }
  next();
});

module.exports = app;
