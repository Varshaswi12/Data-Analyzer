import mongoose from 'mongoose';

const messageSchema = new mongoose.Schema(
  {
    role: { type: String, enum: ['user', 'assistant'], required: true },
    content: { type: String, required: true },
    fileIds: [{ type: mongoose.Schema.Types.ObjectId, ref: 'File' }],
    workflowMeta: {
      goal: { type: String, default: '' },
      plan: { type: [String], default: [] },
      citations: { type: [String], default: [] },
      exportFormat: { type: String, default: 'none' },
      validated: { type: Boolean, default: false }
    }
  },
  { timestamps: true }
);

const conversationSchema = new mongoose.Schema(
  {
    title: { type: String, required: true },
    messages: { type: [messageSchema], default: [] }
  },
  { timestamps: true }
);

export default mongoose.model('Conversation', conversationSchema);