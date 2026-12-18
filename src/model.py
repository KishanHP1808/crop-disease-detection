"""Model factory, transfer learning / fine-tuning helpers, and portable checkpoint management."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import torch
import torch.nn as nn
from torchvision import models

from . import DEFAULT_MODELS_DIR
from .dataset import IMAGENET_MEAN, IMAGENET_STD

SUPPORTED_ARCHS = ("densenet121", "efficientnet_b0", "convnext_tiny", "resnet50")


@dataclass
class LoadedModelBundle:
    """Loaded trained PyTorch model paired with metadata needed for inference/fine-tuning."""

    model: nn.Module
    arch: str
    class_names: List[str]
    img_size: int
    mean: List[float]
    std: List[float]
    checkpoint_path: Path
    metrics: Dict[str, Any]
    raw_checkpoint: Dict[str, Any]


def get_device(prefer_gpu: bool = True) -> torch.device:
    """Select CUDA GPU if available and requested, otherwise CPU."""
    if prefer_gpu and torch.cuda.is_available():
        return torch.device("cuda")
    return torch.device("cpu")


def build_model(
    arch: str,
    num_classes: int,
    pretrained: bool = True,
    dropout: float = 0.35,
) -> nn.Module:
    """
    Create an image classification model with a regularized classification head.

    Replaces fragile custom RGB Conv adapters from the original notebooks with
    native RGB transfer learning heads.
    """
    arch_norm = arch.lower().strip()
    if arch_norm not in SUPPORTED_ARCHS:
        raise ValueError(f"Unsupported architecture '{arch}'. Choose from {SUPPORTED_ARCHS}.")

    if arch_norm == "densenet121":
        weights = models.DenseNet121_Weights.DEFAULT if pretrained else None
        net = models.densenet121(weights=weights)
        in_features = net.classifier.in_features
        net.classifier = nn.Sequential(
            nn.Dropout(p=dropout),
            nn.Linear(in_features, 256),
            nn.ReLU(inplace=True),
            nn.BatchNorm1d(256),
            nn.Dropout(p=dropout),
            nn.Linear(256, num_classes),
        )
        return net

    if arch_norm == "efficientnet_b0":
        weights = models.EfficientNet_B0_Weights.DEFAULT if pretrained else None
        net = models.efficientnet_b0(weights=weights)
        in_features = net.classifier[1].in_features
        net.classifier = nn.Sequential(
            nn.Dropout(p=dropout),
            nn.Linear(in_features, num_classes),
        )
        return net

    if arch_norm == "convnext_tiny":
        weights = models.ConvNeXt_Tiny_Weights.DEFAULT if pretrained else None
        net = models.convnext_tiny(weights=weights)
        in_features = net.classifier[2].in_features
        net.classifier[2] = nn.Sequential(
            nn.Dropout(p=dropout),
            nn.Linear(in_features, num_classes),
        )
        return net

    # resnet50
    weights = models.ResNet50_Weights.DEFAULT if pretrained else None
    net = models.resnet50(weights=weights)
    in_features = net.fc.in_features
    net.fc = nn.Sequential(
        nn.Dropout(p=dropout),
        nn.Linear(in_features, num_classes),
    )
    return net


def get_classifier_attr(arch: str) -> str:
    """Return top-level classifier attribute name for the given architecture."""
    return "fc" if arch.lower().strip() == "resnet50" else "classifier"


def freeze_backbone(model: nn.Module, arch: str) -> None:
    """Freeze feature extractor layers so only the classification head trains."""
    head_name = get_classifier_attr(arch)
    for name, param in model.named_parameters():
        param.requires_grad = name.startswith(f"{head_name}.")


def unfreeze_backbone(model: nn.Module, arch: str, unfreeze_ratio: float = 1.0) -> None:
    """
    Unfreeze all parameters or the top fraction of layers for Stage 2 fine-tuning.
    """
    if unfreeze_ratio >= 0.999:
        for param in model.parameters():
            param.requires_grad = True
        return

    head_name = get_classifier_attr(arch)
    all_params = list(model.named_parameters())
    backbone_params = [(n, p) for n, p in all_params if not n.startswith(f"{head_name}.")]
    cutoff = int(len(backbone_params) * (1.0 - max(0.0, min(1.0, unfreeze_ratio))))

    for idx, (_, param) in enumerate(backbone_params):
        param.requires_grad = idx >= cutoff
    for name, param in all_params:
        if name.startswith(f"{head_name}."):
            param.requires_grad = True


def count_parameters(model: nn.Module) -> Tuple[int, int]:
    """Return (total_params, trainable_params)."""
    total = sum(p.numel() for p in model.parameters())
    trainable = sum(p.numel() for p in model.parameters() if p.requires_grad)
    return total, trainable


def save_checkpoint(
    output_dir: Path,
    filename: str,
    model: nn.Module,
    arch: str,
    class_names: Sequence[str],
    img_size: int,
    epoch: int,
    metrics: Dict[str, Any],
    optimizer_state: Optional[Dict[str, Any]] = None,
    extra_meta: Optional[Dict[str, Any]] = None,
) -> Path:
    """Save model checkpoint and portable JSON config so updated scripts/notebooks can reuse it."""
    output_dir.mkdir(parents=True, exist_ok=True)
    ckpt_path = output_dir / filename
    class_list = list(class_names)

    payload = {
        "arch": arch,
        "num_classes": len(class_list),
        "class_names": class_list,
        "img_size": int(img_size),
        "mean": list(IMAGENET_MEAN),
        "std": list(IMAGENET_STD),
        "epoch": int(epoch),
        "metrics": metrics,
        "saved_at": datetime.now(timezone.utc).isoformat(),
        "state_dict": model.state_dict(),
    }
    if optimizer_state is not None:
        payload["optimizer_state_dict"] = optimizer_state
    if extra_meta:
        payload["extra_meta"] = extra_meta

    torch.save(payload, ckpt_path)

    if filename == "best_model.pt":
        config_payload = {
            "arch": arch,
            "num_classes": len(class_list),
            "class_names": class_list,
            "img_size": int(img_size),
            "mean": list(IMAGENET_MEAN),
            "std": list(IMAGENET_STD),
            "best_epoch": int(epoch),
            "metrics": metrics,
            "saved_at": payload["saved_at"],
            "checkpoint_file": filename,
        }
        if extra_meta:
            config_payload["extra_meta"] = extra_meta
        (output_dir / "model_config.json").write_text(
            json.dumps(config_payload, indent=2), encoding="utf-8"
        )

    return ckpt_path


def find_latest_checkpoint(models_dir: Path = DEFAULT_MODELS_DIR) -> Optional[Path]:
    """Find the most recently modified trained .pt checkpoint under models/."""
    if not models_dir.exists():
        return None
    candidates = list(models_dir.rglob("best_model.pt"))
    if not candidates:
        candidates = list(models_dir.rglob("*.pt"))
    if not candidates:
        return None
    return max(candidates, key=lambda p: p.stat().st_mtime)


def list_trained_models(models_dir: Path = DEFAULT_MODELS_DIR) -> List[Dict[str, Any]]:
    """Return metadata summaries for all trained model runs found under models/."""
    if not models_dir.exists():
        return []
    runs: List[Dict[str, Any]] = []
    for ckpt in sorted(models_dir.rglob("best_model.pt"), key=lambda p: p.stat().st_mtime, reverse=True):
        cfg_path = ckpt.parent / "model_config.json"
        info: Dict[str, Any] = {
            "run_name": ckpt.parent.name,
            "checkpoint_path": str(ckpt),
            "size_mb": round(ckpt.stat().st_size / (1024 * 1024), 2),
        }
        if cfg_path.exists():
            try:
                info.update(json.loads(cfg_path.read_text(encoding="utf-8")))
            except Exception:
                pass
        runs.append(info)
    return runs


def load_checkpoint(
    checkpoint_path: str | Path,
    device: Optional[torch.device] = None,
) -> LoadedModelBundle:
    """Load a trained PyTorch checkpoint bundle for inference or evaluation."""
    ckpt_path = Path(checkpoint_path)
    if not ckpt_path.exists():
        raise FileNotFoundError(f"Checkpoint not found: {ckpt_path}")

    target_device = device or get_device()
    payload = torch.load(ckpt_path, map_location=target_device, weights_only=False)
    arch = payload["arch"]
    class_names = list(payload["class_names"])
    img_size = int(payload.get("img_size", 224))
    mean = list(payload.get("mean", IMAGENET_MEAN))
    std = list(payload.get("std", IMAGENET_STD))

    model = build_model(arch=arch, num_classes=len(class_names), pretrained=False)
    model.load_state_dict(payload["state_dict"])
    model.to(target_device)
    model.eval()

    return LoadedModelBundle(
        model=model,
        arch=arch,
        class_names=class_names,
        img_size=img_size,
        mean=mean,
        std=std,
        checkpoint_path=ckpt_path,
        metrics=dict(payload.get("metrics", {})),
        raw_checkpoint=payload,
    )


def build_or_adapt_from_trained(
    target_arch: str,
    target_classes: Sequence[str],
    resume_checkpoint: Optional[str | Path] = None,
    pretrained: bool = True,
    dropout: float = 0.35,
    device: Optional[torch.device] = None,
) -> Tuple[nn.Module, str]:
    """
    Create a model or initialize/resume from an existing trained checkpoint.

    Supports:
    - Exact class match: loads full trained model weights (backbone + head).
    - Updated class list (e.g. adding new crops/diseases to an already-trained model):
      transfers backbone weights and aligns weights for any shared class names.
    """
    if resume_checkpoint is None:
        model = build_model(target_arch, num_classes=len(target_classes), pretrained=pretrained, dropout=dropout)
        return model.to(device or get_device()), "fresh_pretrained" if pretrained else "fresh_random"

    ckpt_path = Path(resume_checkpoint)
    if not ckpt_path.exists():
        raise FileNotFoundError(f"Resume checkpoint not found: {ckpt_path}")

    target_device = device or get_device()
    payload = torch.load(ckpt_path, map_location=target_device, weights_only=False)
    ckpt_arch = payload["arch"]
    ckpt_classes = list(payload["class_names"])
    target_class_list = list(target_classes)

    if ckpt_arch != target_arch:
        raise ValueError(
            f"Architecture mismatch: checkpoint uses '{ckpt_arch}', requested '{target_arch}'. "
            f"Pass --arch {ckpt_arch} to fine-tune from this checkpoint."
        )

    model = build_model(ckpt_arch, num_classes=len(target_class_list), pretrained=False, dropout=dropout)

    if ckpt_classes == target_class_list:
        model.load_state_dict(payload["state_dict"])
        return model.to(target_device), "resumed_exact"

    # Adapt backbone + intermediate head layers + matching final-layer class weights
    head_prefix = f"{get_classifier_attr(ckpt_arch)}."
    src_state = payload["state_dict"]
    dst_state = model.state_dict()
    final_weight_key = next(
        (k for k in reversed(list(dst_state.keys())) if k.startswith(head_prefix) and k.endswith(".weight")),
        None,
    )
    final_bias_key = next(
        (k for k in reversed(list(dst_state.keys())) if k.startswith(head_prefix) and k.endswith(".bias")),
        None,
    )
    final_keys = {k for k in (final_weight_key, final_bias_key) if k is not None}

    copied = 0
    for key, val in src_state.items():
        if key not in final_keys and key in dst_state and dst_state[key].shape == val.shape:
            dst_state[key] = val.clone()
            copied += 1

    old_idx_map = {name: i for i, name in enumerate(ckpt_classes)}
    if final_weight_key and final_weight_key in src_state:
        sw = src_state[final_weight_key]
        dw = dst_state[final_weight_key]
        if sw.ndim == 2 and dw.ndim == 2 and sw.shape[1] == dw.shape[1]:
            for new_i, cls_name in enumerate(target_class_list):
                if cls_name in old_idx_map:
                    dw[new_i] = sw[old_idx_map[cls_name]]
            if final_bias_key and final_bias_key in src_state:
                sb = src_state[final_bias_key]
                db = dst_state[final_bias_key]
                for new_i, cls_name in enumerate(target_class_list):
                    if cls_name in old_idx_map:
                        db[new_i] = sb[old_idx_map[cls_name]]

    model.load_state_dict(dst_state)
    return model.to(target_device), f"adapted_backbone_and_shared_classes({copied}_tensors)"
