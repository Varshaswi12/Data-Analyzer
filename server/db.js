import mongoose from 'mongoose';
import dns from 'dns';
import dotenv from 'dotenv';
import path from 'path';
import { fileURLToPath } from 'url';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
dotenv.config({ path: path.resolve(__dirname, '../.env') });

// Utility to resolve URI with placeholders and ensure database name
export function getResolvedMongoUri(rawUri) {
  let uri = (rawUri || process.env.MONGODB_URI || 'mongodb://127.0.0.1:27017/filespace').trim();
  
  // Remove surrounding quotes if user copied them with quotes
  if ((uri.startsWith('"') && uri.endsWith('"')) || (uri.startsWith("'") && uri.endsWith("'"))) {
    uri = uri.slice(1, -1);
  }

  const username = (process.env.MONGODB_USERNAME || '').replace(/^["']|["']$/g, '').trim();
  const password = (process.env.MONGODB_PASSWORD || '').replace(/^["']|["']$/g, '').trim();

  // If URI has placeholders like <db_username> or <username>
  if (username) {
    uri = uri.replace(/<db_username>|<username>/gi, encodeURIComponent(username));
  }
  if (password) {
    uri = uri.replace(/<db_password>|<password>/gi, encodeURIComponent(password));
  }

  // Ensure default database name "filespace" if none specified
  if (uri.includes('.mongodb.net')) {
    if (uri.includes('.mongodb.net/?')) {
      uri = uri.replace(/\.mongodb\.net\/\?/, '.mongodb.net/filespace?');
    } else if (uri.endsWith('.mongodb.net/')) {
      uri = uri + 'filespace?retryWrites=true&w=majority';
    } else if (uri.endsWith('.mongodb.net')) {
      uri = uri + '/filespace?retryWrites=true&w=majority';
    } else if (!uri.match(/\.mongodb\.net\/[a-zA-Z0-9_-]+/)) {
      uri = uri.replace(/\.mongodb\.net/, '.mongodb.net/filespace');
    }
  }

  return uri;
}

// Utility to mask password in connection strings for safe logging
export function maskMongoUri(uri) {
  try {
    return uri.replace(/:([^:@]+)@/, ':****@');
  } catch {
    return 'MongoDB URI';
  }
}

export async function connectDB(uri) {
  const mongoUri = getResolvedMongoUri(uri);
  const maskedUri = maskMongoUri(mongoUri);

  // For Windows / ISP DNS resolution issues with SRV records
  if (mongoUri.startsWith('mongodb+srv://')) {
    try {
      dns.setServers(['8.8.8.8', '1.1.1.1']);
    } catch (dnsErr) {
      console.warn('[DNS] Notice setting DNS fallback:', dnsErr.message);
    }
  }

  try {
    mongoose.connection.on('connected', () => {
      console.log(`[MongoDB] Connected successfully to: ${maskedUri}`);
    });

    mongoose.connection.on('error', (err) => {
      console.error(`[MongoDB] Connection error:`, err.message);
    });

    mongoose.connection.on('disconnected', () => {
      console.warn(`[MongoDB] Disconnected from database.`);
    });

    await mongoose.connect(mongoUri, {
      serverSelectionTimeoutMS: 10000 // 10s timeout for cloud clusters like MongoDB Atlas
    });

    return mongoose.connection;
  } catch (error) {
    console.error(`[MongoDB] Initial connection failed to ${maskedUri}:`, error.message);
    throw error;
  }
}

export default connectDB;
