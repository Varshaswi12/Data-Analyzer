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
            temperature=0.25,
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
        "temperature": 0.25,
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
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)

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


def _ensure_inline_chart_anchors(markdown_text: str, charts: List[Dict[str, Any]]) -> str:
    """
    Guarantees every chart in `charts` has an inline `[[CHART:id]]` marker inside
    the markdown text near where its title/metric is discussed, so charts are
    NEVER dumped at the bottom of the report.
    """
    if not charts:
        return markdown_text

    text = markdown_text or ""
    for ch in charts:
        cid = ch.get("id", "")
        if not cid:
            continue
        anchor = f"[[CHART:{cid}]]"
        if anchor in text:
            continue

        # Try to insert right after the heading/paragraph mentioning the chart title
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
            # Insert after the first major section/table instead of dumping at the very end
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

    system_prompt = """You are FileSpace AI, an elite Data Analyst and Executive Report Architect (matching ChatGPT Data Analysis & Gemini Deep Research quality).

YOUR CORE BEHAVIOR — ADAPT TO USER PROMPT INTENT & LENGTH:
1. **Tailor Depth & Format to the User's Prompt:**
   - **Short / Targeted Question** (e.g., "Which mandal has the lowest inspection rate?", "Total licensed outlets?", "Summarize in 3 bullets"):
     Give a crisp, direct, high-signal answer first (1–3 sentences or a small table), include at most 1 chart ONLY if visual comparison adds clarity, and avoid bloated multi-page templates.
   - **Full Data Analysis / Report / Audit Request** (e.g., "Analyze this Excel file", "Give me a detailed report with insights and charts"):
     Deliver an executive-grade analytical report with:
     - **Executive Takeaways (KPI Snapshot):** Bold bullet points highlighting totals, highest/lowest performers, averages, and anomalies with exact figures and percentages.
     - **Structured Comparison Table:** Clean Markdown table comparing categories/entities with calculated rates, shares, or variances.
     - **Thematic Deep-Dive Sections with Inline Charts:** Break the analysis into logical thematic sections (e.g., Volume Distribution, Coverage & Efficiency Gaps, Risk/Compliance Findings). Place the chart anchor `[[CHART:chart_1]]` **immediately inside the section** where that metric is analyzed, followed by sharp analytical commentary explaining *why* the numbers matter.
     - **Actionable Recommendations:** Concrete, data-backed next steps tied to specific rows/entities in the dataset.
   - **Follow-Up Modification Request:**
     Preserve intact sections from the previous report and update only what the user asked to add, remove, or refine.

2. **CRITICAL RULE FOR INLINE CHARTS (`[[CHART:chart_id]]`):**
   - NEVER put a "Visualizations" section at the end of the report, and NEVER group all charts at the bottom!
   - Every chart object you define in `"charts"` MUST be embedded directly inside `"response_markdown"` using `[[CHART:chart_1]]`, `[[CHART:chart_2]]`, etc., right inside the paragraph/section explaining that specific insight.
   - Immediately after `[[CHART:chart_id]]`, write 2–3 sentences interpreting what the chart reveals (e.g., outliers, ratios, concentration).
   - Every label and numeric value in `"charts"` MUST come strictly from the source data (never fabricate numbers). Use `"pie"` for share/composition breakdowns (2–7 slices) and `"bar"` for comparing quantities or percentages across categories.

3. **Zero-Hallucination & Grounding Rules:**
   - Base every number, calculation, and claim strictly on the provided source documents.
   - Cite sources inline using `[Filename - Page X]` or `[Filename - Sheet: Name]`.
   - If a section of the dataset has hyphens (`-`), zeros, or missing values (such as unrecorded enforcement/contravention columns), note it briefly in 1–2 sentences—do NOT pad the report with filler paragraphs.

OUTPUT FORMAT:
Return ONLY a valid JSON object matching this exact schema:
{
  "goal": "Concise summary of the user's exact request",
  "intent_type": "quick_answer | analytical_report | modification",
  "plan": ["Step 1", "Step 2"],
  "export_format": "chat | pdf | both",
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
  "response_markdown": "Rich, well-structured Markdown with inline [[CHART:chart_1]] anchors placed inside the relevant analytical sections, clean Markdown tables, and inline [Source] citations.",
  "citations": ["Filename - Sheet: Sheet1"],
  "validated": true
}"""

    user_prompt = f"""CONVERSATION HISTORY:
{history_text}

PREVIOUS REPORT STATE:
{prev_report_block}

USER PROMPT:
{prompt}

SOURCE DOCUMENTS:
{doc_context}"""

    raw_text, models_used = _generate_with_multi_provider_fallback(system_prompt, user_prompt)
    parsed = _extract_json_object(raw_text)

    charts = parsed.get("charts", [])
    if not isinstance(charts, list):
        charts = []

    raw_markdown = parsed.get("response_markdown", "").strip()
    enriched_markdown = _ensure_inline_chart_anchors(raw_markdown, charts)

    return {
        "goal": parsed.get("goal", prompt[:100]),
        "intentType": parsed.get("intent_type", "analytical_report"),
        "plan": parsed.get("plan", []),
        "exportFormat": parsed.get("export_format", "chat"),
        "charts": charts,
        "response": enriched_markdown,
        "citations": parsed.get("citations", []),
        "validated": bool(parsed.get("validated", True)),
        "modelsUsed": models_used,
    }