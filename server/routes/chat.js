import express from 'express';
import mongoose from 'mongoose';
import File from '../models/File.js';
import Conversation from '../models/Conversation.js';
import { runDocumentAgent } from '../services/agent.js';

const router = express.Router();

// GET /api/chat — List recent conversations
router.get('/', async (req, res) => {
  try {
    if (mongoose.connection.readyState !== 1) {
      return res.json({ success: true, conversations: [] });
    }
    const conversations = await Conversation.find()
      .select('title updatedAt createdAt')
      .sort({ updatedAt: -1 })
      .limit(20);
    res.json({ success: true, conversations });
  } catch (error) {
    res.status(500).json({ success: false, message: error.message });
  }
});

// GET /api/chat/:id — Load a single conversation
router.get('/:id', async (req, res) => {
  try {
    const conversation = await Conversation.findById(req.params.id);
    if (!conversation) {
      return res.status(404).json({ success: false, message: 'Conversation not found' });
    }
    res.json({ success: true, conversation });
  } catch (error) {
    res.status(500).json({ success: false, message: error.message });
  }
});

// POST /api/chat — Run the AI Agent on uploaded/selected files
router.post('/', async (req, res) => {
  try {
    const { prompt, conversationId, fileIds = [] } = req.body;

    if (!prompt || !prompt.trim()) {
      return res.status(400).json({
        success: false,
        message: 'Prompt is required.'
      });
    }

    if (mongoose.connection.readyState !== 1) {
      return res.status(503).json({
        success: false,
        message: 'MongoDB is disconnected. Check your Atlas connection and restart the server.'
      });
    }

    let conversation = conversationId ? await Conversation.findById(conversationId) : null;
    if (!conversation) {
      conversation = new Conversation({
        title: prompt.trim().slice(0, 60),
        messages: []
      });
    }

    let files = [];
    if (Array.isArray(fileIds) && fileIds.length > 0) {
      files = await File.find({ _id: { $in: fileIds } }).select('-data');
    } else {
      files = await File.find().select('-data').sort({ createdAt: -1 }).limit(5);
    }

    const agentOutput = await runDocumentAgent({
      prompt: prompt.trim(),
      files,
      history: conversation.messages
    });

    conversation.messages.push({
      role: 'user',
      content: prompt.trim(),
      fileIds: files.map((f) => f._id)
    });

    conversation.messages.push({
      role: 'assistant',
      content: agentOutput.response,
      fileIds: files.map((f) => f._id),
      workflowMeta: {
        goal: agentOutput.goal,
        plan: agentOutput.plan,
        citations: agentOutput.citations,
        exportFormat: agentOutput.exportFormat,
        validated: agentOutput.validated
      }
    });

    await conversation.save();

    res.json({
      success: true,
      reply: agentOutput.response,
      meta: agentOutput,
      conversation
    });
  } catch (error) {
    console.error('[Chat Agent Error]', error);
    res.status(500).json({
      success: false,
      message: error.message || 'Failed to run AI agent.'
    });
  }
});

export default router;