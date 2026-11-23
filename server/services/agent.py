import os
import re
import json
import time
from typing import List, Dict, Any, Tuple, Optional
from google import genai
from google.genai import types
from openai import OpenAI

COOLDOWNS: Dict[str, float] = {}


def _is_on_cooldown(provider_id: str) -> bool:
    return COOLDOWNS.get(provider_id, 0) > time.time()


def _set_cooldown(provider_id: str, seconds: int = 60) -> None:
    COOLDOWNS[provider_id] = time.time() + seconds


def _build_provider_chain() -> List[Dict[str, Any]]:
    chain = []
    # 1. Gemini keys x active models (separate quota pools per key and per model)
    gemini_keys = [
        ("gemini-key1", os.getenv("GEMINI_API_KEY")),
        ("gemini-key2", os.getenv("GEMINI_API_KEY_2")),
    ]
    for key_label, key_val in gemini_keys:
        if key_val:
            for model in ["gemini-2.5-flash", "gemini-3.5-flash-lite"]:
                chain.append({
                    "id": f"{key_label}:{model}",
                    "type": "gemini",
                    "api_key": key_val,
                    "model": model,
                    "max_context": 900_000,
                })

    # 2. OpenRouter free models
    or_key = os.getenv("OPENROUTER_API_KEY")
    if or_key:
        for model, ctx in [
            ("nvidia/nemotron-3.5-lightning:free", 900_000),
            ("openrouter/free", 180_000),
        ]:
            chain.append({
                "id": f"openrouter:{model}",
                "type": "openai_compat",
                "base_url": "https://openrouter.ai/api/v1",
                "api_key": or_key,
                "model": model,
                "max_context": ctx,
            })

    # 3. Groq ultra-fast fallback
    groq_key = os.getenv("GROQ_API_KEY")
    if groq_key:
        chain.append({
            "id": "groq:llama-3.3-70b-versatile",
            "type": "openai_compat",
            "base_url": "https://api.groq.com/openai/v1",
            "api_key": groq_key,
            "model": "llama-3.3-70b-versatile",
            "max_context": 110_000,
        })

    return chain


def _call_single_turn(
    system_instruction: str,
    messages: List[Dict[str, str]],
    est_tokens: int,
    temperature: float = 0.2,
) -> Tuple[str, bool, str]:
    """Returns (text, is_truncated, provider_id)."""
    chain = _build_provider_chain()
    if not chain:
        raise ValueError("No API keys configured in .env (GEMINI_API_KEY, OPENROUTER_API_KEY, or GROQ_API_KEY).")

    last_error = None
    for provider in chain:
        pid = provider["id"]
        if est_tokens > provider["max_context"] or _is_on_cooldown(pid):
            continue

        try:
            if provider["type"] == "gemini":
                client = genai.Client(api_key=provider["api_key"])
                prompt_text = "\n\n".join(
                    f"{m['role'].upper()}:\n{m['content']}" for m in messages
                )
                resp = client.models.generate_content(
                    model=provider["model"],
                    contents=prompt_text,
                    config=types.GenerateContentConfig(
                        system_instruction=system_instruction,
                        temperature=temperature,
                        automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
                    ),
                )
                text = resp.text or ""
                if not text.strip():
                    raise RuntimeError(f"Empty response returned by {pid}")
                finish_reason = ""
                if resp.candidates and resp.candidates[0].finish_reason:
                    finish_reason = str(resp.candidates[0].finish_reason)
                is_truncated = "MAX_TOKENS" in finish_reason.upper()
                return text, is_truncated, pid

            else:
                client = OpenAI(base_url=provider["base_url"], api_key=provider["api_key"])
                oai_messages = [{"role": "system", "content": system_instruction}] + messages
                resp = client.chat.completions.create(
                    model=provider["model"],
                    messages=oai_messages,
                    temperature=temperature,
                )
                choice = resp.choices[0]
                text = choice.message.content or ""
                if not text.strip():
                    raise RuntimeError(f"Empty response returned by {pid}")
                is_truncated = (choice.finish_reason == "length")
                return text, is_truncated, pid

        except Exception as e:
            err_str = str(e)
            if any(code in err_str for code in ["404", "NOT_FOUND", "no longer available"]):
                _set_cooldown(pid, 86400)
                last_error = e
                print(f"[Agent Fallback] {pid} unavailable (404), switching to next model...")
                continue
            if any(code in err_str for code in [
                "429", "413", "500", "502", "503", "504",
                "RESOURCE_EXHAUSTED", "rate", "quota", "overloaded", "timeout", "Empty response"
            ]):
                _set_cooldown(pid, 60)
                last_error = e
                print(f"[Agent Fallback] {pid} hit quota/error, switching to next model...")
                continue
            raise

    raise RuntimeError(f"All free-tier models exhausted or context too large. Last error: {last_error}")


def _parse_structured_output(raw_output: str, fallback_prompt: str) -> Dict[str, Any]:
    meta_match = re.search(
        r"===METADATA_JSON===\s*(\{.*?\})\s*===CHARTS_JSON===",
        raw_output,
        re.DOTALL,
    )
    charts_match = re.search(
        r"===CHARTS_JSON===\s*(\[.*?\])\s*===RESPONSE_MARKDOWN===",
        raw_output,
        re.DOTALL,
    )

    parsed_meta = {}
    parsed_charts = []
    markdown_body = raw_output.strip()

    if meta_match:
        try:
            parsed_meta = json.loads(meta_match.group(1))
        except Exception:
            parsed_meta = {}

    if charts_match:
        try:
            parsed_charts = json.loads(charts_match.group(1))
        except Exception:
            parsed_charts = []
        markdown_body = raw_output[charts_match.end():].strip()
    elif meta_match:
        markdown_body = raw_output[meta_match.end():].strip()
    else:
        try:
            parsed_meta = json.loads(raw_output)
            markdown_body = parsed_meta.get("response", raw_output)
        except Exception:
            markdown_body = raw_output.strip()

    return {
        "goal": parsed_meta.get("goal") or fallback_prompt,
        "plan": parsed_meta.get("plan") if isinstance(parsed_meta.get("plan"), list) else [],
        "exportFormat": parsed_meta.get("exportFormat") or "none",
        "citations": parsed_meta.get("citations") if isinstance(parsed_meta.get("citations"), list) else [],
        "validated": bool(parsed_meta.get("validated", True)),
        "charts": parsed_charts if isinstance(parsed_charts, list) else [],
        "response": markdown_body or "No response generated.",
    }


def run_document_agent(
    prompt: str,
    files: List[Dict[str, Any]],
    history: List[Dict[str, Any]] = None,
    previous_report: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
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
            [f"{m.get('role', 'user').upper()}: {m.get('content', '')}" for m in history[-8:]]
        )

    prev_report_context = "None"
    if previous_report:
        prev_report_context = (
            f"PREVIOUS CHARTS JSON:\n{json.dumps(previous_report.get('charts', []))}\n\n"
            f"PREVIOUS REPORT MARKDOWN:\n{previous_report.get('content', '')}"
        )

    system_instruction = (
        "You are the FileSpace AI Workflow Agent. Follow this strict 4-stage pipeline for every request:\n"
        "1. INTERPRET: Identify the user's goal, relevant source files, whether pie/bar charts are requested or helpful, and whether a downloadable PDF is needed ('pdf' or 'none').\n"
        "2. PLAN: Formulate ordered analytical/composition steps.\n"
        "3. EXECUTE: Analyze, compute exact numbers, and compose the response strictly using the provided SOURCE documents. If the user asks to modify a previous report, chart, or PDF, update the PREVIOUS GENERATED REPORT STATE accordingly.\n"
        "4. VALIDATE: Verify every factual claim or calculation against the sources and attach exact source + anchor citations (e.g., [FileName - Page 2] or [IRIS.csv - Sheet: Sheet1]).\n\n"
        "OUTPUT FORMAT (STRICTLY FOLLOW THESE 3 DELIMITED SECTIONS):\n"
        "===METADATA_JSON===\n"
        "{\n"
        '  "goal": "Brief summary of user objective",\n'
        '  "plan": ["Step 1...", "Step 2..."],\n'
        '  "exportFormat": "pdf or none (set to pdf whenever user asks for a PDF report, downloadable file, or modified PDF)",\n'
        '  "citations": ["FileName - Page 1"],\n'
        '  "validated": true\n'
        "}\n"
        "===CHARTS_JSON===\n"
        '[\n'
        '  {"type": "bar", "title": "Chart Title", "labels": ["Category A", "Category B"], "values": [45, 55], "yLabel": "Score"}\n'
        ']\n'
        "(Return [] if no charts are requested or relevant. Supported types: 'bar' and 'pie'. Values must be pure numbers.)\n"
        "===RESPONSE_MARKDOWN===\n"
        "Write your complete, exhaustive Markdown report here with tables, headings, and inline citations. Never truncate early."
    )

    user_message = (
        f"CONVERSATION HISTORY:\n{recent_history or 'None'}\n\n"
        f"PREVIOUS GENERATED REPORT STATE (FOR FOLLOW-UP EDITS):\n{prev_report_context}\n\n"
        f"AVAILABLE UPLOADED FILES ({len(files)}):\n{document_context or 'No files uploaded yet.'}\n\n"
        f"USER PROMPT:\n{prompt}"
    )

    messages = [{"role": "user", "content": user_message}]
    est_tokens = (len(system_instruction) + len(user_message)) // 4

    chunks = []
    models_used = []

    for _ in range(5):
        chunk, is_truncated, pid = _call_single_turn(system_instruction, messages, est_tokens, temperature=0.2)
        chunks.append(chunk)
        if pid not in models_used:
            models_used.append(pid)

        if not is_truncated:
            break

        messages.append({"role": "assistant", "content": chunk})
        messages.append({
            "role": "user",
            "content": "Continue seamlessly from the exact word where you stopped without repeating anything."
        })
        est_tokens += (len(chunk) // 4) + 30

    result = _parse_structured_output("\n".join(chunks), prompt)
    result["modelsUsed"] = models_used
    return result