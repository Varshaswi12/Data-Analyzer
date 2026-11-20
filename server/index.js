import express from 'express';
import cors from 'cors';
import dotenv from 'dotenv';
import path from 'path';
import { fileURLToPath } from 'url';
import mongoose from 'mongoose';
import { connectDB } from './db.js';
import filesRouter from './routes/files.js';

// Resolve project root .env
const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
dotenv.config({ path: path.resolve(__dirname, '../.env') });

const app = express();
const PORT = process.env.PORT || 5000;
const MONGODB_URI = process.env.MONGODB_URI || 'mongodb://127.0.0.1:27017/filespace';

// Middleware
app.use(cors());
app.use(express.json());
app.use(express.urlencoded({ extended: true }));

// Health and DB connection status
app.get('/api/health', (req, res) => {
  const isConnected = mongoose.connection.readyState === 1;
  res.json({
    status: 'ok',
    uptime: process.uptime(),
    database: {
      connected: isConnected,
      state: isConnected ? 'connected' : 'disconnected',
      host: mongoose.connection.host || null,
      name: mongoose.connection.name || null,
      isAtlas: (process.env.MONGODB_URI || '').includes('mongodb+srv')
    }
  });
});

// Mount File Routes
app.use('/api/files', filesRouter);

// Global Error Handler
app.use((err, req, res, next) => {
  console.error('[Server Error]', err);
  res.status(err.status || 500).json({
    success: false,
    message: err.message || 'Internal Server Error'
  });
});

// Start Server & Connect Database
async function startServer() {
  try {
    await connectDB();
  } catch (err) {
    console.error(
      `[MongoDB] Connection failed.\n` +
      `Check your MONGODB_URI in .env (if using MongoDB Atlas, check your username, password, and IP whitelist in Atlas Network Access).`
    );
  }

  app.listen(PORT, () => {
    console.log(`[Server] Express API server running on http://localhost:${PORT}`);
    console.log(`[Server] Health check available at http://localhost:${PORT}/api/health`);
  });
}

startServer();
