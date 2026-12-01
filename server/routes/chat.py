import os
import re
import json
import time
import asyncio
from datetime import datetime
from typing import List, Dict
from bson import ObjectId
from fastapi import APIRouter, HTTPException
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
def list_conversations():
    try:
        db = get_db()
        cursor = db.conversations.find({}, {"title": 1, "updatedAt": 1, "createdAt": 1}).sort("updatedAt", -1).limit(20)
        conversations = [format_conversation_summary(doc) for doc in cursor]
        return {"success": True, "conversations": conversations}
    except Exception as e:
        return {"success": False, "conversations": [], "message": str(e)}


@router.get("/{conv_id}")
def get_conversation(conv_id: str):
    try:
        db = get_db()
        doc = db.conversations.find_one({"_id": ObjectId(conv_id)})
        if not doc:
            raise HTTPException(status_code=404, detail="Conversation not found")
        return {"success": True, "conversation": format_conversation_full(doc, db)}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


def _load_and_heal_files(db, file_ids):
    files = []
    if file_ids:
        valid_ids = [ObjectId(fid) for fid in file_ids if ObjectId.is_valid(fid)]
        if valid_ids:
            files = list(db.files.find({"_id": {"$in": valid_ids}}))
    else:
        files = list(db.files.find({}).sort("createdAt", -1).limit(5))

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
                        {"_id": f["_id"]},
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


def _classify_prompt_mode(prompt: str) -> dict:
    p = prompt.lower().strip()

    wants_visuals = bool(re.search(
        r"\b(visuali[sz]ations?|visuals?|charts?|graphs?|plots?|heatmap|histogram|dashboard|eda|exploratory)\b", p
    ))
    wants_ml = bool(re.search(
        r"\b(train|model|machine learning|ml|automl|random forest|regression|classif|feature importance|accuracy|r2|rmse)\b", p
    ))
    wants_pdf = bool(re.search(
        r"\b(pdf|downloadable|document|export|full report|executive report|detailed report|comprehensive report|generate report|generate a report)\b", p
    ))
    is_summary = bool(re.search(
        r"\b(summari[sz]e|summary|overview|tl;?dr|brief|highlights|key takeaways|gist)\b", p
    ))

    if wants_visuals or wants_ml or wants_pdf:
        return {
            "mode": "visual_report",
            "include_visuals": True,
            "run_automl": True,
            "generate_pdf": True,
        }

    if is_summary:
        return {
            "mode": "summary_only",
            "include_visuals": False,
            "run_automl": False,
            "generate_pdf": False,
        }

    return {
        "mode": "quick_qa",
        "include_visuals": False,
        "run_automl": False,
        "generate_pdf": False,
    }


def _apply_rag_context_to_files(files: List[dict], chunks: List[dict]) -> List[dict]:
    """
    Replaces bulky full-text payloads on non-tabular files with retrieved RAG excerpts
    tagged by page/cell so run_document_agent stays grounded and fast.
    """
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

    # Also include files discovered across the wider library that weren't in the initial top-5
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
async def stream_chat_with_agent(req: ChatRequest):
    prompt = req.prompt.strip()
    if not prompt:
        raise HTTPException(status_code=400, detail="Prompt is required.")

    def sse_event(payload: dict) -> str:
        return f"data: {json.dumps(payload, default=str)}\n\n"

    async def event_generator():
        workflow_start = time.perf_counter()
        completed_steps = []
        current_step = {"stepId": "init", "label": "Initializing task", "start": workflow_start}

        try:
            db = get_db()
            intent_cfg = _classify_prompt_mode(prompt)

            # --- STEP 1: Context, Memory & Document Extraction ---
            t0 = time.perf_counter()
            current_step = {
                "stepId": "extract",
                "label": "Loading conversation memory & extracting source files",
                "start": t0,
            }
            yield sse_event({
                "type": "step_start",
                "stepId": current_step["stepId"],
                "label": current_step["label"],
                "elapsed": round(time.perf_counter() - workflow_start, 2),
            })

            conv_doc = None
            if req.conversationId:
                try:
                    conv_doc = db.conversations.find_one({"_id": ObjectId(req.conversationId)})
                except Exception:
                    conv_doc = None

            if not conv_doc:
                conv_doc = {
                    "title": prompt[:60],
                    "messages": [],
                    "createdAt": datetime.utcnow(),
                    "updatedAt": datetime.utcnow(),
                }
                res = db.conversations.insert_one(conv_doc)
                conv_doc["_id"] = res.inserted_id

            conv_id_str = str(conv_doc["_id"])
            files = await asyncio.to_thread(_load_and_heal_files, db, req.fileIds)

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
                "label": f"Loaded memory & extracted {len(files)} file(s)",
                "duration": step1_dur,
                "status": "done",
            }
            completed_steps.append(step1_info)
            yield sse_event({
                "type": "step_done",
                **step1_info,
                "elapsed": round(time.perf_counter() - workflow_start, 2),
            })

            # --- STEP 1.5: Hybrid RAG Retrieval (for long docs or full-library search) ---
            non_tabular_chars = sum(
                len(f.get("extractedText") or "")
                for f in files
                if (f.get("extension") or f.get("originalName", "").split(".")[-1]).lower() not in TABULAR_EXTS
            )
            has_non_tabular_in_db = db.files.count_documents(
                {"extension": {"$nin": list(TABULAR_EXTS)}}
            ) > 0

            should_run_rag = (
                intent_cfg["mode"] != "summary_only"
                and has_non_tabular_in_db
                and (not req.fileIds or non_tabular_chars > 10000)
            )

            agent_files = files
            rag_citations = []

            if should_run_rag:
                t_rag = time.perf_counter()
                current_step = {
                    "stepId": "rag",
                    "label": "Searching indexed document chunks via hybrid RAG",
                    "start": t_rag,
                }
                yield sse_event({
                    "type": "step_start",
                    "stepId": current_step["stepId"],
                    "label": current_step["label"],
                    "elapsed": round(time.perf_counter() - workflow_start, 2),
                })

                rag_res = await asyncio.to_thread(
                    retrieve_relevant_chunks,
                    db,
                    prompt,
                    req.fileIds if req.fileIds else None,
                    8,
                    4,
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
                        f"Retrieved {len(retrieved_chunks)} passage(s) from "
                        f"{rag_res.get('totalSearched', 0)} chunks across {rag_res.get('uniqueFiles', 0)} file(s)"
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
                    "label": "Cleaning data, running EDA & training AutoML models",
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
                        f"Cleaned data, completed EDA & trained {ml_context['bestModel']} "
                        f"(target: {ml_context['targetColumn']})"
                    )
                else:
                    ml_label = "Completed data cleaning & exploratory data analysis (EDA)"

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
            step3_start_label = (
                "Generating concise summary from document data"
                if intent_cfg["mode"] == "summary_only"
                else "Synthesizing insights, visualizations & executive report"
                if intent_cfg["include_visuals"]
                else "Analyzing retrieved passages & formulating answer"
            )
            current_step = {
                "stepId": "agent",
                "label": step3_start_label,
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
            )

            step2_dur = round(time.perf_counter() - t1, 2)
            models_tag = ", ".join(agent_output.get("modelsUsed", [])) or "LLM"
            step2_info = {
                "stepId": "agent",
                "label": (
                    f"Generated document summary ({models_tag})"
                    if intent_cfg["mode"] == "summary_only"
                    else f"Synthesized grounded answer & citations ({models_tag})"
                ),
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
                    "label": f"Rendering {len(raw_charts)} domain visualization(s)",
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

            # --- STEP 5: PDF Report Generation ---
            generated_pdf = None
            if intent_cfg["generate_pdf"]:
                t3 = time.perf_counter()
                current_step = {
                    "stepId": "pdf",
                    "label": "Compiling downloadable executive PDF report",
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
                    title=agent_output.get("goal") or "Data Analysis & ML Report",
                    markdown_text=agent_output["response"],
                    enriched_charts=all_enriched_charts,
                    citations=merged_citations,
                    db=db,
                )

                step4_dur = round(time.perf_counter() - t3, 2)
                step4_info = {
                    "stepId": "pdf",
                    "label": f"Built downloadable PDF ({generated_pdf['fileName']})",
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
                {"_id": conv_doc["_id"]},
                {"$set": {"messages": conv_doc["messages"], "updatedAt": now}},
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