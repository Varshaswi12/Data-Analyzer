import io
import os
import re
import json
import base64
from datetime import datetime
from typing import Dict, Any, List, Optional, Tuple

import joblib
import numpy as np
import pandas as pd

MODELS_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "uploads", "models")
os.makedirs(MODELS_DIR, exist_ok=True)

TABULAR_EXTS = {"csv", "tsv", "xlsx", "xls", "parquet", "json"}


def _fig_to_chart_dict(fig, chart_id: str, title: str, chart_type: str = "bar") -> Dict[str, Any]:
    import matplotlib.pyplot as plt

    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=150, bbox_inches="tight")
    plt.close(fig)
    buf.seek(0)
    png_bytes = buf.read()
    b64 = base64.b64encode(png_bytes).decode("ascii")
    return {
        "id": chart_id,
        "type": chart_type,
        "title": title,
        "imageBase64": f"data:image/png;base64,{b64}",
        "_pngBytes": png_bytes,
    }


def _load_dataframe_from_file_doc(file_doc: Dict[str, Any], db: Any) -> Optional[Tuple[pd.DataFrame, str]]:
    ext = (file_doc.get("extension") or file_doc.get("originalName", "").split(".")[-1]).lower()
    if ext not in TABULAR_EXTS:
        return None

    full_doc = db.files.find_one({"_id": file_doc["_id"]}) or file_doc
    raw_bytes = bytes(full_doc["data"]) if full_doc.get("data") else None
    if not raw_bytes and full_doc.get("filePath") and os.path.exists(full_doc["filePath"]):
        with open(full_doc["filePath"], "rb") as f:
            raw_bytes = f.read()

    if not raw_bytes:
        return None

    bio = io.BytesIO(raw_bytes)
    name = full_doc.get("originalName", "dataset")

    try:
        if ext in ("csv", "tsv"):
            sep = "\t" if ext == "tsv" else ","
            try:
                df = pd.read_csv(bio, sep=sep)
            except UnicodeDecodeError:
                bio.seek(0)
                df = pd.read_csv(bio, sep=sep, encoding="latin-1")
        elif ext in ("xlsx", "xls"):
            excel = pd.ExcelFile(bio)
            best_df = None
            for sheet in excel.sheet_names:
                candidate = pd.read_excel(excel, sheet_name=sheet)
                if best_df is None or len(candidate) > len(best_df):
                    best_df = candidate
            df = best_df
        elif ext == "parquet":
            df = pd.read_parquet(bio)
        elif ext == "json":
            df = pd.read_json(bio)
        else:
            return None

        if df is not None and not df.empty:
            return df, name
    except Exception as ex:
        print(f"[ML Loader Warning] Failed loading {name}: {ex}")
    return None


def _smart_clean_dataframe(raw_df: pd.DataFrame) -> Tuple[pd.DataFrame, List[str]]:
    logs: List[str] = []
    df = raw_df.copy()
    orig_shape = df.shape

    df.dropna(how="all", inplace=True)
    df.dropna(axis=1, how="all", inplace=True)

    unnamed_ratio = sum(str(c).startswith("Unnamed:") for c in df.columns) / max(len(df.columns), 1)
    if unnamed_ratio > 0.4 and len(df) > 2:
        for idx in range(min(5, len(df))):
            row_vals = df.iloc[idx].tolist()
            non_null = [str(v).strip() for v in row_vals if pd.notna(v) and str(v).strip() != ""]
            if len(non_null) >= max(3, int(len(df.columns) * 0.5)):
                new_cols = [
                    str(v).strip() if pd.notna(v) and str(v).strip() else f"Column_{i+1}"
                    for i, v in enumerate(row_vals)
                ]
                df = df.iloc[idx + 1 :].copy()
                df.columns = new_cols
                logs.append(f"Detected banner title rows and promoted row {idx + 1} as clean column headers.")
                break

    df.columns = [re.sub(r"\s+", " ", str(c)).strip() for c in df.columns]

    df.replace(to_replace=r"^\s*(-|--|n/?a|nil|null|none|\?)\s*$", value=np.nan, regex=True, inplace=True)
    df.dropna(axis=1, how="all", inplace=True)

    first_col = df.columns[0]
    total_mask = df[first_col].astype(str).str.strip().str.lower().isin(["total", "grand total", "sub total", "overall"])
    if total_mask.any():
        removed_count = int(total_mask.sum())
        df = df[~total_mask].copy()
        logs.append(f"Removed {removed_count} summary/total row(s) to prevent target leakage.")

    converted_cols = []
    for col in df.columns:
        if df[col].dtype == object:
            cleaned_series = df[col].astype(str).str.replace(",", "", regex=False).str.replace("%", "", regex=False).str.strip()
            numeric_try = pd.to_numeric(cleaned_series, errors="coerce")
            if numeric_try.notna().sum() >= max(2, int(len(df) * 0.6)):
                df[col] = numeric_try
                converted_cols.append(col)
    if converted_cols:
        logs.append(f"Parsed and standardized numeric formatting for {len(converted_cols)} column(s): {', '.join(converted_cols[:6])}.")

    dup_count = int(df.duplicated().sum())
    if dup_count > 0:
        df.drop_duplicates(inplace=True)
        logs.append(f"Removed {dup_count} duplicate row(s).")

    df.reset_index(drop=True, inplace=True)
    logs.insert(0, f"Loaded dataset ({orig_shape[0]} rows × {orig_shape[1]} cols) → Cleaned shape: {df.shape[0]} rows × {df.shape[1]} cols.")
    return df, logs


def _select_target_column(df: pd.DataFrame, prompt: str) -> Optional[str]:
    prompt_lower = prompt.lower()

    for col in reversed(list(df.columns)):
        if len(col) >= 3 and col.lower() in prompt_lower:
            if not re.search(r"\b(id|sl\.?\s*no|s\.?\s*no|index)\b", col.lower()):
                return col

    priority_patterns = [
        r"rate|percentage|pct|ratio|score|target|label|outcome|churn|status|class|price|sales|revenue|profit|demand|total|inspected|approved"
    ]
    candidate_cols = [
        c for c in df.columns
        if not re.search(r"^(sl\.?\s*no|s\.?\s*no|id|index|unnamed)", c.lower())
        and df[c].nunique(dropna=True) >= 2
    ]
    for pat in priority_patterns:
        for col in reversed(candidate_cols):
            if re.search(pat, col.lower()):
                return col

    return candidate_cols[-1] if candidate_cols else None


def run_autonomous_ml_pipeline(
    files: List[Dict[str, Any]],
    prompt: str,
    db: Any,
    conversation_id: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    from sklearn.model_selection import train_test_split
    from sklearn.compose import ColumnTransformer
    from sklearn.pipeline import Pipeline
    from sklearn.impute import SimpleImputer
    from sklearn.preprocessing import StandardScaler, OneHotEncoder, LabelEncoder
    from sklearn.ensemble import (
        RandomForestRegressor,
        GradientBoostingRegressor,
        RandomForestClassifier,
        GradientBoostingClassifier,
    )
    from sklearn.linear_model import Ridge, LogisticRegression
    from sklearn.metrics import (
        r2_score,
        mean_absolute_error,
        mean_squared_error,
        accuracy_score,
        f1_score,
    )

    loaded = None
    for f in files:
        loaded = _load_dataframe_from_file_doc(f, db)
        if loaded:
            break

    if not loaded:
        return None

    raw_df, dataset_name = loaded
    df, cleaning_logs = _smart_clean_dataframe(raw_df)

    if df.shape[0] < 4 or df.shape[1] < 2:
        return {
            "datasetName": dataset_name,
            "cleanedShape": list(df.shape),
            "cleaningLogs": cleaning_logs,
            "edaSummary": df.describe(include="all").fillna("").to_dict(),
            "modelTrained": False,
            "reason": "Dataset has fewer than 4 rows after cleaning; generated EDA summary without predictive model training.",
            "mlCharts": [],
        }

    numeric_cols = df.select_dtypes(include=[np.number]).columns.tolist()
    cat_cols = [c for c in df.columns if c not in numeric_cols]
    missing_counts = df.isna().sum()
    missing_cols = {k: int(v) for k, v in missing_counts.items() if v > 0}

    eda_charts: List[Dict[str, Any]] = []

    if len(numeric_cols) >= 3:
        corr = df[numeric_cols[:10]].corr().fillna(0)
        fig, ax = plt.subplots(figsize=(6.4, 4.2), dpi=150)
        im = ax.imshow(corr.values, cmap="coolwarm", vmin=-1, vmax=1)
        ax.set_xticks(range(len(corr.columns)))
        ax.set_yticks(range(len(corr.columns)))
        short_labels = [c[:16] + "…" if len(c) > 16 else c for c in corr.columns]
        ax.set_xticklabels(short_labels, rotation=35, ha="right", fontsize=8)
        ax.set_yticklabels(short_labels, fontsize=8)
        for r_i in range(len(corr.columns)):
            for c_i in range(len(corr.columns)):
                ax.text(
                    c_i, r_i, f"{corr.values[r_i, c_i]:.2f}",
                    ha="center", va="center", fontsize=7,
                    color="white" if abs(corr.values[r_i, c_i]) > 0.55 else "#1e293b",
                )
        fig.colorbar(im, ax=ax, fraction=0.046, pad=0.04)
        ax.set_title(f"EDA Feature Correlation Matrix ({dataset_name})", fontsize=10.5, fontweight="bold", color="#172033", pad=10)
        eda_charts.append(_fig_to_chart_dict(fig, "ml_corr_heatmap", f"Feature Correlation Matrix ({dataset_name})", "heatmap"))

    target_col = _select_target_column(df, prompt)
    if not target_col:
        return {
            "datasetName": dataset_name,
            "cleanedShape": list(df.shape),
            "cleaningLogs": cleaning_logs,
            "numericColumns": numeric_cols,
            "categoricalColumns": cat_cols,
            "missingValues": missing_cols,
            "modelTrained": False,
            "reason": "No suitable target variable found for supervised learning.",
            "mlCharts": eda_charts,
        }

    df_model = df.dropna(subset=[target_col]).copy()
    feature_cols = [
        c for c in df_model.columns
        if c != target_col and not re.search(r"^(sl\.?\s*no|s\.?\s*no|id|index|unnamed)", c.lower())
    ]

    X = df_model[feature_cols]
    y_raw = df_model[target_col]

    is_numeric_target = pd.api.types.is_numeric_dtype(y_raw)
    unique_target_vals = y_raw.nunique(dropna=True)
    task_type = "regression" if (is_numeric_target and unique_target_vals > 6) else "classification"

    if is_numeric_target and len(df_model) < 10:
        task_type = "regression"

    num_features = X.select_dtypes(include=[np.number]).columns.tolist()
    cat_features = [c for c in X.columns if c not in num_features]

    transformers = []
    if num_features:
        transformers.append((
            "num",
            Pipeline([
                ("imputer", SimpleImputer(strategy="median")),
                ("scaler", StandardScaler()),
            ]),
            num_features,
        ))
    if cat_features:
        transformers.append((
            "cat",
            Pipeline([
                ("imputer", SimpleImputer(strategy="most_frequent")),
                ("encoder", OneHotEncoder(handle_unknown="ignore", sparse_output=False)),
            ]),
            cat_features,
        ))

    preprocessor = ColumnTransformer(transformers=transformers, remainder="drop")

    label_encoder = None
    if task_type == "classification":
        label_encoder = LabelEncoder()
        y = label_encoder.fit_transform(y_raw.astype(str))
    else:
        y = y_raw.astype(float).values

    use_holdout = len(df_model) >= 12
    if use_holdout:
        stratify_arg = y if (task_type == "classification" and pd.Series(y).value_counts().min() >= 2) else None
        X_train, X_test, y_train, y_test = train_test_split(
            X, y, test_size=0.25, random_state=42, stratify=stratify_arg
        )
    else:
        X_train, X_test, y_train, y_test = X, X, y, y

    if task_type == "regression":
        candidates = {
            "Random Forest Regressor": RandomForestRegressor(n_estimators=120, random_state=42),
            "Gradient Boosting Regressor": GradientBoostingRegressor(n_estimators=100, random_state=42),
            "Ridge Linear Regression": Ridge(alpha=1.0),
        }
    else:
        candidates = {
            "Random Forest Classifier": RandomForestClassifier(n_estimators=120, random_state=42),
            "Gradient Boosting Classifier": GradientBoostingClassifier(n_estimators=100, random_state=42),
            "Logistic Regression": LogisticRegression(max_iter=500),
        }

    leaderboard: List[Dict[str, Any]] = []
    best_model_name = None
    best_pipeline = None
    best_primary_score = -1e9

    for model_name, estimator in candidates.items():
        pipe = Pipeline([
            ("preprocessor", preprocessor),
            ("model", estimator),
        ])
        pipe.fit(X_train, y_train)
        preds = pipe.predict(X_test)

        if task_type == "regression":
            r2 = float(r2_score(y_test, preds)) if len(y_test) >= 2 else 0.0
            mae = float(mean_absolute_error(y_test, preds))
            rmse = float(np.sqrt(mean_squared_error(y_test, preds)))
            leaderboard.append({
                "model": model_name,
                "r2_score": round(r2, 4),
                "mae": round(mae, 4),
                "rmse": round(rmse, 4),
            })
            rank_score = r2 - (mae * 1e-4)
            if rank_score > best_primary_score:
                best_primary_score = rank_score
                best_model_name = model_name
                best_pipeline = pipe
        else:
            acc = float(accuracy_score(y_test, preds))
            f1 = float(f1_score(y_test, preds, average="weighted", zero_division=0))
            leaderboard.append({
                "model": model_name,
                "accuracy": round(acc, 4),
                "f1_weighted": round(f1, 4),
            })
            rank_score = acc + (f1 * 1e-3)
            if rank_score > best_primary_score:
                best_primary_score = rank_score
                best_model_name = model_name
                best_pipeline = pipe

    best_pipeline.fit(X, y)

    feature_importances: List[Dict[str, Any]] = []
    try:
        fitted_pre = best_pipeline.named_steps["preprocessor"]
        fitted_est = best_pipeline.named_steps["model"]
        out_names = list(fitted_pre.get_feature_names_out())
        clean_names = [re.sub(r"^(num__|cat__)", "", n) for n in out_names]

        if hasattr(fitted_est, "feature_importances_"):
            raw_imp = fitted_est.feature_importances_
        elif hasattr(fitted_est, "coef_"):
            coef = fitted_est.coef_
            raw_imp = np.mean(np.abs(coef), axis=0) if coef.ndim > 1 else np.abs(coef)
        else:
            raw_imp = []

        if len(raw_imp) == len(clean_names) and len(raw_imp) > 0:
            total_imp = float(np.sum(raw_imp)) or 1.0
            pairs = sorted(
                zip(clean_names, raw_imp / total_imp),
                key=lambda x: x[1],
                reverse=True,
            )[:8]
            feature_importances = [
                {"feature": fname, "importance_pct": round(float(val) * 100, 2)}
                for fname, val in pairs
            ]

            fig, ax = plt.subplots(figsize=(6.4, 3.6), dpi=150)
            f_labels = [p["feature"][:24] for p in reversed(feature_importances)]
            f_vals = [p["importance_pct"] for p in reversed(feature_importances)]
            bars = ax.barh(f_labels, f_vals, color="#172033", height=0.55)
            ax.set_xlabel("Relative Importance (%)", fontsize=9, color="#334155")
            ax.set_title(f"Top Drivers Predicting '{target_col}' ({best_model_name})", fontsize=10.5, fontweight="bold", color="#172033", pad=10)
            ax.spines["top"].set_visible(False)
            ax.spines["right"].set_visible(False)
            ax.grid(axis="x", linestyle="--", alpha=0.35)
            for bar in bars:
                w = bar.get_width()
                ax.annotate(f"{w:.1f}%", xy=(w, bar.get_y() + bar.get_height() / 2), xytext=(4, 0), textcoords="offset points", va="center", fontsize=8, fontweight="bold")
            eda_charts.append(_fig_to_chart_dict(fig, "ml_feature_importance", f"Top Predictive Drivers for {target_col}", "bar"))
    except Exception as imp_ex:
        print(f"[ML Importance Warning] {imp_ex}")

    if task_type == "regression":
        try:
            full_preds = best_pipeline.predict(X)
            fig, ax = plt.subplots(figsize=(6.4, 3.6), dpi=150)
            row_labels = (
                df_model[df_model.columns[0]].astype(str).tolist()
                if df_model.columns[0] != target_col
                else [f"Row {i+1}" for i in range(len(df_model))]
            )
            if len(row_labels) <= 15:
                x_idx = np.arange(len(row_labels))
                ax.bar(x_idx - 0.18, y, width=0.35, label="Actual", color="#172033")
                ax.bar(x_idx + 0.18, full_preds, width=0.35, label="Model Predicted", color="#3b82f6")
                ax.set_xticks(x_idx)
                ax.set_xticklabels([lbl[:14] for lbl in row_labels], rotation=20, ha="right", fontsize=8)
            else:
                ax.scatter(y, full_preds, color="#3b82f6", alpha=0.75, edgecolors="#172033")
                lims = [min(min(y), min(full_preds)), max(max(y), max(full_preds))]
                ax.plot(lims, lims, "r--", linewidth=1, label="Ideal Fit")
                ax.set_xlabel(f"Actual {target_col}", fontsize=8.5)
            ax.set_ylabel(target_col, fontsize=8.5)
            ax.set_title(f"Actual vs. {best_model_name} Predictions ({target_col})", fontsize=10.5, fontweight="bold", color="#172033", pad=10)
            ax.legend(fontsize=8)
            ax.spines["top"].set_visible(False)
            ax.spines["right"].set_visible(False)
            ax.grid(axis="y", linestyle="--", alpha=0.35)
            eda_charts.append(_fig_to_chart_dict(fig, "ml_actual_vs_pred", f"Actual vs. Predicted {target_col}", "bar"))
        except Exception as pred_ex:
            print(f"[ML Pred Chart Warning] {pred_ex}")

    safe_name = re.sub(r"[^a-zA-Z0-9_-]+", "_", dataset_name)[:35]
    ts = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    artifact_filename = f"model_{safe_name}_{ts}.joblib"
    artifact_path = os.path.join(MODELS_DIR, artifact_filename)

    default_inputs = {}
    for col in feature_cols:
        if col in num_features:
            default_inputs[col] = float(df_model[col].median()) if pd.notna(df_model[col].median()) else 0.0
        else:
            mode_val = df_model[col].mode()
            default_inputs[col] = str(mode_val.iloc[0]) if not mode_val.empty else ""

    joblib.dump(
        {
            "pipeline": best_pipeline,
            "label_encoder": label_encoder,
            "task_type": task_type,
            "target_col": target_col,
            "feature_cols": feature_cols,
            "default_inputs": default_inputs,
        },
        artifact_path,
    )

    model_record = {
        "conversationId": conversation_id,
        "datasetName": dataset_name,
        "targetColumn": target_col,
        "taskType": task_type,
        "bestModel": best_model_name,
        "leaderboard": leaderboard,
        "featureImportances": feature_importances,
        "featureColumns": feature_cols,
        "defaultInputs": default_inputs,
        "artifactPath": artifact_path,
        "createdAt": datetime.utcnow(),
    }
    res = db.ml_models.insert_one(model_record)

    numeric_summary = {}
    for col in numeric_cols[:12]:
        s = df[col].dropna()
        if not s.empty:
            numeric_summary[col] = {
                "sum": round(float(s.sum()), 2),
                "mean": round(float(s.mean()), 2),
                "median": round(float(s.median()), 2),
                "min": round(float(s.min()), 2),
                "max": round(float(s.max()), 2),
            }

    return {
        "modelId": str(res.inserted_id),
        "modelTrained": True,
        "datasetName": dataset_name,
        "cleanedShape": [int(df.shape[0]), int(df.shape[1])],
        "cleaningLogs": cleaning_logs,
        "missingValues": missing_cols,
        "numericSummary": numeric_summary,
        "taskType": task_type,
        "targetColumn": target_col,
        "featureColumns": feature_cols,
        "bestModel": best_model_name,
        "evaluationMode": "75/25 Holdout Test Split" if use_holdout else "Full-Dataset Fit (Small Sample)",
        "leaderboard": leaderboard,
        "featureImportances": feature_importances,
        "defaultInputs": default_inputs,
        "mlCharts": eda_charts,
    }


def predict_with_saved_model(
    db: Any,
    conversation_id: Optional[str],
    feature_overrides: Dict[str, Any],
) -> Optional[Dict[str, Any]]:
    query = {"conversationId": conversation_id} if conversation_id else {}
    record = db.ml_models.find_one(query, sort=[("createdAt", -1)])
    if not record:
        record = db.ml_models.find_one({}, sort=[("createdAt", -1)])
    if not record or not os.path.exists(record.get("artifactPath", "")):
        return None

    bundle = joblib.load(record["artifactPath"])
    pipeline = bundle["pipeline"]
    feature_cols = bundle["feature_cols"]
    input_row = dict(bundle["default_inputs"])

    for k, v in (feature_overrides or {}).items():
        for fcol in feature_cols:
            if fcol.lower() == str(k).lower():
                input_row[fcol] = v
                break

    X_infer = pd.DataFrame([input_row], columns=feature_cols)
    raw_pred = pipeline.predict(X_infer)[0]

    if bundle["task_type"] == "classification" and bundle.get("label_encoder") is not None:
        predicted_value = str(bundle["label_encoder"].inverse_transform([int(raw_pred)])[0])
    else:
        predicted_value = round(float(raw_pred), 4)

    return {
        "modelUsed": record["bestModel"],
        "targetColumn": record["targetColumn"],
        "taskType": record["taskType"],
        "inputsUsed": input_row,
        "predictedValue": predicted_value,
    }