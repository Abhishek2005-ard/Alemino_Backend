const sqlite3 = require('sqlite3').verbose();
const path = require('path');

// Resolve database file to the root workspace directory
const DB_FILE = path.resolve(__dirname, '../../database.sqlite');
const db = new sqlite3.Database(DB_FILE);

// Helper function to run a query (INSERT/UPDATE/DELETE) and return a Promise
function run(sql, params = []) {
  return new Promise((resolve, reject) => {
    db.run(sql, params, function (err) {
      if (err) {
        reject(err);
      } else {
        resolve({ lastID: this.lastID, changes: this.changes });
      }
    });
  });
}

// Helper function to get a single row
function get(sql, params = []) {
  return new Promise((resolve, reject) => {
    db.get(sql, params, (err, row) => {
      if (err) {
        reject(err);
      } else {
        resolve(row);
      }
    });
  });
}

// Helper function to get all rows
function all(sql, params = []) {
  return new Promise((resolve, reject) => {
    db.all(sql, params, (err, rows) => {
      if (err) {
        reject(err);
      } else {
        resolve(rows);
      }
    });
  });
}

// Helper to execute multiple queries sequentially
function exec(sql) {
  return new Promise((resolve, reject) => {
    db.exec(sql, (err) => {
      if (err) {
        reject(err);
      } else {
        resolve();
      }
    });
  });
}

// Initialize the database tables
async function initDb() {
  const jobsTableSql = `
    CREATE TABLE IF NOT EXISTS jobs (
      id TEXT PRIMARY KEY,
      file_path TEXT,
      status TEXT NOT NULL,
      progress INTEGER DEFAULT 0,
      error_message TEXT,
      result TEXT,
      created_at TEXT NOT NULL,
      updated_at TEXT NOT NULL
    );
  `;

  const transactionsTableSql = `
    CREATE TABLE IF NOT EXISTS transactions (
      id TEXT PRIMARY KEY,
      job_id TEXT NOT NULL,
      date TEXT,
      description TEXT,
      original_amount REAL,
      original_currency TEXT,
      amount_usd REAL,
      status TEXT,
      category TEXT,
      account_id TEXT,
      notes TEXT,
      is_anomaly INTEGER DEFAULT 0,
      anomaly_reason TEXT,
      severity TEXT,
      FOREIGN KEY (job_id) REFERENCES jobs (id)
    );
  `;

  await run(jobsTableSql);
  await run(transactionsTableSql);
  console.log('Database initialized successfully.');
}

module.exports = {
  db,
  run,
  get,
  all,
  exec,
  initDb
};
