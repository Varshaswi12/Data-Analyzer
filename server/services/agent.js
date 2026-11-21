import { GoogleGenAI } from '@google/genai';

export async function runDocumentAgent({ prompt, files, history = [] }) {
  if (!process.env.GEMINI_API_KEY) {
    throw new Error('GEMINI_API_KEY is missing in your .env file.');
  }

  const ai = new GoogleGenAI({
    apiKey: process.env.GEMINI_API_KEY,
    httpOptions: { apiVersion: 'v1beta' }
  });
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

Return ONLY a valid JSON object matching this exact structure (no markdown code fences around the JSON):
{
  "goal": "Brief summary of user objective",
  "plan": ["Step 1...", "Step 2..."],
  "exportFormat": "none | docx | pdf | both",
  "citations": ["FileName - Page 1", "FileName - Sheet: Sheet1"],
  "validated": true,
  "response": "Your complete, well-structured Markdown answer with inline citations."
}
`.trim();

  const fullPrompt = `
CONVERSATION HISTORY:
${recentHistory || 'None'}

AVAILABLE UPLOADED FILES (${files.length}):
${documentContext || 'No files uploaded yet.'}

USER PROMPT:
${prompt}
`.trim();

  const result = await ai.models.generateContent({
    model: 'gemini-2.5-flash',
    contents: fullPrompt,
    config: {
      systemInstruction,
      responseMimeType: 'application/json',
      temperature: 0.2
    }
  });

  const rawText = result.text || '{}';
  const parsed = JSON.parse(rawText);

  return {
    goal: parsed.goal || prompt,
    plan: Array.isArray(parsed.plan) ? parsed.plan : [],
    exportFormat: parsed.exportFormat || 'none',
    citations: Array.isArray(parsed.citations) ? parsed.citations : [],
    validated: Boolean(parsed.validated),
    response: parsed.response || 'No response generated.'
  };
}