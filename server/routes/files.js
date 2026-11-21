import express from 'express';
import multer from 'multer';
import path from 'path';
import fs from 'fs';
import { fileURLToPath } from 'url';
import mongoose from 'mongoose';
import File from '../models/File.js';
import { extractDocument } from '../services/extractor.js';

const router = express.Router();

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const uploadDir = path.resolve(__dirname, '../../uploads');

// Ensure uploads folder exists
if (!fs.existsSync(uploadDir)) {
  fs.mkdirSync(uploadDir, { recursive: true });
}

// Strict list of allowed document & dataset extensions matching frontend
const ALLOWED_EXTENSIONS = new Set([
  'pdf', 'doc', 'docx', 'txt', 'md', 'rtf', 'odt',
  'ipynb', 'py', 'r',
  'csv', 'tsv', 'xlsx', 'xls', 'json', 'parquet', 'xml'
]);

const getFileExtension = (filename) => {
  return filename.slice((filename.lastIndexOf('.') - 1 >>> 0) + 2).toLowerCase();
};

const formatFileSize = (bytes) => {
  if (bytes === 0) return '0 Bytes';
  const k = 1024;
  const sizes = ['Bytes', 'KB', 'MB', 'GB'];
  const i = Math.floor(Math.log(bytes) / Math.log(k));
  return parseFloat((bytes / Math.pow(k, i)).toFixed(1)) + ' ' + sizes[i];
};

// Use memory storage so we can store binary data directly in MongoDB
const upload = multer({
  storage: multer.memoryStorage(),
  limits: {
    fileSize: 50 * 1024 * 1024 // 50MB max file size
  },
  fileFilter: (req, file, cb) => {
    const ext = getFileExtension(file.originalname);
    if (!ALLOWED_EXTENSIONS.has(ext)) {
      return cb(
        new Error(
          `Invalid file type: .${ext}. Only document and dataset formats (PDF, DOCX, IPYNB, CSV, TXT, etc.) are allowed.`
        )
      );
    }
    cb(null, true);
  }
});

// Format document for client
const formatFileDoc = (doc) => {
  return {
    id: doc._id.toString(),
    _id: doc._id.toString(),
    name: doc.originalName,
    type: doc.extension,
    size: doc.formattedSize,
    sizeBytes: doc.size,
    mimeType: doc.mimeType,
    status: doc.status,
    pageCount: doc.pageCount || 0,
    extractionStatus: doc.extractionStatus || 'pending',
    createdAt: doc.createdAt,
    date: new Date(doc.createdAt).toLocaleDateString('en-US', {
      month: 'short',
      day: 'numeric',
      hour: '2-digit',
      minute: '2-digit'
    })
  };
};

/**
 * GET /api/files
 * Returns all saved files from MongoDB (excluding heavy buffer and raw text data)
 */
router.get('/', async (req, res) => {
  try {
    if (mongoose.connection.readyState !== 1) {
      return res.json({
        success: true,
        count: 0,
        files: [],
        warning: 'MongoDB is currently disconnected.'
      });
    }

    const files = await File.find()
      .select('-data -extractedText -pages')
      .sort({ createdAt: -1 });
    const formatted = files.map(formatFileDoc);
    res.json({
      success: true,
      count: formatted.length,
      files: formatted
    });
  } catch (error) {
    console.error('Failed to fetch files from MongoDB:', error);
    res.status(500).json({
      success: false,
      message: 'Failed to retrieve files from database',
      error: error.message
    });
  }
});

/**
 * POST /api/files/upload
 * Extracts text/tables/page anchors and saves uploaded files into MongoDB
 */
router.post('/upload', upload.array('files', 20), async (req, res) => {
  try {
    if (mongoose.connection.readyState !== 1) {
      return res.status(503).json({
        success: false,
        message: 'MongoDB is currently disconnected. Please check your network/Atlas connection and restart the server.'
      });
    }

    if (!req.files || req.files.length === 0) {
      return res.status(400).json({
        success: false,
        message: 'No files provided for upload.'
      });
    }

    const savedFiles = [];

    for (const uploadedFile of req.files) {
      const ext = getFileExtension(uploadedFile.originalname);
      const uniqueSuffix = `${Date.now()}-${Math.round(Math.random() * 1e9)}`;
      const safeStoredName = `${path.parse(uploadedFile.originalname).name}-${uniqueSuffix}.${ext}`;
      const diskPath = path.join(uploadDir, safeStoredName);

      // Save a local copy to uploads folder
      try {
        fs.writeFileSync(diskPath, uploadedFile.buffer);
      } catch (err) {
        console.warn('Could not save disk copy, proceeding with MongoDB:', err.message);
      }

      // Step 2: Extract text, tables, and page anchors from uploadedFile.buffer
      let extractionData = {
        extractedText: '',
        pages: [],
        pageCount: 0,
        extractionStatus: 'pending',
        extractionError: null
      };

      try {
        const extracted = await extractDocument(
          uploadedFile.buffer,
          uploadedFile.originalname,
          ext
        );
        extractionData = {
          extractedText: extracted.extractedText,
          pages: extracted.pages,
          pageCount: extracted.pageCount,
          extractionStatus: 'completed',
          extractionError: null
        };
      } catch (extractErr) {
        console.error(`Extraction failed for ${uploadedFile.originalname}:`, extractErr.message);
        extractionData.extractionStatus = 'failed';
        extractionData.extractionError = extractErr.message;
      }

      // Save complete record into MongoDB including binary file data & extracted content
      const newFile = new File({
        originalName: uploadedFile.originalname,
        storedName: safeStoredName,
        extension: ext,
        mimeType: uploadedFile.mimetype || 'application/octet-stream',
        size: uploadedFile.size,
        formattedSize: formatFileSize(uploadedFile.size),
        data: uploadedFile.buffer,
        filePath: diskPath,
        status: 'Ready for Agent',
        ...extractionData
      });

      const saved = await newFile.save();
      savedFiles.push(formatFileDoc(saved));
    }

    res.status(201).json({
      success: true,
      message: `Successfully saved and extracted ${savedFiles.length} file(s) to MongoDB!`,
      files: savedFiles
    });
  } catch (error) {
    console.error('File upload to MongoDB failed:', error);
    res.status(500).json({
      success: false,
      message: error.message || 'File upload failed'
    });
  }
});

/**
 * GET /api/files/:id/extracted
 * Inspect extracted text, tables, and page anchors for a file
 */
router.get('/:id/extracted', async (req, res) => {
  try {
    const file = await File.findById(req.params.id).select(
      'originalName extension pageCount extractionStatus extractionError pages extractedText'
    );
    if (!file) {
      return res.status(404).json({ success: false, message: 'File not found' });
    }
    res.json({ success: true, file });
  } catch (error) {
    res.status(500).json({ success: false, message: error.message });
  }
});

/**
 * GET /api/files/:id
 * Retrieve file metadata
 */
router.get('/:id', async (req, res) => {
  try {
    const file = await File.findById(req.params.id).select('-data -extractedText -pages');
    if (!file) {
      return res.status(404).json({ success: false, message: 'File not found' });
    }
    res.json({ success: true, file: formatFileDoc(file) });
  } catch (error) {
    res.status(500).json({ success: false, message: error.message });
  }
});

/**
 * GET /api/files/:id/download
 * Downloads the file directly from MongoDB binary data or disk
 */
router.get('/:id/download', async (req, res) => {
  try {
    const file = await File.findById(req.params.id).select('+data');
    if (!file) {
      return res.status(404).json({ success: false, message: 'File not found' });
    }

    res.setHeader('Content-Disposition', `attachment; filename="${encodeURIComponent(file.originalName)}"`);
    res.setHeader('Content-Type', file.mimeType || 'application/octet-stream');

    if (file.data && file.data.length > 0) {
      return res.send(file.data);
    } else if (file.filePath && fs.existsSync(file.filePath)) {
      return res.sendFile(path.resolve(file.filePath));
    } else {
      return res.status(404).json({ success: false, message: 'File content not available.' });
    }
  } catch (error) {
    console.error('Download error:', error);
    res.status(500).json({ success: false, message: error.message });
  }
});

/**
 * DELETE /api/files/:id
 * Delete a specific file from MongoDB
 */
router.delete('/:id', async (req, res) => {
  try {
    const file = await File.findById(req.params.id);
    if (!file) {
      return res.status(404).json({ success: false, message: 'File not found' });
    }

    if (file.filePath && fs.existsSync(file.filePath)) {
      try {
        fs.unlinkSync(file.filePath);
      } catch (e) {
        console.warn('Failed to delete file on disk:', e.message);
      }
    }

    await File.findByIdAndDelete(req.params.id);

    res.json({
      success: true,
      message: `File '${file.originalName}' deleted from MongoDB.`
    });
  } catch (error) {
    res.status(500).json({ success: false, message: error.message });
  }
});

/**
 * DELETE /api/files
 * Clears all uploaded files from MongoDB
 */
router.delete('/', async (req, res) => {
  try {
    const files = await File.find();
    for (const file of files) {
      if (file.filePath && fs.existsSync(file.filePath)) {
        try {
          fs.unlinkSync(file.filePath);
        } catch (e) {}
      }
    }

    await File.deleteMany({});
    res.json({
      success: true,
      message: 'All files cleared from MongoDB.'
    });
  } catch (error) {
    res.status(500).json({ success: false, message: error.message });
  }
});

export default router;