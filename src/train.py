"""Two-stage GPU training, fine-tuning, evaluation, and artifact export pipeline."""

from __future__ import annotations

import argparse
import json
import random
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix, f1_score
import torch
import torch.nn as nn
from tqdm import tqdm

from . import DEFAULT_MODELS_DIR
from .dataset import DatasetBundle, create_dataloaders, prepare_dataset_splits
from .model import (
    SUPPORTED_ARCHS,
    build_or_adapt_from_trained,
    count_parameters,
    freeze_backbone,
    get_device,
    save_checkpoint,
    unfreeze_backbone,
)


def set_seed(seed: int = 42) -> None:
    """Set reproducible random seeds across Python, NumPy, and PyTorch."""
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)


@dataclass
class TrainConfig:
    data_dir: Optional[str] = None
    output_dir: str = str(DEFAULT_MODELS_DIR)
    run_name: str = "plant_disease_densenet121"
    arch: str = "densenet121"
    img_size: int = 224
    batch_size: int = 32
    warmup_epochs: int = 3
    finetune_epochs: int = 12
    warmup_lr: float = 1e-3
    finetune_lr: float = 2e-4
    weight_decay: float = 1e-4
    label_smoothing: float = 0.05
    dropout: float = 0.35
    patience: int = 4
    unfreeze_ratio: float = 1.0
    val_size: float = 0.15
    test_size: float = 0.15
    seed: int = 42
    pretrained: bool = True
    use_class_weights: bool = True
    max_class_weight: Optional[float] = None
    resume_checkpoint: Optional[str] = None
    selected_classes: Optional[List[str]] = None
    num_workers: Optional[int] = None
    verify_images: bool = True
    show_progress: bool = True


def _run_epoch(
    model: nn.Module,
    loader: torch.utils.data.DataLoader,
    criterion: nn.Module,
    device: torch.device,
    optimizer: Optional[torch.optim.Optimizer] = None,
    scaler: Optional[torch.amp.GradScaler] = None,
    desc: str = "train",
    show_progress: bool = False,
) -> Tuple[float, float, np.ndarray, np.ndarray, bool]:
    """Run one training or evaluation epoch with optional CUDA mixed precision."""
    is_train = optimizer is not None
    model.train(mode=is_train)

    total_loss = 0.0
    total_samples = 0
    optimizer_stepped = False
    all_preds: List[np.ndarray] = []
    all_targets: List[np.ndarray] = []
    use_amp = device.type == "cuda"

    iterator = tqdm(loader, desc=desc, leave=False) if show_progress else loader

    with torch.set_grad_enabled(is_train):
        for images, targets in iterator:
            images = images.to(device, non_blocking=True)
            targets = targets.to(device, non_blocking=True)

            if is_train:
                optimizer.zero_grad(set_to_none=True)

            with torch.amp.autocast(device_type=device.type, enabled=use_amp):
                logits = model(images)
                loss = criterion(logits, targets)

            if is_train:
                if scaler is not None and use_amp:
                    prev_scale = scaler.get_scale()
                    scaler.scale(loss).backward()
                    scaler.unscale_(optimizer)
                    torch.nn.utils.clip_grad_norm_(model.parameters(), max_norm=2.0)
                    scaler.step(optimizer)
                    scaler.update()
                    if scaler.get_scale() >= prev_scale:
                        optimizer_stepped = True
                else:
                    loss.backward()
                    torch.nn.utils.clip_grad_norm_(model.parameters(), max_norm=2.0)
                    optimizer.step()
                    optimizer_stepped = True

            bs = images.size(0)
            total_loss += float(loss.item()) * bs
            total_samples += bs
            preds = torch.argmax(logits, dim=1)
            all_preds.append(preds.detach().cpu().numpy())
            all_targets.append(targets.detach().cpu().numpy())

    avg_loss = total_loss / max(1, total_samples)
    y_pred = np.concatenate(all_preds) if all_preds else np.array([], dtype=np.int64)
    y_true = np.concatenate(all_targets) if all_targets else np.array([], dtype=np.int64)
    acc = float(accuracy_score(y_true, y_pred)) if len(y_true) > 0 else 0.0
    return avg_loss, acc, y_true, y_pred, optimizer_stepped


def plot_training_curves(history: List[Dict[str, Any]], save_path: Path) -> None:
    """Save clean train/validation accuracy & loss curves."""
    if not history:
        return
    epochs = [h["epoch"] for h in history]
    train_loss = [h["train_loss"] for h in history]
    val_loss = [h["val_loss"] for h in history]
    train_acc = [h["train_acc"] for h in history]
    val_acc = [h["val_acc"] for h in history]

    fig, axes = plt.subplots(1, 2, figsize=(13, 5))
    axes[0].plot(epochs, train_loss, marker="o", label="Train Loss")
    axes[0].plot(epochs, val_loss, marker="s", label="Val Loss")
    axes[0].set_title("Training vs Validation Loss")
    axes[0].set_xlabel("Epoch")
    axes[0].set_ylabel("Loss")
    axes[0].grid(alpha=0.3)
    axes[0].legend()

    axes[1].plot(epochs, train_acc, marker="o", label="Train Accuracy")
    axes[1].plot(epochs, val_acc, marker="s", label="Val Accuracy")
    axes[1].set_title("Training vs Validation Accuracy")
    axes[1].set_xlabel("Epoch")
    axes[1].set_ylabel("Accuracy")
    axes[1].set_ylim(0.0, 1.02)
    axes[1].grid(alpha=0.3)
    axes[1].legend()

    fig.tight_layout()
    fig.savefig(save_path, dpi=150, bbox_inches="tight")
    plt.close(fig)


def plot_confusion_matrix(
    y_true: np.ndarray,
    y_pred: np.ndarray,
    class_names: Sequence[str],
    save_path: Path,
    title: str = "Test Confusion Matrix",
) -> None:
    """Save a readable confusion matrix figure sized dynamically for class count."""
    if len(y_true) == 0:
        return
    labels = list(range(len(class_names)))
    cm = confusion_matrix(y_true, y_pred, labels=labels)
    side = max(8, min(22, int(len(class_names) * 0.58)))
    fig, ax = plt.subplots(figsize=(side, side))
    sns.heatmap(
        cm,
        annot=len(class_names) <= 20,
        fmt="d",
        cmap="Greens",
        square=True,
        xticklabels=class_names,
        yticklabels=class_names,
        ax=ax,
    )
    tick_size = 7 if len(class_names) > 25 else 9
    ax.set_title(title)
    ax.set_ylabel("Actual")
    ax.set_xlabel("Predicted")
    ax.tick_params(axis="x", labelsize=tick_size)
    ax.tick_params(axis="y", labelsize=tick_size)
    plt.xticks(rotation=45, ha="right")
    plt.yticks(rotation=0)
    fig.tight_layout()
    fig.savefig(save_path, dpi=150, bbox_inches="tight")
    plt.close(fig)


def train_and_evaluate(
    cfg: TrainConfig,
    bundle: Optional[DatasetBundle] = None,
) -> Dict[str, Any]:
    """
    Execute Stage 1 warmup + Stage 2 fine-tuning, select best validation checkpoint,
    and evaluate on the held-out test set.
    """
    set_seed(cfg.seed)
    device = get_device(prefer_gpu=True)

    if bundle is None:
        bundle = prepare_dataset_splits(
            data_path=cfg.data_dir,
            selected_classes=cfg.selected_classes,
            val_size=cfg.val_size,
            test_size=cfg.test_size,
            seed=cfg.seed,
            verify_images=cfg.verify_images,
        )

    train_loader, val_loader, test_loader = create_dataloaders(
        bundle=bundle,
        img_size=cfg.img_size,
        batch_size=cfg.batch_size,
        num_workers=cfg.num_workers,
    )

    model, init_mode = build_or_adapt_from_trained(
        target_arch=cfg.arch,
        target_classes=bundle.class_names,
        resume_checkpoint=cfg.resume_checkpoint,
        pretrained=cfg.pretrained,
        dropout=cfg.dropout,
        device=device,
    )

    if cfg.use_class_weights:
        cw = np.array(bundle.class_weights, dtype=np.float32)
        if cfg.max_class_weight is not None and cfg.max_class_weight > 0:
            cw = np.clip(cw, a_min=0.25, a_max=float(cfg.max_class_weight))
            cw = cw / float(np.mean(cw))
        weight_tensor = torch.tensor(cw, dtype=torch.float32, device=device)
    else:
        weight_tensor = None
    criterion = nn.CrossEntropyLoss(weight=weight_tensor, label_smoothing=cfg.label_smoothing)
    scaler = torch.amp.GradScaler("cuda") if device.type == "cuda" else None

    run_dir = Path(cfg.output_dir) / cfg.run_name
    run_dir.mkdir(parents=True, exist_ok=True)

    history: List[Dict[str, Any]] = []
    best_val_f1 = -1.0
    best_val_acc = 0.0
    best_epoch = 0
    global_epoch = 0
    start_time = time.perf_counter()

    def run_stage(stage_name: str, epochs: int, lr: float, patience: int) -> None:
        nonlocal best_val_f1, best_val_acc, best_epoch, global_epoch
        if epochs <= 0:
            return
        trainable_params = [p for p in model.parameters() if p.requires_grad]
        optimizer = torch.optim.AdamW(trainable_params, lr=lr, weight_decay=cfg.weight_decay)
        scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=max(1, epochs))
        epochs_without_improve = 0

        for local_ep in range(1, epochs + 1):
            global_epoch += 1
            tr_loss, tr_acc, _, _, stepped = _run_epoch(
                model,
                train_loader,
                criterion,
                device,
                optimizer=optimizer,
                scaler=scaler,
                desc=f"{stage_name} {local_ep}/{epochs} [train]",
                show_progress=cfg.show_progress,
            )
            va_loss, va_acc, va_true, va_pred, _ = _run_epoch(
                model,
                val_loader,
                criterion,
                device,
                optimizer=None,
                scaler=None,
                desc=f"{stage_name} {local_ep}/{epochs} [val]",
                show_progress=cfg.show_progress,
            )
            if stepped:
                scheduler.step()
            va_f1 = float(f1_score(va_true, va_pred, average="macro", zero_division=0))

            row = {
                "epoch": global_epoch,
                "stage": stage_name,
                "lr": float(optimizer.param_groups[0]["lr"]),
                "train_loss": round(tr_loss, 5),
                "train_acc": round(tr_acc, 5),
                "val_loss": round(va_loss, 5),
                "val_acc": round(va_acc, 5),
                "val_macro_f1": round(va_f1, 5),
            }
            history.append(row)

            print(
                f"Epoch {global_epoch:02d} ({stage_name}) | "
                f"train_loss={tr_loss:.4f} train_acc={tr_acc:.4f} | "
                f"val_loss={va_loss:.4f} val_acc={va_acc:.4f} val_f1={va_f1:.4f}"
            )

            save_checkpoint(
                output_dir=run_dir,
                filename="last_model.pt",
                model=model,
                arch=cfg.arch,
                class_names=bundle.class_names,
                img_size=cfg.img_size,
                epoch=global_epoch,
                metrics=row,
                optimizer_state=optimizer.state_dict(),
                extra_meta={"init_mode": init_mode, "dataset_root": str(bundle.root_dir)},
            )

            improved = (va_f1 > best_val_f1 + 1e-4) or (
                abs(va_f1 - best_val_f1) <= 1e-4 and va_acc > best_val_acc
            )
            if improved:
                best_val_f1 = va_f1
                best_val_acc = va_acc
                best_epoch = global_epoch
                epochs_without_improve = 0
                save_checkpoint(
                    output_dir=run_dir,
                    filename="best_model.pt",
                    model=model,
                    arch=cfg.arch,
                    class_names=bundle.class_names,
                    img_size=cfg.img_size,
                    epoch=global_epoch,
                    metrics=row,
                    extra_meta={"init_mode": init_mode, "dataset_root": str(bundle.root_dir)},
                )
            else:
                epochs_without_improve += 1
                if patience > 0 and epochs_without_improve >= patience:
                    print(f"Early stopping {stage_name} after {patience} epochs without val improvement.")
                    break

    # Stage 1: Classifier head warmup (skipped if resuming exact model unless requested)
    if cfg.warmup_epochs > 0:
        freeze_backbone(model, cfg.arch)
        run_stage("warmup", cfg.warmup_epochs, cfg.warmup_lr, patience=max(2, cfg.patience))

    # Stage 2: Fine-tuning with lower LR
    if cfg.finetune_epochs > 0:
        unfreeze_backbone(model, cfg.arch, unfreeze_ratio=cfg.unfreeze_ratio)
        best_ckpt = run_dir / "best_model.pt"
        if best_ckpt.exists():
            payload = torch.load(best_ckpt, map_location=device, weights_only=False)
            model.load_state_dict(payload["state_dict"])
        run_stage("finetune", cfg.finetune_epochs, cfg.finetune_lr, patience=cfg.patience)

    # Final held-out test evaluation using best checkpoint
    best_ckpt = run_dir / "best_model.pt"
    if best_ckpt.exists():
        payload = torch.load(best_ckpt, map_location=device, weights_only=False)
        model.load_state_dict(payload["state_dict"])

    eval_loader = test_loader if len(bundle.test_df) > 0 else val_loader
    test_loss, test_acc, y_true, y_pred, _ = _run_epoch(
        model, eval_loader, criterion, device, optimizer=None, desc="test", show_progress=cfg.show_progress
    )
    test_macro_f1 = float(f1_score(y_true, y_pred, average="macro", zero_division=0))
    test_weighted_f1 = float(f1_score(y_true, y_pred, average="weighted", zero_division=0))
    report_dict = classification_report(
        y_true,
        y_pred,
        labels=list(range(bundle.num_classes)),
        target_names=bundle.class_names,
        output_dict=True,
        zero_division=0,
    )

    total_params, trainable_params = count_parameters(model)
    elapsed_sec = round(time.perf_counter() - start_time, 2)

    plot_training_curves(history, run_dir / "training_curves.png")
    plot_confusion_matrix(y_true, y_pred, bundle.class_names, run_dir / "confusion_matrix.png")

    pd.DataFrame(history).to_csv(run_dir / "history.csv", index=False)

    final_metrics = {
        "run_name": cfg.run_name,
        "arch": cfg.arch,
        "init_mode": init_mode,
        "device": str(device),
        "best_epoch": best_epoch,
        "best_val_acc": round(best_val_acc, 5),
        "best_val_macro_f1": round(best_val_f1, 5),
        "test_loss": round(test_loss, 5),
        "test_acc": round(test_acc, 5),
        "test_macro_f1": round(test_macro_f1, 5),
        "test_weighted_f1": round(test_weighted_f1, 5),
        "total_params": total_params,
        "trainable_params": trainable_params,
        "training_seconds": elapsed_sec,
        "dataset": bundle.summary(),
        "classification_report": report_dict,
    }
    (run_dir / "metrics.json").write_text(json.dumps(final_metrics, indent=2), encoding="utf-8")

    # Update model_config.json with final test metrics
    cfg_json = run_dir / "model_config.json"
    if cfg_json.exists():
        cfg_data = json.loads(cfg_json.read_text(encoding="utf-8"))
        cfg_data["metrics"] = {
            "best_val_acc": final_metrics["best_val_acc"],
            "best_val_macro_f1": final_metrics["best_val_macro_f1"],
            "test_acc": final_metrics["test_acc"],
            "test_macro_f1": final_metrics["test_macro_f1"],
            "test_weighted_f1": final_metrics["test_weighted_f1"],
        }
        cfg_json.write_text(json.dumps(cfg_data, indent=2), encoding="utf-8")

    return final_metrics


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Train or fine-tune a crop leaf disease classifier.")
    parser.add_argument("--data-dir", type=str, default=None, help="Path to local Kaggle dataset folder or .zip")
    parser.add_argument("--output-dir", type=str, default=str(DEFAULT_MODELS_DIR), help="Root models directory")
    parser.add_argument("--run-name", type=str, default="plant_disease_densenet121", help="Model run folder name")
    parser.add_argument("--arch", type=str, default="densenet121", choices=SUPPORTED_ARCHS)
    parser.add_argument("--img-size", type=int, default=224)
    parser.add_argument("--batch-size", type=int, default=32)
    parser.add_argument("--warmup-epochs", type=int, default=3)
    parser.add_argument("--finetune-epochs", type=int, default=12)
    parser.add_argument("--warmup-lr", type=float, default=1e-3)
    parser.add_argument("--finetune-lr", type=float, default=2e-4)
    parser.add_argument("--patience", type=int, default=4)
    parser.add_argument("--val-size", type=float, default=0.15)
    parser.add_argument("--test-size", type=float, default=0.15)
    parser.add_argument("--num-workers", type=int, default=None)
    parser.add_argument("--resume", type=str, default=None, help="Path to existing trained .pt checkpoint to resume/fine-tune")
    parser.add_argument("--no-pretrained", action="store_true", help="Disable ImageNet pretrained weights")
    parser.add_argument("--no-verify", action="store_true", help="Skip initial PIL image verification scan")
    parser.add_argument("--max-class-weight", type=float, default=None, help="Optional cap on balanced class weights to stabilize rare classes")
    parser.add_argument("--seed", type=int, default=42)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    cfg = TrainConfig(
        data_dir=args.data_dir,
        output_dir=args.output_dir,
        run_name=args.run_name,
        arch=args.arch,
        img_size=args.img_size,
        batch_size=args.batch_size,
        warmup_epochs=args.warmup_epochs,
        finetune_epochs=args.finetune_epochs,
        warmup_lr=args.warmup_lr,
        finetune_lr=args.finetune_lr,
        patience=args.patience,
        val_size=args.val_size,
        test_size=args.test_size,
        num_workers=args.num_workers,
        resume_checkpoint=args.resume,
        pretrained=not args.no_pretrained,
        max_class_weight=args.max_class_weight,
        verify_images=not args.no_verify,
        seed=args.seed,
    )
    metrics = train_and_evaluate(cfg)
    print(
        f"\nTraining complete -> {Path(cfg.output_dir) / cfg.run_name}\n"
        f"Test Accuracy: {metrics['test_acc']:.4f} | Test Macro F1: {metrics['test_macro_f1']:.4f}"
    )


if __name__ == "__main__":
    main()
