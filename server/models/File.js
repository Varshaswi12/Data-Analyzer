import mongoose from 'mongoose';

const fileSchema = new mongoose.Schema(
  {
    originalName: {
      type: String,
      required: true,
      trim: true
    },
    storedName: {
      type: String,
      required: true,
      trim: true
    },
    extension: {
      type: String,
      required: true,
      lowercase: true,
      trim: true
    },
    mimeType: {
      type: String,
      required: true
    },
    size: {
      type: Number,
      required: true
    },
    formattedSize: {
      type: String,
      required: true
    },
    // Binary file data stored directly inside MongoDB
    data: {
      type: Buffer,
      select: false // Excluded by default in queries for performance
    },
    filePath: {
      type: String,
      default: ''
    },
    status: {
      type: String,
      default: 'Ready for Agent'
    }
  },
  {
    timestamps: true
  }
);

export const File = mongoose.model('File', fileSchema);
export default File;
