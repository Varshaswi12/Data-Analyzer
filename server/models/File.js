import mongoose from 'mongoose';

const pageAnchorSchema = new mongoose.Schema(
  {
    pageNumber: { type: Number, required: true },
    label: { type: String, default: '' },
    text: { type: String, default: '' },
    tables: { type: Array, default: [] }
  },
  { _id: false }
);

const fileSchema = new mongoose.Schema(
  {
    originalName: { type: String, required: true },
    storedName: { type: String, required: true },
    extension: { type: String, required: true },
    mimeType: { type: String, required: true },
    size: { type: Number, required: true },
    formattedSize: { type: String, required: true },
    data: { type: Buffer, select: false },
    filePath: { type: String },
    status: { type: String, default: 'Ready for Agent' },

    // Step 2: Extracted Content & Page Anchors
    extractedText: { type: String, default: '' },
    pages: { type: [pageAnchorSchema], default: [] },
    pageCount: { type: Number, default: 0 },
    extractionStatus: {
      type: String,
      enum: ['pending', 'completed', 'failed'],
      default: 'pending'
    },
    extractionError: { type: String, default: null }
  },
  { timestamps: true }
);

export default mongoose.model('File', fileSchema);