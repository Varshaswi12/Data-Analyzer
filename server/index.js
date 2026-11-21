import express from 'express';
import cors from 'cors';
import dotenv from 'dotenv';
import path from 'path';
import { fileURLToPath } from 'url';
import mongoose from 'mongoose';
import { connectDB } from './db.js';
import filesRouter from './routes/files.js';
import chatRouter from './routes/chat.js';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
dotenv.config({ path: path.resolve(__dirname, '../.env') });

const app = express();
const PORT = process.env.PORT || 5000;

app.use(cors());
app.use(express.json());
app.use(express.urlencoded({ extended: true }));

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

app.use('/api/files', filesRouter);
app.use('/api/chat', chatRouter);

app.use((err, req, res, next) => {
  console.error('[Server Error]', err);
  res.status(err.status || 500).json({
    success: false,
    message: err.message || 'Internal Server Error'
  });
});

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