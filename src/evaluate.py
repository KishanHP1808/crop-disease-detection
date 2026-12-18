"""Evaluate any trained checkpoint on a local dataset split and generate reports."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Dict, Optional

import numpy as np
from sklearn.metrics import accuracy_score, classification_report, f1_score
import torch
from torch.utils.data import DataLoader

from .dataset import CropLeafDataset, build_transforms, prepare_dataset_splits
from .model import find_latest_checkpoint, get_device, load_checkpoint
from .train import plot_confusion_matrix


def evaluate_checkpoint(
    checkpoint_path: Optional[str | Path] = None,
    data_dir: Optional[str | Path] = None,
    split: str = "test",
    batch_size: int = 32,
    save_dir: Optional[str | Path] = None,
    verify_images: bool = False,
) -> Dict[str, Any]:
    """
    Evaluate a trained checkpoint against a local dataset without leaking training data.
    """
    ckpt = Path(checkpoint_path) if checkpoint_path else find_latest_checkpoint()
    if ckpt is None:
        raise FileNotFoundError("No trained checkpoint found in models/. Train a model first or pass --checkpoint.")

    device = get_device(prefer_gpu=True)
    bundle_model = load_checkpoint(ckpt, device=device)

    dataset_bundle = prepare_dataset_splits(
        data_path=data_dir,
        selected_classes=bundle_model.class_names,
        verify_images=verify_images,
    )

    split_key = split.lower().strip()
    if split_key == "val":
        df = dataset_bundle.val_df
    elif split_key == "train":
        df = dataset_bundle.train_df
    else:
        df = dataset_bundle.test_df if len(dataset_bundle.test_df) > 0 else dataset_bundle.val_df

    if df.empty:
        raise ValueError(f"Selected split '{split}' is empty for dataset at {dataset_bundle.root_dir}.")

    # Map dataset class_name -> checkpoint class index strictly by name
    ckpt_class_to_idx = {name: i for i, name in enumerate(bundle_model.class_names)}
    df = df[df["class_name"].isin(ckpt_class_to_idx)].copy()
    if df.empty:
        raise ValueError(
            "None of the classes in the dataset match the trained checkpoint classes.\n"
            f"Checkpoint classes: {bundle_model.class_names}\n"
            f"Dataset classes: {dataset_bundle.class_names}"
        )
    df["label"] = df["class_name"].map(ckpt_class_to_idx)

    _, eval_tf = build_transforms(
        img_size=bundle_model.img_size,
        mean=bundle_model.mean,
        std=bundle_model.std,
    )
    loader = DataLoader(CropLeafDataset(df, transform=eval_tf), batch_size=batch_size, shuffle=False)

    all_preds = []
    all_targets = []
    all_confs = []

    bundle_model.model.eval()
    with torch.no_grad():
        for images, targets in loader:
            images = images.to(device)
            logits = bundle_model.model(images)
            probs = torch.softmax(logits, dim=1)
            confs, preds = torch.max(probs, dim=1)
            all_preds.append(preds.cpu().numpy())
            all_targets.append(targets.numpy())
            all_confs.append(confs.cpu().numpy())

    y_pred = np.concatenate(all_preds)
    y_true = np.concatenate(all_targets)
    confs_arr = np.concatenate(all_confs)

    acc = float(accuracy_score(y_true, y_pred))
    macro_f1 = float(f1_score(y_true, y_pred, average="macro", zero_division=0))
    weighted_f1 = float(f1_score(y_true, y_pred, average="weighted", zero_division=0))
    report = classification_report(
        y_true,
        y_pred,
        labels=list(range(len(bundle_model.class_names))),
        target_names=bundle_model.class_names,
        output_dict=True,
        zero_division=0,
    )

    out_dir = Path(save_dir) if save_dir else ckpt.parent
    out_dir.mkdir(parents=True, exist_ok=True)
    plot_confusion_matrix(
        y_true,
        y_pred,
        bundle_model.class_names,
        out_dir / f"eval_{split_key}_confusion_matrix.png",
        title=f"{bundle_model.arch} ({split_key}) Confusion Matrix",
    )

    results = {
        "checkpoint": str(ckpt),
        "arch": bundle_model.arch,
        "split": split_key,
        "num_samples": int(len(y_true)),
        "accuracy": round(acc, 5),
        "macro_f1": round(macro_f1, 5),
        "weighted_f1": round(weighted_f1, 5),
        "mean_confidence": round(float(confs_arr.mean()), 5),
        "classification_report": report,
    }
    (out_dir / f"eval_{split_key}_metrics.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    return results


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Evaluate a trained crop disease model checkpoint.")
    parser.add_argument("--checkpoint", type=str, default=None, help="Path to best_model.pt (defaults to latest in models/)")
    parser.add_argument("--data-dir", type=str, default=None, help="Path to dataset folder or zip")
    parser.add_argument("--split", type=str, default="test", choices=["train", "val", "test"])
    parser.add_argument("--batch-size", type=int, default=32)
    parser.add_argument("--save-dir", type=str, default=None)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    res = evaluate_checkpoint(
        checkpoint_path=args.checkpoint,
        data_dir=args.data_dir,
        split=args.split,
        batch_size=args.batch_size,
        save_dir=args.save_dir,
    )
    print(
        f"Evaluated {res['checkpoint']} on '{res['split']}' ({res['num_samples']} images)\n"
        f"Accuracy: {res['accuracy']:.4f} | Macro F1: {res['macro_f1']:.4f} | "
        f"Weighted F1: {res['weighted_f1']:.4f}"
    )


if __name__ == "__main__":
    main()
