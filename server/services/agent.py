import os
import json
from typing import List, Dict, Any
from google import genai
from google.genai import types

def run_document_agent(prompt: str, files: List[Dict[str, Any]], history: List[Dict[str, Any]] = None) -> Dict[str, Any]:
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise ValueError("GEMINI_API_KEY is missing in your .env file.")

    client = genai.Client(api_key=api_key)

    doc_context_parts = []
    for index, f in enumerate(files):
        extracted = f.get("extractedText", "")
        content = extracted.strip() if extracted and extracted.strip() else "[No extractable text found — file may be a scanned image or binary]"
        doc_context_parts.append(
            f"=== SOURCE {index + 1}: {f.get('originalName', 'Document')} ({str(f.get('extension', '')).upper()}) ===\n{content}"
        )
    document_context = "\n\n".join(doc_context_parts)

    recent_history = ""
    if history:
        recent_history = "\n".join(
            [f"{m.get('role', 'user').upper()}: {m.get('content', '')}" for m in history[-6:]]
        )

    system_instruction = (
        "You are the FileSpace AI Workflow Agent. Follow this strict 4-stage pipeline for every request:\n"
        "1. INTERPRET: Identify the user's goal, relevant source files, target export format (docx, pdf, both, or none), and constraints.\n"
        "2. PLAN: Formulate ordered analytical/composition steps.\n"
        "3. EXECUTE: Analyze, compute, transform, or compose the response strictly using the provided SOURCE documents.\n"
        "4. VALIDATE: Verify every factual claim or calculation against the sources and attach exact source + anchor citations (e.g., [FileName - Page 2] or [IRIS.csv - Sheet: Sheet1]).\n\n"
        "Return ONLY a valid JSON object matching this exact structure (no markdown code fences around the JSON):\n"
        "{\n"
        '  "goal": "Brief summary of user objective",\n'
        '  "plan": ["Step 1...", "Step 2..."],\n'
        '  "exportFormat": "none | docx | pdf | both",\n'
        '  "citations": ["FileName - Page 1", "FileName - Sheet: Sheet1"],\n'
        '  "validated": true,\n'
        '  "response": "Your complete, well-structured Markdown answer with inline citations."\n'
        "}"
    )

    full_prompt = (
        f"CONVERSATION HISTORY:\n{recent_history or 'None'}\n\n"
        f"AVAILABLE UPLOADED FILES ({len(files)}):\n{document_context or 'No files uploaded yet.'}\n\n"
        f"USER PROMPT:\n{prompt}"
    )

    response = client.models.generate_content(
        model="gemini-2.5-flash",
        contents=full_prompt,
        config=types.GenerateContentConfig(
            system_instruction=system_instruction,
            response_mime_type="application/json",
            temperature=0.2,
        ),
    )

    raw_text = response.text or "{}"
    try:
        parsed = json.loads(raw_text)
    except Exception:
        parsed = {"response": raw_text}

    return {
        "goal": parsed.get("goal") or prompt,
        "plan": parsed.get("plan") if isinstance(parsed.get("plan"), list) else [],
        "exportFormat": parsed.get("exportFormat") or "none",
        "citations": parsed.get("citations") if isinstance(parsed.get("citations"), list) else [],
        "validated": bool(parsed.get("validated", False)),
        "response": parsed.get("response") or "No response generated."
    }
