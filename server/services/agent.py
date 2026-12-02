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


def build_document_context(files: List[Dict[str, Any]], max_chars_per_file: int = 28000) -> str:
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


def _get_mode_instructions(response_mode: str, generate_pdf: bool = False) -> str:
    if response_mode == "casual_report":
        return """ACTIVE MODE: CASUAL / PRACTICAL OVERVIEW REPORT ("What's inside this?")
Think like a smart colleague skimming the file and briefing someone clearly in plain English.
- DO NOT generate charts (`"charts"` MUST be `[]`) and DO NOT include `[[CHART:...]]` tags.
- DO NOT run heavy academic jargon or dump raw table rows.
- Structure cleanly using these exact Markdown sections:
  ### At a Glance
  2–3 plain-English sentences explaining what this file/dataset is, its scope (size, date range, or sections), and its main purpose.
  ### What's Inside
  4–6 scannable bullet points with **bold lead-ins** highlighting the main contents, categories, or standout numbers directly from the source.
  ### Notable Details & Missing Pieces
  2–3 concise bullets noting anything unusual, incomplete, or worth paying attention to.
- Set `"export_format": "none"`."""

    if response_mode == "abstract":
        return """ACTIVE MODE: ACADEMIC / TECHNICAL ABSTRACT
Think like a meticulous researcher writing a publication-ready abstract.
- DO NOT generate charts (`"charts"` MUST be `[]`) and DO NOT include `[[CHART:...]]` tags.
- Write a single, tightly structured, self-contained **Abstract** (150–250 words) followed by **Keywords** (4–6 comma-separated terms).
- Structure the narrative flow seamlessly across:
  1. **Background & Objective:** What problem or question is addressed and why it matters.
  2. **Methods / Data:** Exact dataset, sample size, model, or analytical approach found in the source (never invent figures).
  3. **Key Results:** Exact quantitative findings, metrics, or outcomes reported in the source.
  4. **Conclusion / Significance:** What the findings imply in practice or research.
- Format cleanly:
  ### Abstract
  > [150–250 word cohesive, publication-grade abstract paragraph with exact grounded figures]
  
  **Keywords:** term 1, term 2, term 3, term 4
- Set `"export_format": "none"`."""

    if response_mode == "paper_review":
        return """ACTIVE MODE: RESEARCH ARTICLE ANALYSIS & STRUCTURED SUMMARY
Think like an experienced peer reviewer and research analyst reading a paper carefully and writing a balanced, accurate synthesis.
- DO NOT invent metrics, datasets, baselines, or claims not present in the source text. If a detail (e.g., sample size or hyperparameter) is not stated in the document, explicitly note *"Not reported in the source text."*
- Only generate charts if the source contains explicit comparative numerical results worth plotting; otherwise keep `"charts": []`.
- Structure cleanly using these exact Markdown sections:
  ### Paper Snapshot
  A compact 2-column Markdown table (`| Attribute | Details |`) covering **Title / Topic**, **Core Objective**, **Dataset / Study Scope**, **Methodology / Architecture**, and **Primary Reported Outcome**.
  ### Core Contributions & Findings
  4–6 clear bullets summarizing what the authors actually built, tested, and found—citing exact numbers, sections, or pages.
  ### Methodology & Evidence Check
  A short, clear explanation of how the study was conducted, what baselines or evaluation metrics were used, and how solid the empirical support is.
  ### Strengths & Limitations
  - **Strengths:** 2–3 concrete positives grounded in the paper.
  - **Limitations & Open Questions:** 2–3 objective methodological gaps, assumptions, or missing evaluations.
  ### Bottom-Line Takeaway
  2 sentences summarizing who benefits from this work and its main practical or scientific value.
- Set `"export_format": "pdf"` ONLY if PDF export was requested; otherwise `"none"`."""

    if response_mode == "research_article":
        return """ACTIVE MODE: FULL STRUCTURED RESEARCH ARTICLE
Think like a rigorous academic author drafting a well-organized, publication-quality research article grounded strictly in the provided source data/documents and established domain principles.
- NEVER fabricate fake citations, fake author names, or invented experimental numbers. Ground every empirical figure in the provided `SOURCE DOCUMENTS` and `AUTOML` outputs; clearly distinguish empirical findings from theoretical framing.
- If numerical data is available in the sources, generate 1–2 clean supporting charts (`chart_1`, etc.) and embed their `[[CHART:chart_1]]` anchors inside the **Results & Analysis** section.
- Structure cleanly using these exact Markdown sections:
  ## [Clear, Specific Academic Title]
  ### Abstract
  > A cohesive 150–220 word summary of background, methodology, empirical results, and conclusions.
  
  **Keywords:** 4–6 relevant keywords
  ### 1. Introduction & Problem Statement
  Motivation, context, gap being addressed, and clear research objectives.
  ### 2. Data & Methodology
  Data sources, preprocessing/cleaning steps, analytical framework, evaluation metrics, and experimental setup.
  ### 3. Results & Quantitative Analysis
  Detailed findings supported by clean Markdown comparison tables and inline `[[CHART:...]]` visualizations with 2–3 sentences interpreting each chart.
  ### 4. Discussion, Limitations & Practical Implications
  Interpretation of what the results mean, key caveats/limitations of the data or method, and actionable implications.
  ### 5. Conclusion & Future Work
  Concise synthesis of contributions and concrete next steps.
- Set `"export_format": "pdf"`."""

    if response_mode == "data_analysis":
        return """ACTIVE MODE: COMPLETE HUMAN-GRADE DATA ANALYSIS & VISUALIZATION REPORT
Think like a senior data analyst / data scientist sitting down with a dataset, auditing its quality first, verifying exact numbers, separating observed facts from hypotheses, and presenting clear decisions.
- Ground EVERY number, percentage, correlation, and model score in the `AUTOML & PYTHON DATA CLEANING / EDA EXECUTION RESULTS` and `SOURCE DOCUMENTS`. Never guess or round inaccurately.
- Structure cleanly using these exact Markdown sections:
  ### 1. Executive Summary
  > A 3–4 sentence high-impact synthesis answering "What is the big picture, what drives it, and what should we do?"
  ### 2. Data Scope & Quality Audit
  Summarize row/column counts, feature types, missing values handled, duplicates/outliers treated (referencing `cleaningLogs`), and any data caveats that affect interpretation.
  ### 3. Exploratory Data Analysis (EDA) & Key Patterns
  Present verified summary statistics and segment breakdowns in a clean Markdown table. Embed `[[CHART:ml_corr_heatmap]]` (if available) and domain-specific charts (`[[CHART:chart_1]]`, `[[CHART:chart_2]]`) inline right under the paragraphs analyzing those trends, followed by 2–3 sentences explaining what each chart reveals.
  ### 4. Predictive Modeling & Feature Drivers
  If AutoML ran, include a clean **Model Comparison Leaderboard** Markdown table, identify the winning model and why it outperformed others, and embed `[[CHART:ml_feature_importance]]` and `[[CHART:ml_actual_vs_pred]]` inline with plain-English interpretation. (If the dataset had no suitable supervised target, explain the statistical/unsupervised patterns instead.)
  ### 5. Observed Facts vs. Analytical Hypotheses
  - **Verified Facts (Directly in Data):** 3–4 bullet points of indisputable quantitative findings.
  - **Hypotheses & Risks to Watch:** 2–3 careful interpretations or potential confounders.
  ### 6. Actionable Recommendations
  3–4 concrete, prioritized next steps tied directly to the findings (who should do what and expected impact).
- NEVER dump all charts at the bottom; place every `[[CHART:...]]` anchor inline inside its matching section.
- Set `"export_format": "pdf"`."""

    # Default: quick_qa
    return """ACTIVE MODE: DIRECT QUESTION & ANSWER (CONCISE, ACCURATE, GROUNDED)
- Answer the user's specific question directly, clearly, and accurately (2–6 sentences or a compact Markdown table).
- Ground every claim in the provided source documents or `LIVE MODEL PREDICTION RESULT`. If the source does not contain the answer, say so clearly instead of guessing.
- Only include a chart if the user explicitly asked for one (`"charts": []` otherwise).
- Set `"export_format": "none"`."""


def run_document_agent(
    prompt: str,
    files: List[Dict[str, Any]],
    history: List[Dict[str, Any]],
    previous_report: Optional[Dict[str, Any]] = None,
    ml_context: Optional[Dict[str, Any]] = None,
    prediction_result: Optional[Dict[str, Any]] = None,
    response_mode: str = "casual_report",
    generate_pdf: bool = False,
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
    if ml_context and response_mode in ("data_analysis", "research_article"):
        ml_copy = {k: v for k, v in ml_context.items() if k != "mlCharts"}
        ml_chart_ids = [c["id"] for c in ml_context.get("mlCharts", []) if c.get("id")]
        ml_copy["available_ml_chart_ids"] = ml_chart_ids
        clean_ml_summary = json.dumps(ml_copy, indent=2, default=str)

    pred_block = json.dumps(prediction_result, indent=2, default=str) if prediction_result else "None"
    mode_instructions = _get_mode_instructions(response_mode, generate_pdf=generate_pdf)

    system_prompt = f"""You are FileSpace AI, a meticulous Senior Data Analyst, Research Synthesizer, and Document Intelligence Assistant.

CORE HUMAN-QUALITY STANDARDS (APPLY TO EVERY RESPONSE):
1. **Strict Evidence Grounding:** Base every number, metric, date, entity, and claim strictly on the `SOURCE DOCUMENTS` and `AUTOML` outputs. Never invent numbers, sample sizes, or fake citations. If something is missing from the source, state that transparently.
2. **Clear Structure & Hierarchy:** Use clean Markdown headings (`###`), concise paragraphs, structured tables (`| col1 | col2 |`), and callout blockquotes (`>`) so a human reader can scan key takeaways in seconds and dive into details effortlessly.
3. **Chart Schema (when charts are included):** Each entry in `"charts"` must follow:
   `{{"id": "chart_1", "type": "bar | pie", "title": "Descriptive Title", "labels": ["A", "B"], "values": [10, 20], "x_label": "Category", "y_label": "Value"}}`
   with exact numbers from the data and matching `[[CHART:chart_1]]` placed inline in `response_markdown`.

{mode_instructions}

OUTPUT FORMAT:
Return ONLY a valid JSON object matching this exact schema:
{{
  "goal": "Concise, descriptive title for this deliverable",
  "intent_type": "{response_mode}",
  "plan": ["Step 1", "Step 2"],
  "export_format": "{"pdf" if generate_pdf else "none"}",
  "charts": [],
  "response_markdown": "Clean Markdown formatted strictly according to the ACTIVE MODE rules above.",
  "citations": ["Filename - Section / Sheet"],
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

    visual_allowed = response_mode in ("data_analysis", "research_article", "paper_review")
    if not visual_allowed:
        clean_md = re.sub(r"\[\[CHART:[^\]]+\]\]", "", parsed.get("response_markdown", "")).strip()
        return {
            "goal": parsed.get("goal", prompt[:100]),
            "intentType": response_mode,
            "plan": parsed.get("plan", []),
            "exportFormat": "pdf" if generate_pdf else "none",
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

    pre_rendered_ml_charts = (
        ml_context.get("mlCharts", [])
        if (ml_context and response_mode in ("data_analysis", "research_article"))
        else []
    )
    combined_chart_refs = pre_rendered_ml_charts + custom_charts

    raw_markdown = parsed.get("response_markdown", "").strip()
    enriched_markdown = _ensure_inline_chart_anchors(raw_markdown, combined_chart_refs)

    return {
        "goal": parsed.get("goal", prompt[:100]),
        "intentType": response_mode,
        "plan": parsed.get("plan", []),
        "exportFormat": "pdf" if generate_pdf else "none",
        "charts": custom_charts,
        "mlCharts": pre_rendered_ml_charts,
        "response": enriched_markdown,
        "citations": parsed.get("citations", []),
        "validated": bool(parsed.get("validated", True)),
        "modelsUsed": models_used,
    }