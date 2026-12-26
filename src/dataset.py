"""Dataset discovery, validation, stratified splitting, and PyTorch DataLoaders."""

from __future__ import annotations

import hashlib
import os
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd
from PIL import Image
from sklearn.model_selection import train_test_split
from sklearn.utils.class_weight import compute_class_weight
import torch
from torch.utils.data import DataLoader, Dataset
from torchvision import transforms

from . import DEFAULT_DATA_DIR

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
IMAGENET_MEAN = [0.485, 0.456, 0.406]
IMAGENET_STD = [0.229, 0.224, 0.225]
SPLIT_ALIASES = {
    "train": "train",
    "training": "train",
    "val": "val",
    "valid": "val",
    "validation": "val",
    "test": "test",
    "testing": "test",
}
IGNORED_DIR_NAMES = {"__macosx", ".ipynb_checkpoints", "extracted", "__pycache__"}


@dataclass
class DatasetBundle:
    """Validated train/val/test split dataframes and label mappings."""

    root_dir: Path
    layout: str  # "presplit" or "flat"
    train_df: pd.DataFrame
    val_df: pd.DataFrame
    test_df: pd.DataFrame
    class_names: List[str]
    class_to_idx: Dict[str, int]
    class_weights: np.ndarray
    corrupted_files: List[str]

    @property
    def num_classes(self) -> int:
        return len(self.class_names)

    def summary(self) -> Dict[str, object]:
        return {
            "root_dir": str(self.root_dir),
            "layout": self.layout,
            "num_classes": self.num_classes,
            "train_count": len(self.train_df),
            "val_count": len(self.val_df),
            "test_count": len(self.test_df),
            "corrupted_skipped": len(self.corrupted_files),
            "class_names": self.class_names,
        }


def _safe_extract_zip(zip_path: Path, target_dir: Path) -> Path:
    """Extract a zip archive safely, guarding against path traversal."""
    target_dir.mkdir(parents=True, exist_ok=True)
    target_resolved = target_dir.resolve()
    marker = target_dir / ".extracted_ok"
    if marker.exists():
        return target_dir

    with zipfile.ZipFile(zip_path, "r") as zf:
        for member in zf.infolist():
            member_path = (target_dir / member.filename).resolve()
            if not str(member_path).startswith(str(target_resolved)):
                raise ValueError(f"Unsafe zip entry detected: {member.filename}")
        zf.extractall(target_dir)

    marker.write_text(f"source={zip_path.name}\n", encoding="utf-8")
    return target_dir


def _list_subdirs(path: Path) -> List[Path]:
    return sorted(
        [
            p
            for p in path.iterdir()
            if p.is_dir() and p.name.lower() not in IGNORED_DIR_NAMES and not p.name.startswith(".")
        ],
        key=lambda p: p.name.lower(),
    )


def _has_direct_images(path: Path) -> bool:
    for item in path.iterdir():
        if item.is_file() and item.suffix.lower() in IMAGE_EXTENSIONS:
            return True
    return False


def _unwrap_single_wrappers(root: Path, max_depth: int = 4) -> Path:
    """Unwrap redundant wrapper folders such as PlantVillage/PlantVillage or archive/tomato."""
    current = root
    for _ in range(max_depth):
        subdirs = _list_subdirs(current)
        if len(subdirs) != 1:
            break
        only_child = subdirs[0]
        child_subdirs = _list_subdirs(only_child)
        # Only unwrap if the single child actually contains subdirectories (classes or splits)
        if child_subdirs:
            current = only_child
        else:
            break
    return current


def _detect_layout(candidate: Path) -> Optional[Tuple[Path, str]]:
    """Return (resolved_root, layout) if candidate looks like a valid image dataset."""
    if not candidate.is_dir():
        return None
    resolved = _unwrap_single_wrappers(candidate)
    subdirs = _list_subdirs(resolved)
    if not subdirs:
        return None

    lower_map = {d.name.lower(): d for d in subdirs}
    if any(k in SPLIT_ALIASES for k in lower_map):
        split_dirs = [d for name, d in lower_map.items() if name in SPLIT_ALIASES]
        # Verify split folders actually hold class directories with images
        for sd in split_dirs:
            class_dirs = _list_subdirs(sd)
            if class_dirs and any(_has_direct_images(cd) for cd in class_dirs):
                return resolved, "presplit"

    class_dirs_with_images = [d for d in subdirs if _has_direct_images(d)]
    if len(class_dirs_with_images) >= 2:
        return resolved, "flat"

    # Search one level deeper (e.g. data/dataset_name/train+val or data/PlantVillage)
    for sub in subdirs:
        nested = _detect_layout(sub)
        if nested is not None:
            return nested
    return None


def discover_dataset_root(data_path: Optional[str | Path] = None) -> Tuple[Path, str]:
    """
    Locate a local Kaggle image dataset folder or zip archive.

    Searches `data_path` (if provided) or `<project>/data/`, extracts any zip
    archive into `data/extracted/<zip_stem>/` when needed, and detects whether
    the dataset uses pre-split (`train`/`val`/`test`) or flat class directories.
    """
    search_root = Path(data_path) if data_path else DEFAULT_DATA_DIR

    if search_root.is_file() and search_root.suffix.lower() == ".zip":
        extracted = search_root.parent / "extracted" / search_root.stem
        _safe_extract_zip(search_root, extracted)
        search_root = extracted

    if not search_root.exists():
        raise FileNotFoundError(
            f"Dataset path does not exist: {search_root}\n"
            f"Place your Kaggle dataset folder or .zip archive inside '{DEFAULT_DATA_DIR}' "
            "or pass --data-dir <path>."
        )

    detected = _detect_layout(search_root)
    if detected is not None:
        return detected

    # Check if there are .zip files directly inside search_root (or data/)
    zip_candidates = sorted(search_root.glob("*.zip"), key=lambda p: p.stat().st_mtime, reverse=True)
    for zpath in zip_candidates:
        extracted = search_root / "extracted" / zpath.stem
        _safe_extract_zip(zpath, extracted)
        detected = _detect_layout(extracted)
        if detected is not None:
            return detected

    # Also check already-extracted folders under data/extracted/
    extracted_root = search_root / "extracted"
    if extracted_root.is_dir():
        for sub in _list_subdirs(extracted_root):
            detected = _detect_layout(sub)
            if detected is not None:
                return detected

    raise FileNotFoundError(
        f"No valid crop disease image dataset found under '{search_root}'.\n"
        "Expected either:\n"
        "  1) Flat class folders (e.g. PlantVillage/<class_name>/*.jpg), or\n"
        "  2) Pre-split folders (train/<class_name>/*.jpg and val/<class_name>/*.jpg), or\n"
        "  3) A Kaggle .zip archive placed inside the data/ folder."
    )


def _scan_class_folder_images(
    class_parent: Path,
    selected_classes: Optional[Sequence[str]] = None,
    verify_images: bool = False,
) -> Tuple[List[Dict[str, object]], List[str]]:
    """Collect image file paths and class names under a directory of class folders."""
    records: List[Dict[str, object]] = []
    corrupted: List[str] = []
    allowed = set(selected_classes) if selected_classes else None

    for class_dir in _list_subdirs(class_parent):
        if allowed is not None and class_dir.name not in allowed:
            continue
        files = sorted(
            [p for p in class_dir.rglob("*") if p.is_file() and p.suffix.lower() in IMAGE_EXTENSIONS],
            key=lambda p: str(p),
        )
        for img_path in files:
            if img_path.stat().st_size == 0:
                corrupted.append(str(img_path))
                continue
            if verify_images:
                try:
                    with Image.open(img_path) as img:
                        img.verify()
                except Exception:
                    corrupted.append(str(img_path))
                    continue
            records.append({"filepath": str(img_path), "class_name": class_dir.name})

    return records, corrupted


def format_label_name(raw_name: str) -> str:
    """Format Kaggle class folder names like Tomato___Bacterial_spot cleanly for display."""
    cleaned = raw_name.replace("___", " - ").replace("__", " - ").replace("_", " ")
    return " ".join(cleaned.split())


def prepare_dataset_splits(
    data_path: Optional[str | Path] = None,
    selected_classes: Optional[Sequence[str]] = None,
    val_size: float = 0.15,
    test_size: float = 0.15,
    seed: int = 42,
    verify_images: bool = True,
) -> DatasetBundle:
    """
    Discover, validate, and produce leak-free stratified train/val/test DataFrames.

    Note: Splitting happens strictly before any dataset augmentation or loader fitting.
    """
    root_dir, layout = discover_dataset_root(data_path)
    corrupted_all: List[str] = []

    if layout == "flat":
        records, corrupted = _scan_class_folder_images(
            root_dir, selected_classes=selected_classes, verify_images=verify_images
        )
        corrupted_all.extend(corrupted)
        if not records:
            raise ValueError(f"Found dataset root {root_dir}, but zero valid images were readable.")

        df = pd.DataFrame(records)
        class_names = sorted(df["class_name"].unique().tolist())
        class_to_idx = {name: idx for idx, name in enumerate(class_names)}
        df["label"] = df["class_name"].map(class_to_idx)

        holdout_frac = val_size + test_size
        if holdout_frac <= 0.0 or holdout_frac >= 0.8:
            raise ValueError("val_size + test_size must be between 0 and 0.8.")

        train_df, temp_df = train_test_split(
            df,
            test_size=holdout_frac,
            stratify=df["label"],
            random_state=seed,
        )
        if test_size > 0:
            rel_test = test_size / holdout_frac
            val_df, test_df = train_test_split(
                temp_df,
                test_size=rel_test,
                stratify=temp_df["label"],
                random_state=seed,
            )
        else:
            val_df = temp_df.copy()
            test_df = temp_df.iloc[0:0].copy()
    else:
        split_dirs: Dict[str, Path] = {}
        for sub in _list_subdirs(root_dir):
            canonical = SPLIT_ALIASES.get(sub.name.lower())
            if canonical and canonical not in split_dirs:
                split_dirs[canonical] = sub

        if "train" not in split_dirs:
            raise ValueError(f"Pre-split dataset {root_dir} is missing a 'train' folder.")

        split_dfs: Dict[str, pd.DataFrame] = {}
        for split_name, split_path in split_dirs.items():
            recs, corrupted = _scan_class_folder_images(
                split_path, selected_classes=selected_classes, verify_images=verify_images
            )
            corrupted_all.extend(corrupted)
            split_dfs[split_name] = pd.DataFrame(recs)

        train_df = split_dfs["train"]
        if train_df.empty:
            raise ValueError(f"No readable images found in training folder: {split_dirs['train']}")

        class_names = sorted(train_df["class_name"].unique().tolist())
        class_to_idx = {name: idx for idx, name in enumerate(class_names)}

        for split_name, sdf in list(split_dfs.items()):
            if not sdf.empty:
                sdf = sdf[sdf["class_name"].isin(class_to_idx)].copy()
                sdf["label"] = sdf["class_name"].map(class_to_idx)
                split_dfs[split_name] = sdf

        train_df = split_dfs["train"]
        val_df = split_dfs.get("val", pd.DataFrame(columns=["filepath", "class_name", "label"]))
        test_df = split_dfs.get("test", pd.DataFrame(columns=["filepath", "class_name", "label"]))

        if val_df.empty and not test_df.empty:
            train_df, val_df = train_test_split(
                train_df,
                test_size=val_size,
                stratify=train_df["label"],
                random_state=seed,
            )
        elif val_df.empty and test_df.empty:
            train_df, temp_df = train_test_split(
                train_df,
                test_size=val_size + test_size,
                stratify=train_df["label"],
                random_state=seed,
            )
            val_df, test_df = train_test_split(
                temp_df,
                test_size=test_size / (val_size + test_size),
                stratify=temp_df["label"],
                random_state=seed,
            )
        elif test_df.empty and not val_df.empty:
            # Keep train strictly untouched; split existing val into val + held-out test
            val_counts = val_df["label"].value_counts()
            if (val_counts >= 2).all():
                val_df, test_df = train_test_split(
                    val_df,
                    test_size=0.5,
                    stratify=val_df["label"],
                    random_state=seed,
                )
            else:
                test_df = val_df.copy()

    train_df = train_df.reset_index(drop=True)
    val_df = val_df.reset_index(drop=True)
    test_df = test_df.reset_index(drop=True)

    present_classes = np.unique(train_df["label"].to_numpy())
    raw_weights = compute_class_weight(
        class_weight="balanced",
        classes=present_classes,
        y=train_df["label"].to_numpy(),
    )
    class_weights = np.ones(len(class_names), dtype=np.float32)
    for cls_idx, weight in zip(present_classes, raw_weights):
        class_weights[int(cls_idx)] = float(weight)

    return DatasetBundle(
        root_dir=root_dir,
        layout=layout,
        train_df=train_df,
        val_df=val_df,
        test_df=test_df,
        class_names=class_names,
        class_to_idx=class_to_idx,
        class_weights=class_weights,
        corrupted_files=corrupted_all,
    )


def build_transforms(
    img_size: int = 224,
    mean: Sequence[float] = IMAGENET_MEAN,
    std: Sequence[float] = IMAGENET_STD,
) -> Tuple[transforms.Compose, transforms.Compose]:
    """Return (train_transform, eval_transform) using consistent RGB ordering."""
    train_tf = transforms.Compose(
        [
            transforms.RandomResizedCrop(img_size, scale=(0.75, 1.0), ratio=(0.9, 1.1)),
            transforms.RandomHorizontalFlip(p=0.5),
            transforms.RandomVerticalFlip(p=0.25),
            transforms.RandomRotation(degrees=25),
            transforms.ColorJitter(brightness=0.2, contrast=0.2, saturation=0.2, hue=0.04),
            transforms.ToTensor(),
            transforms.Normalize(mean=list(mean), std=list(std)),
        ]
    )

    resize_dim = int(round(img_size * 1.14))
    eval_tf = transforms.Compose(
        [
            transforms.Resize(resize_dim),
            transforms.CenterCrop(img_size),
            transforms.ToTensor(),
            transforms.Normalize(mean=list(mean), std=list(std)),
        ]
    )
    return train_tf, eval_tf


class CropLeafDataset(Dataset):
    """Streaming PyTorch Dataset loading RGB images on demand."""

    def __init__(self, df: pd.DataFrame, transform: Optional[transforms.Compose] = None) -> None:
        self.filepaths = df["filepath"].tolist()
        self.labels = df["label"].astype(int).tolist() if "label" in df.columns else [0] * len(self.filepaths)
        self.transform = transform

    def __len__(self) -> int:
        return len(self.filepaths)

    def __getitem__(self, idx: int) -> Tuple[torch.Tensor, int]:
        path = self.filepaths[idx]
        with Image.open(path) as img:
            rgb = img.convert("RGB")
        if self.transform is not None:
            tensor = self.transform(rgb)
        else:
            tensor = transforms.ToTensor()(rgb)
        return tensor, self.labels[idx]


def create_dataloaders(
    bundle: DatasetBundle,
    img_size: int = 224,
    batch_size: int = 32,
    num_workers: Optional[int] = None,
    pin_memory: Optional[bool] = None,
) -> Tuple[DataLoader, DataLoader, DataLoader]:
    """Create PyTorch DataLoaders for train, val, and test splits."""
    train_tf, eval_tf = build_transforms(img_size=img_size)
    if num_workers is None:
        num_workers = 0 if os.name == "nt" else 2
    if pin_memory is None:
        pin_memory = torch.cuda.is_available()

    train_loader = DataLoader(
        CropLeafDataset(bundle.train_df, transform=train_tf),
        batch_size=batch_size,
        shuffle=True,
        num_workers=num_workers,
        pin_memory=pin_memory,
        persistent_workers=num_workers > 0,
    )
    val_loader = DataLoader(
        CropLeafDataset(bundle.val_df, transform=eval_tf),
        batch_size=batch_size,
        shuffle=False,
        num_workers=num_workers,
        pin_memory=pin_memory,
        persistent_workers=num_workers > 0,
    )
    test_loader = DataLoader(
        CropLeafDataset(bundle.test_df, transform=eval_tf),
        batch_size=batch_size,
        shuffle=False,
        num_workers=num_workers,
        pin_memory=pin_memory,
        persistent_workers=num_workers > 0,
    )
    return train_loader, val_loader, test_loader


def file_sha256(path: Path) -> str:
    """Compute SHA-256 hex digest for checkpoint/artifact tracking."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()
