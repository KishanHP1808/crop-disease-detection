"""Optional integration helper formatting trained model predictions for external apps."""

from __future__ import annotations

from pathlib import Path
from typing import Any, BinaryIO, Dict, Optional

from PIL import Image

from .predict import CropDiseasePredictor


def predict_structured_diagnosis(
    image_path_or_file: str | Path | BinaryIO,
    checkpoint_path: Optional[str | Path] = None,
) -> Dict[str, Any]:
    """
    Run trained-model inference and return a structured diagnosis dictionary
    compatible with web dashboards or external REST APIs without modifying them.
    """
    predictor = CropDiseasePredictor(checkpoint_path=checkpoint_path)

    if hasattr(image_path_or_file, "read"):
        with Image.open(image_path_or_file) as img:
            raw = predictor.predict_pil(img, top_k=3, tta=True)
    else:
        raw = predictor.predict_image(image_path_or_file, top_k=3, tta=True)

    confidence = raw["confidence_pct"]
    if raw["is_healthy"]:
        severity = "HEALTHY"
    elif confidence >= 85.0:
        severity = "HIGH"
    elif confidence >= 65.0:
        severity = "MEDIUM"
    else:
        severity = "LOW"

    return {
        "crop_name": raw["crop_name"],
        "disease_name": raw["disease_name"],
        "predicted_label": raw["predicted_class"],
        "confidence_score": confidence,
        "severity": severity,
        "is_healthy": raw["is_healthy"],
        "top_predictions": raw["top_k"],
        "model_arch": raw["arch"],
        "checkpoint": raw["checkpoint"],
        "latency_ms": raw["latency_ms"],
    }
