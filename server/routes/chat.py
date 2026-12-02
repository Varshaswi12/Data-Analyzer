import os
import re
import json
import time
import asyncio
from datetime import datetime
from typing import List, Dict
from bson import ObjectId
from fastapi import APIRouter, HTTPException, Depends, Header
from fastapi.responses import StreamingResponse
from ..db import get_db
from ..models import ChatRequest
from ..services.agent import run_document_agent
from ..services.extractor import extract_document
from ..services.report_generator import generate_chart_images, build_pdf_report
from ..services.ml_engine import (
    run_autonomous_ml_pipeline,
    predict_with_saved_model,
    TABULAR_EXTS,
)
from ..services.rag import (
    ensure_files_indexed,
    retrieve_relevant_chunks,
)
from .auth import get_current_user_id

router = APIRouter(prefix="/api/chat", tags=["chat"])


def format_conversation_summary(doc: dict) -> dict:
    return {
        "id": str(doc["_id"]),
        "_id": str(doc["_id"]),
        "title": doc.get("title", "Untitled Chat"),
        "createdAt": doc.get("createdAt"),
        "updatedAt": doc.get("updatedAt"),
    }


def format_conversation_full(doc: dict, db=None) -> dict:
    all_fids = []
    for m in doc.get("messages", []):
        for fid in m.get("fileIds", []):
            if ObjectId.is_valid(str(fid)):
                all_fids.append(ObjectId(str(fid)))

    files_map = {}
    if db is not None and all_fids:
        for fdoc in db.files.find(
            {"_id": {"$in": all_fids}},
            {"originalName": 1, "extension": 1, "sizeBytes": 1},
        ):
            files_map[str(fdoc["_id"])] = {
                "id": str(fdoc["_id"]),
                "originalName": fdoc.get("originalName", "Attached File"),
                "extension": fdoc.get("extension", ""),
                "sizeBytes": fdoc.get("sizeBytes", 0),
            }

    messages = []
    for m in doc.get("messages", []):
        file_ids = [str(fid) for fid in m.get("fileIds", [])]
        attachments = m.get("attachments") or [
            files_map[fid] for fid in file_ids if fid in files_map
        ]
        messages.append({
            "role": m.get("role"),
            "content": m.get("content"),
            "fileIds": file_ids,
            "attachments": attachments,
            "workflowMeta": m.get("workflowMeta", {}),
            "createdAt": m.get("createdAt"),
        })

    return {
        "id": str(doc["_id"]),
        "_id": str(doc["_id"]),
        "title": doc.get("title", "Untitled Chat"),
        "messages": messages,
        "createdAt": doc.get("createdAt"),
        "updatedAt": doc.get("updatedAt"),
    }


@router.get("/")
def list_conversations(user_id: str = Depends(get_current_user_id)):
    try:
        db = get_db()
        cursor = (
            db.conversations.find(
                {"userId": user_id},
                {"title": 1, "updatedAt": 1, "createdAt": 1},
            )
            .sort("updatedAt", -1)
            .limit(50)
        )
        conversations = [format_conversation_summary(doc) for doc in cursor]
        return {"success": True, "conversations": conversations}
    except Exception as e:
        return {"success": False, "conversations": [], "message": str(e)}


@router.get("/{conv_id}")
def get_conversation(conv_id: str, user_id: str = Depends(get_current_user_id)):
    try:
        db = get_db()
        doc = db.conversations.find_one({"_id": ObjectId(conv_id), "userId": user_id})
        if not doc:
            raise HTTPException(status_code=404, detail="Conversation not found")
        return {"success": True, "conversation": format_conversation_full(doc, db)}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


def _load_and_heal_files(db, file_ids, user_id: str):
    files = []
    if file_ids:
        valid_ids = [ObjectId(fid) for fid in file_ids if ObjectId.is_valid(str(fid))]
        if valid_ids:
            files = list(db.files.find({"_id": {"$in": valid_ids}, "userId": user_id}))
    else:
        files = list(db.files.find({"userId": user_id}).sort("createdAt", -1).limit(5))

    for f in files:
        if not (f.get("extractedText") or "").strip():
            raw_bytes = bytes(f["data"]) if f.get("data") else None
            if not raw_bytes and f.get("filePath") and os.path.exists(f["filePath"]):
                with open(f["filePath"], "rb") as disk_f:
                    raw_bytes = disk_f.read()
            if raw_bytes:
                try:
                    ext = f.get("extension") or f.get("originalName", "").split(".")[-1]
                    extracted = extract_document(raw_bytes, f.get("originalName", "file"), ext)
                    f["extractedText"] = extracted.get("extractedText", "")
                    f["pages"] = extracted.get("pages", [])
                    db.files.update_one(
                        {"_id": f["_id"], "userId": user_id},
                        {"$set": {
                            "extractedText": f["extractedText"],
                            "pages": f["pages"],
                            "pageCount": extracted.get("pageCount", 0),
                            "extractionStatus": "completed",
                            "extractionError": None,
                        }}
                    )
                except Exception as ex:
                    print(f"[Auto-Extract Warning] Could not re-extract {f.get('originalName')}: {ex}")
        f.pop("data", None)

    ensure_files_indexed(db, files)
    return files


def _extract_feature_overrides_from_prompt(prompt: str, feature_cols: list) -> dict:
    overrides = {}
    for col in feature_cols:
        pattern = re.compile(rf"{re.escape(col)}\s*(?:=|:|is|of)\s*([0-9]+(?:\.[0-9]+)?|[a-zA-Z0-9_-]+)", re.IGNORECASE)
        match = pattern.search(prompt)
        if match:
            raw_val = match.group(1)
            try:
                overrides[col] = float(raw_val)
            except ValueError:
                overrides[col] = raw_val
    return overrides


def _should_use_workspace_pipeline(prompt: str, has_attached_files: bool, conv_has_files: bool) -> bool:
    if has_attached_files:
        return True

    p = prompt.lower().strip()
    cleaned = re.sub(r"[^\w\s]", "", p).strip()

    casual_phrases = {
        "hi", "hii", "hiii", "hello", "hey", "heyy", "yo", "sup",
        "good morning", "good afternoon", "good evening", "good night",
        "how are you", "how r u", "whats up", "what is up",
        "thanks", "thank you", "thx", "ok", "okay", "cool", "great", "nice",
        "bye", "goodbye", "see you", "who are you", "what can you do", "help"
    }
    if cleaned in casual_phrases or len(cleaned) <= 3:
        return False

    workspace_intent = bool(re.search(
        r"\b(file|files|document|documents|doc|docx|pdf|csv|xlsx|excel|notebook|ipynb|resume|cv|"
        r"dataset|data|report|chart|graph|plot|visuali[sz]e|summari[sz]e|summary|library|uploaded|"
        r"extract|analyze|analyse|model|train|predict|forecast|table|page|section|according to|based on|"
        r"abstract|research|article|paper|manuscript|review|critique|literature)\b",
        p,
    ))
    if workspace_intent:
        return True

    if conv_has_files:
        return True

    return False


def _classify_prompt_mode(prompt: str) -> dict:
    p = prompt.lower().strip()

    explicit_pdf = bool(re.search(r"\b(pdf|downloadable|export\s+pdf|save\s+as\s+pdf)\b", p))
    wants_visuals = bool(re.search(
        r"\b(visuali[sz]ations?|visuals?|charts?|graphs?|plots?|heatmap|histogram|dashboard|eda|exploratory)\b", p
    ))
    wants_ml = bool(re.search(
        r"\b(train|machine learning|automl|random forest|regression|classif|feature importance|accuracy|r2|rmse)\b", p
    ))

    # 1. Abstract request
    if re.search(r"\b(write|generate|draft|create|give)?\s*(an?\s+)?abstract\b", p):
        return {
            "mode": "abstract",
            "include_visuals": False,
            "run_automl": False,
            "generate_pdf": explicit_pdf,
            "run_rag": True,
            "step_extract": "Inspecting source material for core problem, method & results",
            "step_rag": "Retrieving key sections & quantitative findings",
            "step_agent": "Drafting & polishing publication-grade abstract",
        }

    # 2. Research article / paper review & critique
    if re.search(
        r"\b(research\s+(article|paper)|this\s+(article|paper)|the\s+(article|paper)|literature\s+review|critique|peer\s+review)\b",
        p,
    ) and re.search(r"\b(analy[sz]e|summari[sz]e|summary|review|critique|evaluate|break\s*down|explain)\b", p):
        return {
            "mode": "paper_review",
            "include_visuals": wants_visuals,
            "run_automl": False,
            "generate_pdf": explicit_pdf,
            "run_rag": True,
            "step_extract": "Parsing article sections, methodology & reported metrics",
            "step_rag": "Cross-checking claims, baselines & results across passages",
            "step_agent": "Synthesizing structured paper review, strengths & limitations",
        }

    # 3. Writing a new research article / manuscript
    if re.search(r"\b(write|draft|generate|compose|prepare)\s+(a\s+|an\s+|full\s+|complete\s+)?(research\s+(article|paper)|manuscript)\b", p):
        return {
            "mode": "research_article",
            "include_visuals": True,
            "run_automl": True,
            "generate_pdf": True,
            "run_rag": True,
            "step_extract": "Gathering source evidence, datasets & structural references",
            "step_rag": "Retrieving supporting evidence across workspace documents",
            "step_agent": "Authoring structured research article (Abstract to Conclusion)",
        }

    # 4. Complete / deep data analysis & visualization report
    if (
        wants_visuals
        or wants_ml
        or re.search(
            r"\b(complete|full|deep|detailed|comprehensive|thorough|in-depth)\s+(data\s+)?(analysis|analytics|report|breakdown|audit|study)\b",
            p,
        )
        or re.search(r"\b(data\s+analysis|analyze\s+(the\s+|this\s+)?data|analyse\s+(the\s+|this\s+)?data)\b", p)
    ):
        return {
            "mode": "data_analysis",
            "include_visuals": True,
            "run_automl": True,
            "generate_pdf": True,
            "run_rag": True,
            "step_extract": "Loading files & auditing schema / document structure",
            "step_rag": "Retrieving relevant context passages across documents",
            "step_agent": "Synthesizing statistical insights, visuals & executive report",
        }

    # 5. Casual / quick overview report ("what's inside", "normal report", "summary")
    if re.search(
        r"\b(what\s+is\s+inside|whats\s+inside|what's\s+inside|inside\s+(it|this|the\s+file)|"
        r"normal\s+report|casual\s+report|quick\s+report|brief\s+report|report|"
        r"summari[sz]e|summary|overview|tl;?dr|brief|highlights|key\s+takeaways|gist)\b",
        p,
    ):
        return {
            "mode": "casual_report",
            "include_visuals": False,
            "run_automl": False,
            "generate_pdf": explicit_pdf,
            "run_rag": False,
            "step_extract": "Inspecting file contents, structure & key figures",
            "step_rag": "Checking supporting passages",
            "step_agent": "Drafting clear, plain-English overview report",
        }

    # 6. Direct Q&A
    return {
        "mode": "quick_qa",
        "include_visuals": False,
        "run_automl": False,
        "generate_pdf": explicit_pdf,
        "run_rag": True,
        "step_extract": "Loading conversation memory & source files",
        "step_rag": "Searching indexed passages for exact answer",
        "step_agent": "Formulating grounded answer & citations",
    }


def _apply_rag_context_to_files(files: List[dict], chunks: List[dict]) -> List[dict]:
    grouped: Dict[str, List[dict]] = {}
    for ch in chunks:
        grouped.setdefault(ch["fileIdStr"], []).append(ch)

    rag_files = []
    for f in files:
        fid = str(f["_id"])
        ext = (f.get("extension") or f.get("originalName", "").split(".")[-1]).lower()
        if ext in TABULAR_EXTS:
            rag_files.append(f)
            continue

        matched = grouped.get(fid, [])
        if matched:
            f_copy = dict(f)
            formatted_blocks = [
                f"[{c['originalName']} | {c['locationLabel']}]\n{c['text']}"
                for c in matched
            ]
            f_copy["extractedText"] = "\n\n---\n\n".join(formatted_blocks)
            rag_files.append(f_copy)

    existing_ids = {str(f["_id"]) for f in rag_files}
    for fid, matched in grouped.items():
        if fid not in existing_ids and matched:
            first = matched[0]
            formatted_blocks = [
                f"[{c['originalName']} | {c['locationLabel']}]\n{c['text']}"
                for c in matched
            ]
            rag_files.append({
                "_id": ObjectId(fid),
                "originalName": first["originalName"],
                "extension": first["extension"],
                "extractedText": "\n\n---\n\n".join(formatted_blocks),
            })

    return rag_files or files


@router.post("/stream")
async def stream_chat_with_agent(
    req: ChatRequest,
    user_id: str = Depends(get_current_user_id),
    authorization: str = Header(default=""),
):
    prompt = req.prompt.strip()
    if not prompt:
        raise HTTPException(status_code=400, detail="Prompt is required.")

    raw_token = authorization.split(" ", 1)[1].strip() if authorization.startswith("Bearer ") else ""

    def sse_event(payload: dict) -> str:
        return f"data: {json.dumps(payload, default=str)}\n\n"

    async def event_generator():
        workflow_start = time.perf_counter()
        completed_steps = []
        current_step = {"stepId": "init", "label": "Thinking", "start": workflow_start}

        try:
            db = get_db()

            conv_doc = None
            if req.conversationId:
                try:
                    conv_doc = db.conversations.find_one({
                        "_id": ObjectId(req.conversationId),
                        "userId": user_id,
                    })
                except Exception:
                    conv_doc = None

            if not conv_doc:
                conv_doc = {
                    "userId": user_id,
                    "title": prompt[:60],
                    "messages": [],
                    "createdAt": datetime.utcnow(),
                    "updatedAt": datetime.utcnow(),
                }
                res = db.conversations.insert_one(conv_doc)
                conv_doc["_id"] = res.inserted_id

            effective_file_ids = list(req.fileIds or [])
            if (
                req.editMessageIndex is not None
                and 0 <= req.editMessageIndex < len(conv_doc.get("messages", []))
            ):
                target_msg = conv_doc["messages"][req.editMessageIndex]
                if not effective_file_ids and target_msg.get("fileIds"):
                    effective_file_ids = [str(fid) for fid in target_msg["fileIds"]]
                conv_doc["messages"] = conv_doc["messages"][: req.editMessageIndex]
                if req.editMessageIndex == 0:
                    conv_doc["title"] = prompt[:60]

            conv_has_files = any(
                bool(m.get("fileIds")) for m in conv_doc.get("messages", [])
            )
            use_workspace_pipeline = _should_use_workspace_pipeline(
                prompt,
                has_attached_files=bool(effective_file_ids),
                conv_has_files=conv_has_files,
            )

            # =========================================================================
            # FAST CONVERSATIONAL PATH
            # =========================================================================
            if not use_workspace_pipeline:
                agent_output = await asyncio.to_thread(
                    run_document_agent,
                    prompt=prompt,
                    files=[],
                    history=conv_doc.get("messages", []),
                    previous_report=None,
                    ml_context=None,
                    prediction_result=None,
                    response_mode="quick_qa",
                    generate_pdf=False,
                )

                total_seconds = round(time.perf_counter() - workflow_start, 2)
                now = datetime.utcnow()

                user_msg = {
                    "role": "user",
                    "content": prompt,
                    "fileIds": [],
                    "attachments": [],
                    "createdAt": now,
                }

                assistant_msg = {
                    "role": "assistant",
                    "content": agent_output["response"],
                    "fileIds": [],
                    "workflowMeta": {
                        "goal": "",
                        "plan": [],
                        "citations": [],
                        "exportFormat": "none",
                        "validated": True,
                        "modelsUsed": agent_output.get("modelsUsed", []),
                        "rawCharts": [],
                        "charts": [],
                        "generatedPdf": None,
                        "executionSteps": [],
                        "totalSeconds": total_seconds,
                        "failed": False,
                    },
                    "createdAt": now,
                }

                conv_doc["messages"].append(user_msg)
                conv_doc["messages"].append(assistant_msg)
                conv_doc["updatedAt"] = now

                db.conversations.update_one(
                    {"_id": conv_doc["_id"], "userId": user_id},
                    {"$set": {
                        "title": conv_doc["title"],
                        "messages": conv_doc["messages"],
                        "updatedAt": now,
                    }},
                )

                yield sse_event({
                    "type": "complete",
                    "success": True,
                    "reply": agent_output["response"],
                    "charts": [],
                    "generatedPdf": None,
                    "executionSteps": [],
                    "totalSeconds": total_seconds,
                    "meta": assistant_msg["workflowMeta"],
                    "conversation": format_conversation_full(conv_doc, db),
                })
                return

            # =========================================================================
            # ADAPTIVE WORKSPACE / REPORT / RESEARCH PIPELINE
            # =========================================================================
            intent_cfg = _classify_prompt_mode(prompt)

            # --- STEP 1: Context, Memory & Document Extraction ---
            t0 = time.perf_counter()
            current_step = {
                "stepId": "extract",
                "label": intent_cfg["step_extract"],
                "start": t0,
            }
            yield sse_event({
                "type": "step_start",
                "stepId": current_step["stepId"],
                "label": current_step["label"],
                "elapsed": round(time.perf_counter() - workflow_start, 2),
            })

            conv_id_str = str(conv_doc["_id"])

            if not effective_file_ids and conv_has_files:
                seen_fids = []
                for m in conv_doc.get("messages", []):
                    for fid in m.get("fileIds", []):
                        fid_s = str(fid)
                        if fid_s not in seen_fids:
                            seen_fids.append(fid_s)
                effective_file_ids = seen_fids

            files = await asyncio.to_thread(_load_and_heal_files, db, effective_file_ids, user_id)

            previous_report = None
            for msg in reversed(conv_doc.get("messages", [])):
                if msg.get("role") == "assistant":
                    meta = msg.get("workflowMeta", {})
                    previous_report = {
                        "content": msg.get("content", ""),
                        "charts": meta.get("rawCharts", []),
                    }
                    break

            step1_dur = round(time.perf_counter() - t0, 2)
            step1_info = {
                "stepId": "extract",
                "label": f"Inspected & extracted {len(files)} source file(s)",
                "duration": step1_dur,
                "status": "done",
            }
            completed_steps.append(step1_info)
            yield sse_event({
                "type": "step_done",
                **step1_info,
                "elapsed": round(time.perf_counter() - workflow_start, 2),
            })

            # --- STEP 1.5: Hybrid RAG Retrieval ---
            user_non_tabular_docs = list(db.files.find(
                {"userId": user_id, "extension": {"$nin": list(TABULAR_EXTS)}},
                {"_id": 1}
            ))
            user_non_tabular_ids = [str(d["_id"]) for d in user_non_tabular_docs]

            non_tabular_chars = sum(
                len(f.get("extractedText") or "")
                for f in files
                if (f.get("extension") or f.get("originalName", "").split(".")[-1]).lower() not in TABULAR_EXTS
            )

            should_run_rag = (
                intent_cfg["run_rag"]
                and len(user_non_tabular_ids) > 0
                and (not effective_file_ids or non_tabular_chars > 12000)
            )

            agent_files = files
            rag_citations = []

            if should_run_rag:
                t_rag = time.perf_counter()
                current_step = {
                    "stepId": "rag",
                    "label": intent_cfg["step_rag"],
                    "start": t_rag,
                }
                yield sse_event({
                    "type": "step_start",
                    "stepId": current_step["stepId"],
                    "label": current_step["label"],
                    "elapsed": round(time.perf_counter() - workflow_start, 2),
                })

                target_rag_ids = effective_file_ids if effective_file_ids else user_non_tabular_ids
                rag_res = await asyncio.to_thread(
                    retrieve_relevant_chunks,
                    db,
                    prompt,
                    target_rag_ids,
                    10,
                    5,
                )

                retrieved_chunks = rag_res.get("chunks", [])
                if retrieved_chunks:
                    agent_files = _apply_rag_context_to_files(files, retrieved_chunks)
                    seen_cites = set()
                    for ch in retrieved_chunks:
                        tag = f"{ch['originalName']} ({ch['locationLabel']})"
                        if tag not in seen_cites:
                            seen_cites.add(tag)
                            rag_citations.append(tag)

                rag_dur = round(time.perf_counter() - t_rag, 2)
                rag_step_info = {
                    "stepId": "rag",
                    "label": (
                        f"Retrieved {len(retrieved_chunks)} passage(s) across "
                        f"{rag_res.get('uniqueFiles', 0)} file(s)"
                    ),
                    "duration": rag_dur,
                    "status": "done",
                }
                completed_steps.append(rag_step_info)
                yield sse_event({
                    "type": "step_done",
                    **rag_step_info,
                    "elapsed": round(time.perf_counter() - workflow_start, 2),
                })

            # --- STEP 2: AutoML Training / Live Prediction ---
            ml_context = None
            prediction_result = None
            has_tabular = any(
                (f.get("extension") or f.get("originalName", "").split(".")[-1]).lower() in TABULAR_EXTS
                for f in files
            )
            existing_model = db.ml_models.find_one({"conversationId": conv_id_str}, sort=[("createdAt", -1)])
            is_prediction_query = bool(
                existing_model
                and re.search(r"\b(predict|forecast|estimate|what if|if\s+\w+\s*=|expected)\b", prompt.lower())
            )

            if is_prediction_query and existing_model:
                t_ml = time.perf_counter()
                current_step = {
                    "stepId": "automl",
                    "label": "Running live inference with trained ML model",
                    "start": t_ml,
                }
                yield sse_event({
                    "type": "step_start",
                    "stepId": current_step["stepId"],
                    "label": current_step["label"],
                    "elapsed": round(time.perf_counter() - workflow_start, 2),
                })

                overrides = _extract_feature_overrides_from_prompt(
                    prompt, existing_model.get("featureColumns", [])
                )
                prediction_result = await asyncio.to_thread(
                    predict_with_saved_model, db, conv_id_str, overrides
                )
                ml_dur = round(time.perf_counter() - t_ml, 2)
                ml_step_info = {
                    "stepId": "automl",
                    "label": f"Executed prediction using {existing_model.get('bestModel', 'trained model')}",
                    "duration": ml_dur,
                    "status": "done",
                }
                completed_steps.append(ml_step_info)
                yield sse_event({
                    "type": "step_done",
                    **ml_step_info,
                    "elapsed": round(time.perf_counter() - workflow_start, 2),
                })

            elif has_tabular and intent_cfg["run_automl"]:
                t_ml = time.perf_counter()
                current_step = {
                    "stepId": "automl",
                    "label": "Auditing data quality, running EDA & benchmarking AutoML models",
                    "start": t_ml,
                }
                yield sse_event({
                    "type": "step_start",
                    "stepId": current_step["stepId"],
                    "label": current_step["label"],
                    "elapsed": round(time.perf_counter() - workflow_start, 2),
                })

                ml_context = await asyncio.to_thread(
                    run_autonomous_ml_pipeline, files, prompt, db, conv_id_str
                )
                if ml_context and ml_context.get("modelTrained"):
                    ml_label = (
                        f"Audited data, ran EDA & trained {ml_context['bestModel']} "
                        f"(target: {ml_context['targetColumn']})"
                    )
                else:
                    ml_label = "Completed data quality audit & exploratory data analysis (EDA)"

                ml_dur = round(time.perf_counter() - t_ml, 2)
                ml_step_info = {
                    "stepId": "automl",
                    "label": ml_label,
                    "duration": ml_dur,
                    "status": "done",
                }
                completed_steps.append(ml_step_info)
                yield sse_event({
                    "type": "step_done",
                    **ml_step_info,
                    "elapsed": round(time.perf_counter() - workflow_start, 2),
                })

            # --- STEP 3: AI Agent Synthesis ---
            t1 = time.perf_counter()
            current_step = {
                "stepId": "agent",
                "label": intent_cfg["step_agent"],
                "start": t1,
            }
            yield sse_event({
                "type": "step_start",
                "stepId": current_step["stepId"],
                "label": current_step["label"],
                "elapsed": round(time.perf_counter() - workflow_start, 2),
            })

            agent_output = await asyncio.to_thread(
                run_document_agent,
                prompt=prompt,
                files=agent_files,
                history=conv_doc.get("messages", []),
                previous_report=previous_report,
                ml_context=ml_context,
                prediction_result=prediction_result,
                response_mode=intent_cfg["mode"],
                generate_pdf=intent_cfg["generate_pdf"],
            )

            step2_dur = round(time.perf_counter() - t1, 2)
            models_tag = ", ".join(agent_output.get("modelsUsed", [])) or "LLM"
            done_labels = {
                "casual_report": f"Compiled overview report ({models_tag})",
                "abstract": f"Drafted publication-grade abstract ({models_tag})",
                "paper_review": f"Completed research paper analysis & review ({models_tag})",
                "research_article": f"Authored structured research article ({models_tag})",
                "data_analysis": f"Synthesized data analysis & executive report ({models_tag})",
                "quick_qa": f"Synthesized grounded answer ({models_tag})",
            }
            step2_info = {
                "stepId": "agent",
                "label": done_labels.get(intent_cfg["mode"], f"Completed synthesis ({models_tag})"),
                "duration": step2_dur,
                "status": "done",
            }
            completed_steps.append(step2_info)
            yield sse_event({
                "type": "step_done",
                **step2_info,
                "elapsed": round(time.perf_counter() - workflow_start, 2),
            })

            # --- STEP 4: Chart Rendering ---
            raw_charts = agent_output.get("charts", []) if intent_cfg["include_visuals"] else []
            pre_rendered_ml_charts = agent_output.get("mlCharts", []) if intent_cfg["include_visuals"] else []
            enriched_custom_charts = []

            if raw_charts:
                t2 = time.perf_counter()
                current_step = {
                    "stepId": "charts",
                    "label": f"Rendering {len(raw_charts)} data visualization(s)",
                    "start": t2,
                }
                yield sse_event({
                    "type": "step_start",
                    "stepId": current_step["stepId"],
                    "label": current_step["label"],
                    "elapsed": round(time.perf_counter() - workflow_start, 2),
                })

                enriched_custom_charts = await asyncio.to_thread(generate_chart_images, raw_charts)
                step3_dur = round(time.perf_counter() - t2, 2)
                step3_info = {
                    "stepId": "charts",
                    "label": f"Rendered {len(enriched_custom_charts)} inline chart(s)",
                    "duration": step3_dur,
                    "status": "done",
                }
                completed_steps.append(step3_info)
                yield sse_event({
                    "type": "step_done",
                    **step3_info,
                    "elapsed": round(time.perf_counter() - workflow_start, 2),
                })

            all_enriched_charts = pre_rendered_ml_charts + enriched_custom_charts
            public_charts = [
                {k: v for k, v in ch.items() if k != "_pngBytes"}
                for ch in all_enriched_charts
            ]

            merged_citations = list(dict.fromkeys(
                (agent_output.get("citations") or []) + rag_citations
            ))

            # --- STEP 5: PDF Report Generation (User-Scoped) ---
            generated_pdf = None
            if intent_cfg["generate_pdf"]:
                t3 = time.perf_counter()
                current_step = {
                    "stepId": "pdf",
                    "label": "Formatting & compiling downloadable PDF document",
                    "start": t3,
                }
                yield sse_event({
                    "type": "step_start",
                    "stepId": current_step["stepId"],
                    "label": current_step["label"],
                    "elapsed": round(time.perf_counter() - workflow_start, 2),
                })

                generated_pdf = await asyncio.to_thread(
                    build_pdf_report,
                    title=agent_output.get("goal") or "FileSpace Report",
                    markdown_text=agent_output["response"],
                    enriched_charts=all_enriched_charts,
                    citations=merged_citations,
                    db=db,
                )

                if generated_pdf and generated_pdf.get("fileId"):
                    db.files.update_one(
                        {"_id": ObjectId(generated_pdf["fileId"])},
                        {"$set": {"userId": user_id}},
                    )
                    if raw_token:
                        generated_pdf["downloadUrl"] = f"{generated_pdf['downloadUrl']}?token={raw_token}"

                step4_dur = round(time.perf_counter() - t3, 2)
                step4_info = {
                    "stepId": "pdf",
                    "label": f"Compiled downloadable PDF ({generated_pdf['fileName']})",
                    "duration": step4_dur,
                    "status": "done",
                }
                completed_steps.append(step4_info)
                yield sse_event({
                    "type": "step_done",
                    **step4_info,
                    "elapsed": round(time.perf_counter() - workflow_start, 2),
                })

            total_seconds = round(time.perf_counter() - workflow_start, 2)
            now = datetime.utcnow()

            user_attachments = [
                {
                    "id": str(f["_id"]),
                    "originalName": f.get("originalName", "Attached File"),
                    "extension": f.get("extension", ""),
                    "sizeBytes": f.get("sizeBytes", 0),
                }
                for f in files
            ] if req.fileIds else []

            user_msg = {
                "role": "user",
                "content": prompt,
                "fileIds": [f["_id"] for f in files] if req.fileIds else [],
                "attachments": user_attachments,
                "createdAt": now,
            }

            assistant_msg = {
                "role": "assistant",
                "content": agent_output["response"],
                "fileIds": [f["_id"] for f in agent_files],
                "workflowMeta": {
                    "goal": agent_output["goal"],
                    "plan": agent_output["plan"],
                    "citations": merged_citations,
                    "exportFormat": "pdf" if generated_pdf else "none",
                    "validated": agent_output["validated"],
                    "modelsUsed": agent_output.get("modelsUsed", []),
                    "rawCharts": raw_charts,
                    "charts": public_charts,
                    "generatedPdf": generated_pdf,
                    "executionSteps": completed_steps,
                    "totalSeconds": total_seconds,
                    "failed": False,
                },
                "createdAt": now,
            }

            conv_doc["messages"].append(user_msg)
            conv_doc["messages"].append(assistant_msg)
            conv_doc["updatedAt"] = now

            db.conversations.update_one(
                {"_id": conv_doc["_id"], "userId": user_id},
                {"$set": {
                    "title": conv_doc["title"],
                    "messages": conv_doc["messages"],
                    "updatedAt": now,
                }},
            )

            yield sse_event({
                "type": "complete",
                "success": True,
                "reply": agent_output["response"],
                "charts": public_charts,
                "generatedPdf": generated_pdf,
                "executionSteps": completed_steps,
                "totalSeconds": total_seconds,
                "meta": assistant_msg["workflowMeta"],
                "conversation": format_conversation_full(conv_doc, db),
            })

        except Exception as e:
            fail_dur = round(time.perf_counter() - current_step["start"], 2)
            total_seconds = round(time.perf_counter() - workflow_start, 2)
            err_detail = str(e)
            failed_step_info = {
                "stepId": current_step["stepId"],
                "label": f"Failed: {current_step['label']}",
                "error": err_detail,
                "duration": fail_dur,
                "status": "failed",
            }
            completed_steps.append(failed_step_info)

            yield sse_event({
                "type": "step_failed",
                **failed_step_info,
                "executionSteps": completed_steps,
                "totalSeconds": total_seconds,
                "detail": err_detail,
            })

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )