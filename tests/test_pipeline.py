"""Automated tests verifying dataset discovery, splits, training, resume, evaluation, and inference."""

from __future__ import annotations

import ast
import io
import json
import threading
import urllib.error
import urllib.request
import zipfile
from http.server import ThreadingHTTPServer
from pathlib import Path

from PIL import Image

from src.agriguard_adapter import predict_structured_diagnosis
from src.dataset import discover_dataset_root, prepare_dataset_splits
from src.evaluate import evaluate_checkpoint
from src.model import build_model, build_or_adapt_from_trained, list_trained_models
from src.predict import CropDiseasePredictor
from src.train import TrainConfig, train_and_evaluate
from src.web_demo import create_handler, parse_multipart_form


def _make_sample_image(path: Path, rgb: tuple[int, int, int]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    img = Image.new("RGB", (96, 96), color=rgb)
    img.save(path, format="JPEG")


def _create_flat_dataset(root: Path, classes: dict[str, tuple[int, int, int]], count_per_class: int = 12) -> Path:
    for cls_name, color in classes.items():
        for i in range(count_per_class):
            _make_sample_image(root / cls_name / f"img_{i:02d}.jpg", color)
    return root


def _create_presplit_dataset(root: Path, classes: dict[str, tuple[int, int, int]]) -> Path:
    for split, n in (("train", 10), ("val", 6)):
        for cls_name, color in classes.items():
            for i in range(n):
                _make_sample_image(root / split / cls_name / f"{split}_{i:02d}.jpg", color)
    return root


def test_discover_nested_flat_and_zip_dataset(tmp_path: Path) -> None:
    nested = tmp_path / "PlantVillage" / "PlantVillage"
    classes = {
        "Tomato_Early_blight": (120, 90, 40),
        "Tomato_healthy": (40, 170, 60),
        "Potato___Late_blight": (80, 70, 60),
    }
    _create_flat_dataset(nested, classes, count_per_class=10)

    resolved, layout = discover_dataset_root(tmp_path / "PlantVillage")
    assert layout == "flat"
    assert resolved == nested

    # Also test zip auto-extraction
    zip_path = tmp_path / "archive.zip"
    with zipfile.ZipFile(zip_path, "w") as zf:
        for p in nested.rglob("*.jpg"):
            zf.write(p, arcname=p.relative_to(tmp_path))

    bundle = prepare_dataset_splits(data_path=zip_path, val_size=0.2, test_size=0.2, seed=42)
    assert bundle.num_classes == 3
    train_paths = set(bundle.train_df["filepath"])
    val_paths = set(bundle.val_df["filepath"])
    test_paths = set(bundle.test_df["filepath"])
    assert train_paths.isdisjoint(val_paths)
    assert train_paths.isdisjoint(test_paths)
    assert val_paths.isdisjoint(test_paths)


def test_presplit_dataset_keeps_train_isolated(tmp_path: Path) -> None:
    ds_root = tmp_path / "tomato"
    classes = {
        "Tomato___Bacterial_spot": (140, 100, 50),
        "Tomato___healthy": (30, 160, 45),
    }
    _create_presplit_dataset(ds_root, classes)
    bundle = prepare_dataset_splits(data_path=ds_root, seed=42)
    assert bundle.layout == "presplit"
    assert len(bundle.train_df) == 20
    assert len(bundle.val_df) + len(bundle.test_df) == 12
    assert set(bundle.train_df["filepath"]).isdisjoint(set(bundle.val_df["filepath"]))
    assert set(bundle.train_df["filepath"]).isdisjoint(set(bundle.test_df["filepath"]))


def test_train_evaluate_predict_and_adapt_workflow(tmp_path: Path) -> None:
    ds_dir = tmp_path / "dataset"
    classes_v1 = {
        "Tomato_Early_blight": (130, 90, 40),
        "Tomato_healthy": (40, 180, 60),
    }
    _create_flat_dataset(ds_dir, classes_v1, count_per_class=10)

    models_dir = tmp_path / "models"
    cfg = TrainConfig(
        data_dir=str(ds_dir),
        output_dir=str(models_dir),
        run_name="smoke_run",
        arch="efficientnet_b0",
        img_size=64,
        batch_size=4,
        warmup_epochs=1,
        finetune_epochs=1,
        pretrained=False,
        show_progress=False,
        verify_images=True,
    )
    metrics = train_and_evaluate(cfg)
    run_dir = models_dir / "smoke_run"
    assert (run_dir / "best_model.pt").exists()
    assert (run_dir / "model_config.json").exists()
    assert (run_dir / "metrics.json").exists()
    assert (run_dir / "training_curves.png").exists()
    assert (run_dir / "confusion_matrix.png").exists()
    assert 0.0 <= metrics["test_acc"] <= 1.0

    # List and evaluate saved checkpoint
    runs = list_trained_models(models_dir)
    assert len(runs) == 1
    assert runs[0]["run_name"] == "smoke_run"

    eval_res = evaluate_checkpoint(
        checkpoint_path=run_dir / "best_model.pt",
        data_dir=ds_dir,
        split="test",
        batch_size=4,
    )
    assert eval_res["num_samples"] > 0

    # Predict single image and folder using trained checkpoint
    predictor = CropDiseasePredictor(checkpoint_path=run_dir / "best_model.pt")
    sample_img = next((ds_dir / "Tomato_healthy").glob("*.jpg"))
    pred = predictor.predict_image(sample_img, top_k=2, tta=True)
    assert pred["predicted_class"] in classes_v1
    assert len(pred["top_k"]) == 2

    structured = predict_structured_diagnosis(sample_img, checkpoint_path=run_dir / "best_model.pt")
    assert structured["crop_name"] == "Tomato"
    assert "severity" in structured

    # Adapt/fine-tune trained checkpoint when updated classes are introduced
    updated_classes = ["Potato___Late_blight", "Tomato_Early_blight", "Tomato_healthy"]
    adapted_model, mode = build_or_adapt_from_trained(
        target_arch="efficientnet_b0",
        target_classes=updated_classes,
        resume_checkpoint=run_dir / "best_model.pt",
        pretrained=False,
    )
    assert "adapted_backbone_and_shared_classes" in mode
    assert adapted_model is not None

    # Also verify DenseNet121 multi-layer head builds cleanly
    dnet = build_model("densenet121", num_classes=15, pretrained=False)
    assert dnet is not None

    # End-to-end HTTP server check (/health, /api/models, /api/predict, path guard)
    server = ThreadingHTTPServer(("127.0.0.1", 0), create_handler(models_dir))
    port = server.server_address[1]
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=5) as resp:
            health = json.loads(resp.read().decode("utf-8"))
        assert health["status"] == "ok"
        assert health["models_available"] == 1

        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/models", timeout=5) as resp:
            listed = json.loads(resp.read().decode("utf-8"))
        assert len(listed["models"]) == 1

        boundary = "----SmokeBoundary"
        img_bytes = sample_img.read_bytes()
        ckpt_str = str(run_dir / "best_model.pt")
        payload = (
            f"--{boundary}\r\n"
            'Content-Disposition: form-data; name="checkpoint"\r\n\r\n'
            f"{ckpt_str}\r\n"
            f"--{boundary}\r\n"
            'Content-Disposition: form-data; name="image"; filename="leaf.jpg"\r\n'
            "Content-Type: image/jpeg\r\n\r\n"
        ).encode("utf-8") + img_bytes + f"\r\n--{boundary}--\r\n".encode("utf-8")

        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/predict",
            data=payload,
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            api_pred = json.loads(resp.read().decode("utf-8"))
        assert api_pred["predicted_class"] in classes_v1

        # Reject checkpoints outside models_dir
        bad_payload = (
            f"--{boundary}\r\n"
            'Content-Disposition: form-data; name="checkpoint"\r\n\r\n'
            f"{tmp_path / 'outside.pt'}\r\n"
            f"--{boundary}\r\n"
            'Content-Disposition: form-data; name="image"; filename="leaf.jpg"\r\n'
            "Content-Type: image/jpeg\r\n\r\n"
        ).encode("utf-8") + img_bytes + f"\r\n--{boundary}--\r\n".encode("utf-8")
        bad_req = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/predict",
            data=bad_payload,
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
            method="POST",
        )
        try:
            urllib.request.urlopen(bad_req, timeout=5)
            raise AssertionError("Expected HTTP 400 for external checkpoint path")
        except urllib.error.HTTPError as err:
            assert err.code == 400
    finally:
        server.shutdown()
        server.server_close()


def test_multipart_form_parser_python314_compatible() -> None:
    boundary = "----TestBoundary123"
    body = (
        f"--{boundary}\r\n"
        'Content-Disposition: form-data; name="checkpoint"\r\n\r\n'
        "models/smoke_run/best_model.pt\r\n"
        f"--{boundary}\r\n"
        'Content-Disposition: form-data; name="image"; filename="leaf.jpg"\r\n'
        "Content-Type: image/jpeg\r\n\r\n"
        "FAKEJPEG\r\n"
        f"--{boundary}--\r\n"
    ).encode("utf-8")
    fields, files = parse_multipart_form(f"multipart/form-data; boundary={boundary}", body)
    assert fields["checkpoint"] == "models/smoke_run/best_model.pt"
    assert files["image"] == b"FAKEJPEG"


def test_notebooks_are_valid_nbformat_json() -> None:
    nb_dir = Path(__file__).resolve().parent.parent / "notebooks"
    nb_files = sorted(nb_dir.glob("*.ipynb"))
    assert len(nb_files) == 4
    for nb_path in nb_files:
        data = json.loads(nb_path.read_text(encoding="utf-8"))
        assert data["nbformat"] == 4
        assert len(data["cells"]) >= 8
        for idx, cell in enumerate(data["cells"]):
            if cell["cell_type"] == "code":
                ast.parse("".join(cell["source"]), filename=f"{nb_path.name}[{idx}]")
