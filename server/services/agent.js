import { GoogleGenAI } from '@google/genai';
import OpenAI from 'openai';

const cooldowns = new Map();

function isOnCooldown(id) {
  return (cooldowns.get(id) || 0) > Date.now();
}

function setCooldown(id, seconds = 60) {
  cooldowns.set(id, Date.now() + seconds * 1000);
}

function buildProviderChain() {
  const chain = [];

  // 1. Gemini API keys x models
  const geminiKeys = [
    ['gemini-key1', process.env.GEMINI_API_KEY],
    ['gemini-key2', process.env.GEMINI_API_KEY_2],
  ];
  for (const [label, key] of geminiKeys) {
    if (key) {
      for (const model of ['gemini-2.5-flash', 'gemini-2.5-flash-lite']) {
        chain.push({
          id: `${label}:${model}`,
          type: 'gemini',
          apiKey: key,
          model,
          maxContext: 900_000,
        });
      }
    }
  }

  // 2. OpenRouter free models
  if (process.env.OPENROUTER_API_KEY) {
    chain.push(
      {
        id: 'openrouter:nvidia/nemotron-3.5-lightning:free',
        type: 'openai_compat',
        baseURL: 'https://openrouter.ai/api/v1',
        apiKey: process.env.OPENROUTER_API_KEY,
        model: 'nvidia/nemotron-3.5-lightning:free',
        maxContext: 900_000,
      },
      {
        id: 'openrouter:openrouter/free',
        type: 'openai_compat',
        baseURL: 'https://openrouter.ai/api/v1',
        apiKey: process.env.OPENROUTER_API_KEY,
        model: 'openrouter/free',
        maxContext: 180_000,
      }
    );
  }

  // 3. Groq fast fallback
  if (process.env.GROQ_API_KEY) {
    chain.push({
      id: 'groq:llama-3.3-70b-versatile',
      type: 'openai_compat',
      baseURL: 'https://api.groq.com/openai/v1',
      apiKey: process.env.GROQ_API_KEY,
      model: 'llama-3.3-70b-versatile',
      maxContext: 110_000,
    });
  }

  return chain;
}

async function callSingleTurn(systemInstruction, messages, estTokens, temperature = 0.2) {
  const chain = buildProviderChain();
  if (chain.length === 0) {
    throw new Error('No API keys found in .env (GEMINI_API_KEY, OPENROUTER_API_KEY, or GROQ_API_KEY).');
  }

  let lastError = null;

  for (const provider of chain) {
    if (estTokens > provider.maxContext || isOnCooldown(provider.id)) continue;

    try {
      if (provider.type === 'gemini') {
        const ai = new GoogleGenAI({
          apiKey: provider.apiKey,
          httpOptions: { apiVersion: 'v1beta' },
        });
        const promptText = messages.map((m) => `${m.role.toUpperCase()}:\n${m.content}`).join('\n\n');
        const result = await ai.models.generateContent({
          model: provider.model,
          contents: promptText,
          config: { systemInstruction, temperature },
        });
        const text = result.text || '';
        const finishReason = String(result.candidates?.[0]?.finishReason || '');
        const isTruncated = finishReason.toUpperCase().includes('MAX_TOKENS');
        return { text, isTruncated, providerId: provider.id };
      } else {
        const client = new OpenAI({ baseURL: provider.baseURL, apiKey: provider.apiKey });
        const oaiMessages = [{ role: 'system', content: systemInstruction }, ...messages];
        const resp = await client.chat.completions.create({
          model: provider.model,
          messages: oaiMessages,
          temperature,
        });
        const choice = resp.choices[0];
        return {
          text: choice.message?.content || '',
          isTruncated: choice.finish_reason === 'length',
          providerId: provider.id,
        };
      }
    } catch (err) {
      const msg = String(err?.message || '');
      const status = err?.status || 0;
      if ([413, 429, 500, 502, 503].includes(status) || /429|RESOURCE_EXHAUSTED|rate|quota/i.test(msg)) {
        setCooldown(provider.id, 60);
        lastError = err;
        console.warn(`[Agent Fallback] ${provider.id} hit quota/error, switching to next model...`);
        continue;
      }
      throw err;
    }
  }

  throw new Error(`All free-tier models exhausted or input too large. Last error: ${lastError?.message}`);
}

function parseStructuredOutput(rawOutput, fallbackPrompt) {
  const match = rawOutput.match(/===METADATA_JSON===\s*(\{[\s\S]*?\})\s*===RESPONSE_MARKDOWN===/);
  let parsed = {};
  let markdownBody = '';

  if (match) {
    try {
      parsed = JSON.parse(match[1]);
    } catch {
      parsed = {};
    }
    markdownBody = rawOutput.slice(match.index + match[0].length).trim();
  } else {
    try {
      parsed = JSON.parse(rawOutput);
      markdownBody = parsed.response || rawOutput;
    } catch {
      markdownBody = rawOutput.trim();
    }
  }

  return {
    goal: parsed.goal || fallbackPrompt,
    plan: Array.isArray(parsed.plan) ? parsed.plan : [],
    exportFormat: parsed.exportFormat || 'none',
    citations: Array.isArray(parsed.citations) ? parsed.citations : [],
    validated: Boolean(parsed.validated ?? true),
    response: markdownBody || 'No response generated.',
  };
}

export async function runDocumentAgent({ prompt, files, history = [] }) {
  const documentContext = files
    .map((f, index) => {
      const content =
        f.extractedText && f.extractedText.trim().length > 0
          ? f.extractedText
          : '[No extractable text found — file may be a scanned image PDF]';
      return `=== SOURCE ${index + 1}: ${f.originalName} (${f.extension.toUpperCase()}) ===\n${content}`;
    })
    .join('\n\n');

  const recentHistory = history
    .slice(-6)
    .map((m) => `${m.role.toUpperCase()}: ${m.content}`)
    .join('\n');

  const systemInstruction = `
You are the FileSpace AI Workflow Agent. Follow this strict 4-stage pipeline for every request:
1. INTERPRET: Identify the user's goal, relevant source files, target export format (docx, pdf, both, or none), and constraints.
2. PLAN: Formulate ordered analytical/composition steps.
3. EXECUTE: Analyze, compute, transform, or compose the response strictly using the provided SOURCE documents.
4. VALIDATE: Verify every factual claim or calculation against the sources and attach exact source + anchor citations (e.g., [FileName - Page 2] or [IRIS.csv - Sheet: Sheet1]).

OUTPUT FORMAT (STRICTLY FOLLOW THIS STRUCTURE):
===METADATA_JSON===
{
  "goal": "Brief summary of user objective",
  "plan": ["Step 1...", "Step 2..."],
  "exportFormat": "none | docx | pdf | both",
  "citations": ["FileName - Page 1"],
  "validated": true
}
===RESPONSE_MARKDOWN===
Write your complete, exhaustive Markdown report here with inline citations. Never truncate early.
`.trim();

  const userMessage = `
CONVERSATION HISTORY:
${recentHistory || 'None'}

AVAILABLE UPLOADED FILES (${files.length}):
${documentContext || 'No files uploaded yet.'}

USER PROMPT:
${prompt}
`.trim();

  const messages = [{ role: 'user', content: userMessage }];
  let estTokens = Math.ceil((systemInstruction.length + userMessage.length) / 4);

  const chunks = [];
  const modelsUsed = new Set();

  for (let i = 0; i < 5; i++) {
    const { text, isTruncated, providerId } = await callSingleTurn(
      systemInstruction,
      messages,
      estTokens,
      0.2
    );
    chunks.push(text);
    modelsUsed.add(providerId);

    if (!isTruncated) break;

    messages.push({ role: 'assistant', content: text });
    messages.push({
      role: 'user',
      content: 'Continue seamlessly from the exact word where you stopped without repeating anything.',
    });
    estTokens += Math.ceil(text.length / 4) + 30;
  }

  const output = parseStructuredOutput(chunks.join('\n'), prompt);
  output.modelsUsed = Array.from(modelsUsed);
  return output;
}