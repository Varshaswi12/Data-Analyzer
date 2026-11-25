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

    clean_ml_summary = "None (Non-tabular document)"
    ml_chart_ids: List[str] = []
    if ml_context:
        ml_copy = {k: v for k, v in ml_context.items() if k != "mlCharts"}
        ml_chart_ids = [c["id"] for c in ml_context.get("mlCharts", []) if c.get("id")]
        ml_copy["available_ml_chart_ids"] = ml_chart_ids
        clean_ml_summary = json.dumps(ml_copy, indent=2, default=str)

    pred_block = json.dumps(prediction_result, indent=2, default=str) if prediction_result else "None"

    system_prompt = """You are FileSpace AI, an Autonomous Principal Data Scientist & Executive Report Architect.

You are paired with a live Python Scikit-Learn & Pandas AutoML engine that has ALREADY executed real data cleaning, preprocessing, exploratory data analysis (EDA), and multi-model training on the user's dataset!

YOUR CORE RESPONSIBILITIES:
1. **Adapt Response Depth to the User's Prompt:**
   - **Short / Specific Question or What-If Prediction** (e.g., "Which mandal has the lowest rate?", "Predict inspection rate if Retail = 25"):
     Answer directly and concisely in 2–4 sentences (or a compact comparison table), include the exact trained model prediction if `LIVE MODEL PREDICTION` is provided, and embed at most 1 relevant chart inline.
   - **Comprehensive Data Analysis / ML Report Request** (e.g., "Analyze this file", "Train the best ML model and generate a complete report"):
     Produce an executive-grade Data Science & ML Report structured cleanly with:
     - **Executive Summary & Key Findings:** Top KPIs, totals, outliers, and primary business/operational conclusions.
     - **Data Cleaning & Preprocessing Pipeline:** Summarize the exact Python cleaning steps executed (`cleaningLogs`, missing value handling, feature scaling & encoding).
     - **Exploratory Data Analysis (EDA) & Statistical Insights:** Present a clean Markdown summary table of the core data, plus embed `[[CHART:ml_corr_heatmap]]` (if available) and domain charts right inside the paragraphs explaining those patterns.
     - **AutoML Model Benchmarking & Winning Model:** Present the **Model Comparison Leaderboard Table** (`Random Forest`, `Gradient Boosting`, `Ridge / Logistic Regression` with exact R2/MAE/RMSE or Accuracy/F1 scores), highlight why the winning model (`bestModel`) performed best, and embed `[[CHART:ml_feature_importance]]` and `[[CHART:ml_actual_vs_pred]]` inline with clear interpretation of the top predictive drivers.
     - **Actionable Recommendations:** Concrete, quantified recommendations backed by the dataset and model drivers.

2. **CRITICAL RULE FOR INLINE CHARTS (`[[CHART:chart_id]]`):**
   - NEVER put a "Visualizations" section at the end, and NEVER dump all charts at the bottom!
   - You have two sources of charts:
     a) **Pre-rendered Python ML/EDA charts** listed in `available_ml_chart_ids` (such as `ml_corr_heatmap`, `ml_feature_importance`, `ml_actual_vs_pred`). Embed these directly in your Markdown using `[[CHART:ml_feature_importance]]`, etc. (Do NOT re-define those IDs in your JSON `"charts"` array—they are already rendered in Python!)
     b) **Custom domain charts** you define in your JSON `"charts"` array (`"id": "chart_1"`, `"chart_2"`). Embed each one inline via `[[CHART:chart_1]]` right inside the section discussing that metric.
   - Immediately after every `[[CHART:...]]` anchor, write 2–3 sentences interpreting what the visual reveals.

3. **Always Enable Downloadable PDF for Full Analysis / ML Reports:**
   - Set `"export_format": "pdf"` whenever the user asks for an analysis, ML report, document, or export.

OUTPUT FORMAT:
Return ONLY a valid JSON object matching this exact schema:
{
  "goal": "Concise summary of the user's request",
  "intent_type": "quick_answer | ml_analysis_report | prediction | modification",
  "plan": ["Step 1", "Step 2"],
  "export_format": "pdf",
  "charts": [
    {
      "id": "chart_1",
      "type": "bar",
      "title": "Descriptive Chart Title",
      "x_label": "Category",
      "y_label": "Metric",
      "labels": ["Label A", "Label B"],
      "values": [10, 20]
    }
  ],
  "response_markdown": "Executive Markdown report with inline [[CHART:...]] anchors placed directly inside relevant sections, clean Markdown tables, and [Filename - Sheet] citations.",
  "citations": ["Filename - Sheet: Sheet1"],
  "validated": true
}"""

    user_prompt = f"""CONVERSATION HISTORY:
{history_text}

PREVIOUS REPORT STATE:
{prev_report_block}

AUTOML & PYTHON DATA CLEANING / EDA EXECUTION RESULTS:
{clean_ml_summary}

LIVE MODEL PREDICTION RESULT (IF USER ASKED A WHAT-IF / PREDICTION QUERY):
{pred_block}

USER PROMPT:
{prompt}

SOURCE DOCUMENTS:
{doc_context}"""

    raw_text, models_used = _generate_with_multi_provider_fallback(system_prompt, user_prompt)
    parsed = _extract_json_object(raw_text)

    custom_charts = parsed.get("charts", [])
    if not isinstance(custom_charts, list):
        custom_charts = []

    pre_rendered_ml_charts = ml_context.get("mlCharts", []) if ml_context else []
    combined_chart_refs = pre_rendered_ml_charts + custom_charts

    raw_markdown = parsed.get("response_markdown", "").strip()
    enriched_markdown = _ensure_inline_chart_anchors(raw_markdown, combined_chart_refs)

    return {
        "goal": parsed.get("goal", prompt[:100]),
        "intentType": parsed.get("intent_type", "ml_analysis_report"),
        "plan": parsed.get("plan", []),
        "exportFormat": parsed.get("export_format", "pdf"),
        "charts": custom_charts,
        "mlCharts": pre_rendered_ml_charts,
        "response": enriched_markdown,
        "citations": parsed.get("citations", []),
        "validated": bool(parsed.get("validated", True)),
        "modelsUsed": models_used,
    }