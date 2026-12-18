"""Inference engine allowing updated scripts, notebooks, and UIs to work on trained models."""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from PIL import Image
import torch
from torchvision import transforms

from .dataset import IMAGE_EXTENSIONS, format_label_name
from .model import LoadedModelBundle, find_latest_checkpoint, get_device, load_checkpoint


def _parse_crop_and_disease(raw_class: str) -> Tuple[str, str, bool]:
    """Parse PlantVillage / Kaggle label strings into (crop, disease, is_healthy)."""
    is_healthy = "healthy" in raw_class.lower()
    if "___" in raw_class:
        crop_part, dis_part = raw_class.split("___", 1)
    elif "__" in raw_class:
        crop_part, dis_part = raw_class.split("__", 1)
    else:
        parts = raw_class.split("_", 1)
        crop_part = parts[0]
        dis_part = parts[1] if len(parts) > 1 else raw_class

    crop_name = crop_part.replace("_", " ").strip().title()
    disease_name = format_label_name(raw_class)
    if is_healthy:
        disease_name = f"Healthy {crop_name} Leaf"
    return crop_name, disease_name, is_healthy


class CropDiseasePredictor:
    """Reusable inference wrapper over any trained checkpoint in models/."""

    def __init__(
        self,
        checkpoint_path: Optional[str | Path] = None,
        device: Optional[torch.device] = None,
    ) -> None:
        ckpt = Path(checkpoint_path) if checkpoint_path else find_latest_checkpoint()
        if ckpt is None:
            raise FileNotFoundError(
                "No trained model checkpoint (.pt) found under models/. "
                "Train a model first using src/train.py or one of the notebooks."
            )
        self.device = device or get_device(prefer_gpu=True)
        self.bundle: LoadedModelBundle = load_checkpoint(ckpt, device=self.device)
        resize_dim = int(round(self.bundle.img_size * 1.14))
        self.eval_tf = transforms.Compose(
            [
                transforms.Resize(resize_dim),
                transforms.CenterCrop(self.bundle.img_size),
                transforms.ToTensor(),
                transforms.Normalize(mean=self.bundle.mean, std=self.bundle.std),
            ]
        )

    def _preprocess_pil(self, image: Image.Image, tta: bool = False) -> torch.Tensor:
        rgb = image.convert("RGB")
        if not tta:
            return self.eval_tf(rgb).unsqueeze(0)
        # Lightweight 3-view Test-Time Augmentation (orig, h-flip, v-flip)
        views = [
            rgb,
            rgb.transpose(Image.Transpose.FLIP_LEFT_RIGHT),
            rgb.transpose(Image.Transpose.FLIP_TOP_BOTTOM),
        ]
        return torch.stack([self.eval_tf(v) for v in views], dim=0)

    def predict_pil(self, image: Image.Image, top_k: int = 3, tta: bool = True) -> Dict[str, Any]:
        """Predict top-k crop disease classes from an in-memory PIL image."""
        t0 = time.perf_counter()
        batch = self._preprocess_pil(image, tta=tta).to(self.device)
        with torch.no_grad():
            logits = self.bundle.model(batch)
            probs = torch.softmax(logits, dim=1).mean(dim=0)

        k = min(max(1, top_k), len(self.bundle.class_names))
        top_probs, top_indices = torch.topk(probs, k=k)
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)

        top_predictions: List[Dict[str, Any]] = []
        for prob, idx in zip(top_probs.tolist(), top_indices.tolist()):
            raw_cls = self.bundle.class_names[idx]
            crop, disease, healthy = _parse_crop_and_disease(raw_cls)
            top_predictions.append(
                {
                    "raw_class": raw_cls,
                    "display_label": format_label_name(raw_cls),
                    "crop_name": crop,
                    "disease_name": disease,
                    "is_healthy": healthy,
                    "confidence": round(float(prob), 6),
                    "confidence_pct": round(float(prob) * 100.0, 2),
                }
            )

        best = top_predictions[0]
        return {
            "checkpoint": str(self.bundle.checkpoint_path),
            "arch": self.bundle.arch,
            "device": str(self.device),
            "latency_ms": elapsed_ms,
            "predicted_class": best["raw_class"],
            "display_label": best["display_label"],
            "crop_name": best["crop_name"],
            "disease_name": best["disease_name"],
            "is_healthy": best["is_healthy"],
            "confidence_pct": best["confidence_pct"],
            "top_k": top_predictions,
        }

    def predict_image(self, image_path: str | Path, top_k: int = 3, tta: bool = True) -> Dict[str, Any]:
        """Load an image file from disk and return predictions."""
        path = Path(image_path)
        if not path.exists():
            raise FileNotFoundError(f"Image not found: {path}")
        with Image.open(path) as img:
            result = self.predict_pil(img, top_k=top_k, tta=tta)
        result["image_path"] = str(path)
        return result

    def predict_folder(self, folder_path: str | Path, top_k: int = 3, tta: bool = True) -> List[Dict[str, Any]]:
        """Run predictions over all images in a folder."""
        folder = Path(folder_path)
        if not folder.is_dir():
            raise NotADirectoryError(f"Not a directory: {folder}")
        files = sorted(
            [p for p in folder.rglob("*") if p.is_file() and p.suffix.lower() in IMAGE_EXTENSIONS],
            key=lambda p: str(p),
        )
        return [self.predict_image(p, top_k=top_k, tta=tta) for p in files]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Predict crop disease using a trained checkpoint.")
    parser.add_argument("target", type=str, help="Path to leaf image file or folder of images")
    parser.add_argument("--checkpoint", type=str, default=None, help="Path to trained .pt checkpoint")
    parser.add_argument("--top-k", type=int, default=3)
    parser.add_argument("--no-tta", action="store_true", help="Disable test-time augmentation")
    parser.add_argument("--json", action="store_true", help="Output raw JSON")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    predictor = CropDiseasePredictor(checkpoint_path=args.checkpoint)
    target_path = Path(args.target)
    tta = not args.no_tta

    if target_path.is_dir():
        results = predictor.predict_folder(target_path, top_k=args.top_k, tta=tta)
        if args.json:
            print(json.dumps(results, indent=2))
            return
        for res in results:
            print(
                f"{Path(res['image_path']).name}: {res['display_label']} "
                f"({res['confidence_pct']:.2f}%, {res['latency_ms']} ms)"
            )
    else:
        res = predictor.predict_image(target_path, top_k=args.top_k, tta=tta)
        if args.json:
            print(json.dumps(res, indent=2))
            return
        print(f"Checkpoint: {res['checkpoint']} ({res['arch']} on {res['device']})")
        print(f"Prediction: {res['display_label']} ({res['confidence_pct']:.2f}%) [{res['latency_ms']} ms]")
        print("Top candidates:")
        for item in res["top_k"]:
            print(f"  - {item['display_label']}: {item['confidence_pct']:.2f}%")


if __name__ == "__main__":
    main()
