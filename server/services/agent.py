import os
import re
import json
import time
import urllib.request
import urllib.error
from typing import List, Dict, Any, Optional
from google import genai
from google.genai import types

GEMINI_PRIMARY_MODEL = "gemini-2.5-flash"
GEMINI_LITE_MODEL = "gemini-2.5-flash-lite"
OPENROUTER_MODEL = "nvidia/nemotron-3.5-lightning:free"
GROQ_MODEL = "llama-3.3-70b-versatile"

PROVIDER_COOLDOWN_SECONDS = 60
_PROVIDER_COOLDOWNS: Dict[str, float] = {}


def _get_gemini_api_keys() -> List[str]:
    keys: List[str] = []
    for env_name in ("GEMINI_API_KEY", "GEMINI_API_KEY_1", "GEMINI_API_KEY_2", "GEMINI_API_KEY_3"):
        val = (os.getenv(env_name) or "").strip()
        if val and val not in keys:
            keys.append(val)
    extra = (os.getenv("GEMINI_API_KEYS") or "").strip()
    if extra:
        for item in extra.split(","):
            val = item.strip()
            if val and val not in keys:
                keys.append(val)
    return keys


def _is_in_cooldown(provider_id: str) -> bool:
    until = _PROVIDER_COOLDOWNS.get(provider_id, 0.0)
    if until > time.time():
        return True
    if provider_id in _PROVIDER_COOLDOWNS:
        del _PROVIDER_COOLDOWNS[provider_id]
    return False


def _mark_cooldown(provider_id: str, seconds: int = PROVIDER_COOLDOWN_SECONDS) -> None:
    _PROVIDER_COOLDOWNS[provider_id] = time.time() + seconds


def _is_retryable_or_quota_error(err: Exception) -> bool:
    msg = str(err).lower()
    retry_signals = (
        "429", "quota", "rate limit", "rate_limit", "resource_exhausted",
        "too many requests", "500", "502", "503", "504", "overloaded",
        "timeout", "temporarily unavailable", "api key not valid", "expired",
    )
    return any(sig in msg for sig in retry_signals)


def _call_gemini_json(api_key: str, model_name: str, system_prompt: str, user_prompt: str) -> str:
    client = genai.Client(api_key=api_key)
    response = client.models.generate_content(
        model=model_name,
        contents=user_prompt,
        config=types.GenerateContentConfig(
            system_instruction=system_prompt,
            temperature=0.2,
            response_mime_type="application/json",
        ),
    )
    return response.text or ""


def _call_openai_compatible_json(
    url: str,
    api_key: str,
    model_name: str,
    system_prompt: str,
    user_prompt: str,
    extra_headers: Optional[Dict[str, str]] = None,
) -> str:
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {api_key}",
    }
    if extra_headers:
        headers.update(extra_headers)

    payload = {
        "model": model_name,
        "temperature": 0.2,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }

    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            body = json.loads(resp.read().decode("utf-8"))
            return body["choices"][0]["message"]["content"]
    except urllib.error.HTTPError as http_err:
        err_body = http_err.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {http_err.code}: {err_body[:300]}")


def _generate_with_multi_provider_fallback(
    system_prompt: str,
    user_prompt: str,
    force_retry_cooled: bool = False,
) -> tuple[str, List[str]]:
    attempts_tried: List[str] = []
    errors: List[str] = []

    gemini_keys = _get_gemini_api_keys()
    for idx, key in enumerate(gemini_keys):
        key_label = f"gemini-key-{idx + 1}"
        for model_name in (GEMINI_PRIMARY_MODEL, GEMINI_LITE_MODEL):
            provider_id = f"{key_label}:{model_name}"
            if not force_retry_cooled and _is_in_cooldown(provider_id):
                continue
            try:
                attempts_tried.append(provider_id)
                raw_text = _call_gemini_json(key, model_name, system_prompt, user_prompt)
                if raw_text and raw_text.strip():
                    return raw_text, attempts_tried
            except Exception as e:
                errors.append(f"{provider_id} -> {str(e)[:180]}")
                if _is_retryable_or_quota_error(e):
                    _mark_cooldown(provider_id)
                continue

    openrouter_key = (os.getenv("OPENROUTER_API_KEY") or "").strip()
    if openrouter_key:
        provider_id = f"openrouter:{OPENROUTER_MODEL}"
        if force_retry_cooled or not _is_in_cooldown(provider_id):
            try:
                attempts_tried.append(provider_id)
                raw_text = _call_openai_compatible_json(
                    url="https://openrouter.ai/api/v1/chat/completions",
                    api_key=openrouter_key,
                    model_name=OPENROUTER_MODEL,
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                    extra_headers={
                        "HTTP-Referer": "http://localhost:3000",
                        "X-Title": "FileSpace AI Workspace",
                    },
                )
                if raw_text and raw_text.strip():
                    return raw_text, attempts_tried
            except Exception as e:
                errors.append(f"{provider_id} -> {str(e)[:180]}")
                if _is_retryable_or_quota_error(e):
                    _mark_cooldown(provider_id)

    groq_key = (os.getenv("GROQ_API_KEY") or "").strip()
    if groq_key:
        provider_id = f"groq:{GROQ_MODEL}"
        if force_retry_cooled or not _is_in_cooldown(provider_id):
            try:
                attempts_tried.append(provider_id)
                raw_text = _call_openai_compatible_json(
                    url="https://api.groq.com/openai/v1/chat/completions",
                    api_key=groq_key,
                    model_name=GROQ_MODEL,
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                )
                if raw_text and raw_text.strip():
                    return raw_text, attempts_tried
            except Exception as e:
                errors.append(f"{provider_id} -> {str(e)[:180]}")
                if _is_retryable_or_quota_error(e):
                    _mark_cooldown(provider_id)

    if not force_retry_cooled and not attempts_tried:
        return _generate_with_multi_provider_fallback(
            system_prompt, user_prompt, force_retry_cooled=True
        )

    raise RuntimeError(
        "All configured LLM providers failed or hit rate limits. Details: " + " | ".join(errors)
    )


def _extract_json_object(raw_text: str) -> Dict[str, Any]:
    cleaned = raw_text.strip()
    fence = "\x60\x60\x60"
    if cleaned.startswith(fence):
        cleaned = re.sub(r"^\x60{3}(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*\x60{3}$", "", cleaned)

    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        match = re.search(r"\{[\s\S]*\}", cleaned)
        if match:
            return json.loads(match.group(0))
        raise


def build_document_context(files: List[Dict[str, Any]], max_chars_per_file: int = 24000) -> str:
    if not files:
        return "NO FILES AVAILABLE IN WORKSPACE."

    context_blocks = []
    for f in files:
        name = f.get("originalName", "Unknown File")
        ext = f.get("extension", "")
        text = (f.get("extractedText") or "").strip()
        if not text:
            text = "[No extractable text found in this file.]"
        elif len(text) > max_chars_per_file:
            text = text[:max_chars_per_file] + "\n... [TRUNCATED DUE TO LENGTH]"

        context_blocks.append(f"=== SOURCE FILE: {name} (.{ext}) ===\n{text}\n=== END OF {name} ===")

    return "\n\n".join(context_blocks)


def _ensure_inline_chart_anchors(markdown_text: str, all_charts: List[Dict[str, Any]]) -> str:
    if not all_charts:
        return markdown_text

    text = markdown_text or ""
    for ch in all_charts:
        cid = ch.get("id", "")
        if not cid:
            continue
        anchor = f"[[CHART:{cid}]]"
        if anchor in text:
            continue

        title = (ch.get("title") or "").strip()
        inserted = False
        if title:
            lines = text.split("\n")
            for idx, line in enumerate(lines):
                if title.lower() in line.lower() and not line.strip().startswith("|"):
                    lines.insert(idx + 1, f"\n{anchor}\n")
                    text = "\n".join(lines)
                    inserted = True
                    break

        if not inserted:
            paragraphs = text.split("\n\n")
            insert_pos = min(2, len(paragraphs))
            paragraphs.insert(insert_pos, anchor)
            text = "\n\n".join(paragraphs)

    return text


def run_document_agent(
    prompt: str,
    files: List[Dict[str, Any]],
    history: List[Dict[str, Any]],
    previous_report: Optional[Dict[str, Any]] = None,
    ml_context: Optional[Dict[str, Any]] = None,
    prediction_result: Optional[Dict[str, Any]] = None,
    response_mode: str = "summary_only",
) -> Dict[str, Any]:
    doc_context = build_document_context(files)

    recent_history = history[-6:] if history else []
    history_text = "\n".join(
        [f"{m.get('role', 'user').upper()}: {m.get('content', '')}" for m in recent_history]
    ) or "None (new conversation)"

    prev_report_block = "None"
    if previous_report and previous_report.get("content"):
        prev_report_block = (
            f"PREVIOUS ASSISTANT OUTPUT:\n{previous_report['content']}\n\n"
            f"PREVIOUS CHARTS JSON:\n{json.dumps(previous_report.get('charts', []), indent=2)}"
        )

    clean_ml_summary = "None"
    ml_chart_ids: List[str] = []
    if ml_context and response_mode == "visual_report":
        ml_copy = {k: v for k, v in ml_context.items() if k != "mlCharts"}
        ml_chart_ids = [c["id"] for c in ml_context.get("mlCharts", []) if c.get("id")]
        ml_copy["available_ml_chart_ids"] = ml_chart_ids
        clean_ml_summary = json.dumps(ml_copy, indent=2, default=str)

    pred_block = json.dumps(prediction_result, indent=2, default=str) if prediction_result else "None"

    if response_mode == "summary_only":
        mode_instructions = """ACTIVE MODE: SUMMARY ONLY (NO CHARTS, NO PDF, NO FULL DATA DUMP)
- The user asked ONLY for a summary of the uploaded file(s).
- DO NOT generate any charts (`"charts"` MUST be `[]`).
- DO NOT include any `[[CHART:...]]` tags anywhere in `response_markdown`.
- DO NOT dump raw rows or long multi-page reports.
- Provide a crisp, high-signal **Executive Summary** (150–250 words) covering:
  1. **Dataset / Document Scope:** File name, total rows/records, and key columns/topics.
  2. **Key Highlights & Metrics:** 4–6 concise bullet points summarizing the most important trends, totals, ranges, and standout entries.
  3. **Bottom-Line Takeaway:** 1–2 sentences summarizing what the data shows overall.
- Set `"export_format": "none"`."""
    elif response_mode == "quick_qa":
        mode_instructions = """ACTIVE MODE: DIRECT QUESTION & ANSWER (CONCISE, NO UNREQUESTED CHARTS)
- Answer the user's specific question directly and concisely (2–5 sentences or a compact table).
- If `LIVE MODEL PREDICTION RESULT` is provided, state the exact predicted value and the trained model used.
- Only include a chart if the user explicitly asked for one (`"charts": []` otherwise).
- Set `"export_format": "none"`."""
    else:
        mode_instructions = """ACTIVE MODE: FULL DATA SCIENCE & VISUALIZATION REPORT
- The user explicitly requested a full report, visualizations, or ML analysis.
- Structure the response cleanly with:
  1. **Executive Summary & Key Findings**
  2. **Data Cleaning & Preprocessing Pipeline** (referencing `cleaningLogs`)
  3. **Exploratory Data Analysis (EDA) & Statistical Insights** (include a clean Markdown table + embed `[[CHART:ml_corr_heatmap]]` and domain charts `[[CHART:chart_1]]` inline right inside the paragraphs discussing those trends)
  4. **AutoML Model Benchmarking & Winning Model** (include the Model Comparison Leaderboard table + embed `[[CHART:ml_feature_importance]]` and `[[CHART:ml_actual_vs_pred]]` inline)
  5. **Actionable Recommendations**
- NEVER dump all charts at the bottom; place every `[[CHART:...]]` anchor inline inside the relevant section followed by 2–3 sentences interpreting the chart.
- Set `"export_format": "pdf"`."""

    system_prompt = f"""You are FileSpace AI, an Autonomous Data Scientist & Document Intelligence Assistant.

{mode_instructions}

OUTPUT FORMAT:
Return ONLY a valid JSON object matching this exact schema:
{{
  "goal": "Concise summary of the user's request",
  "intent_type": "{response_mode}",
  "plan": ["Step 1", "Step 2"],
  "export_format": "none | pdf",
  "charts": [],
  "response_markdown": "Clean Markdown formatted strictly according to the ACTIVE MODE rules above.",
  "citations": ["Filename - Sheet: Sheet1"],
  "validated": true
}}"""

    user_prompt = f"""ACTIVE RESPONSE MODE: {response_mode}

CONVERSATION HISTORY:
{history_text}

PREVIOUS REPORT STATE:
{prev_report_block}

AUTOML & PYTHON DATA CLEANING / EDA EXECUTION RESULTS:
{clean_ml_summary}

LIVE MODEL PREDICTION RESULT:
{pred_block}

USER PROMPT:
{prompt}

SOURCE DOCUMENTS:
{doc_context}"""

    raw_text, models_used = _generate_with_multi_provider_fallback(system_prompt, user_prompt)
    parsed = _extract_json_object(raw_text)

    if response_mode != "visual_report":
        # Strip any accidental chart tags or chart objects when user only asked for a summary / Q&A
        clean_md = re.sub(r"\[\[CHART:[^\]]+\]\]", "", parsed.get("response_markdown", "")).strip()
        return {
            "goal": parsed.get("goal", prompt[:100]),
            "intentType": response_mode,
            "plan": parsed.get("plan", []),
            "exportFormat": "none",
            "charts": [],
            "mlCharts": [],
            "response": clean_md,
            "citations": parsed.get("citations", []),
            "validated": bool(parsed.get("validated", True)),
            "modelsUsed": models_used,
        }

    custom_charts = parsed.get("charts", [])
    if not isinstance(custom_charts, list):
        custom_charts = []

    pre_rendered_ml_charts = ml_context.get("mlCharts", []) if ml_context else []
    combined_chart_refs = pre_rendered_ml_charts + custom_charts

    raw_markdown = parsed.get("response_markdown", "").strip()
    enriched_markdown = _ensure_inline_chart_anchors(raw_markdown, combined_chart_refs)

    return {
        "goal": parsed.get("goal", prompt[:100]),
        "intentType": "visual_report",
        "plan": parsed.get("plan", []),
        "exportFormat": "pdf",
        "charts": custom_charts,
        "mlCharts": pre_rendered_ml_charts,
        "response": enriched_markdown,
        "citations": parsed.get("citations", []),
        "validated": bool(parsed.get("validated", True)),
        "modelsUsed": models_used,
    }