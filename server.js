/**
 * Server Entrypoint
 */

require('dotenv').config();
const db = require('./src/config/db');
const queueService = require('./src/services/queueService');
const app = require('./src/app');

const PORT = process.env.PORT || 3000;

async function startServer() {
  try {
    // 1. Initialize SQLite Database
    await db.initDb();

    // 2. Start the Background Queue worker
    queueService.startWorker();

    // 3. Start Express server listener
    app.listen(PORT, () => {
      console.log(`==================================================`);
      console.log(`MVC Server is running on http://localhost:${PORT}`);
      console.log(`Health Check: http://localhost:${PORT}/health`);
      console.log(`==================================================`);
    });
  } catch (err) {
    console.error('Failed to start server:', err);
    process.exit(1);
  }
}

// Start the server if file is run directly
if (require.main === module) {
  startServer();
}

app.startServer = startServer;
module.exports = app;
