require('dotenv').config();

const express = require('express');
const uploadRoutes = require('./routes/upload');
const webhookRoutes = require('./routes/webhook');
const scheduler = require('./services/scheduler');
const driveWatcher = require('./services/driveWatcher');

const app = express();

app.use(express.json());

app.use('/api', uploadRoutes);
app.use('/api', webhookRoutes);

app.get('/health', (_req, res) => res.json({ status: 'ok', timestamp: new Date() }));

app.use((err, _req, res, _next) => {
  console.error('[server] unhandled error:', err);
  res.status(500).json({ error: err.message });
});

const PORT = process.env.PORT || 3000;
app.listen(PORT, () => {
  console.log(`Server listening on :${PORT}`);
  scheduler.start();
  driveWatcher.start();
});

module.exports = app;
