# Crop Disease Detection — Improved Standalone Training & Inference Suite

A GPU-ready, standalone PyTorch + Jupyter training, evaluation, and inference project upgraded from the Kaggle notebooks `crop-disease-detection.ipynb` and `tomato-leaf-disease-94-accuracy.ipynb`.

## Key Improvements Over the Original Kaggle Notebooks

| Issue in Original Notebooks | Improvement in This Project |
| :--- | :--- |
| Hardcoded `/kaggle/input/...` paths | Auto-discovers local `.zip`, flat class folders (`PlantVillage`), or pre-split (`train/` + `val/`) directories in `data/` |
| `64x64` downsizing & full-RAM float64 numpy array | Streams `224x224` or `256x256` RGB batches with PyTorch `DataLoader` + CUDA mixed precision (`AMP`) |
| `cv2.imread` (BGR) vs Keras `load_img` (RGB) mismatch | Unified `PIL.Image.convert("RGB")` preprocessing across train, val, test, and prediction |
| Frozen backbone forever or `EarlyStopping(patience=0)` | Two-stage training: Stage 1 classifier warmup + Stage 2 backbone fine-tuning with cosine LR decay & `patience=4` |
| No held-out test evaluation or class imbalance handling | Stratified `train / val / test` splits, balanced class weights, label smoothing, Macro-F1, and confusion matrices |
| Difficult to reuse trained checkpoints | Portable `models/<run_name>/best_model.pt` bundles usable by CLI, Web UI, notebooks, and incremental fine-tuning |

---

## Project Structure

```text
c:\crop disease detection\
├── data\                                           # Place Kaggle .zip or extracted folders here
├── models\                                         # Trained checkpoints & metrics saved here
├── notebooks\
│   ├── 01_plantvillage_multi_crop_improved.ipynb   # Upgraded 15-class / multi-crop PlantVillage pipeline
│   ├── 02_tomato_leaf_disease_improved.ipynb       # Upgraded Tomato leaf train/val pipeline + baseline comparison
│   ├── 03_inference_and_finetune_on_trained.ipynb  # Run predictions, evaluate, or fine-tune existing trained models
│   ├── 04_plantvillage_38class_cnn_improved.ipynb  # Upgraded 38-class PlantVillage CNN transfer-learning pipeline
│   ├── 05_multicrop_rice_bottlegourd_papaya_potato_maize_improved.ipynb  # Unified 56-class / 17-crop notebook (Rice, Bottle Gourd, Papaya, Potato, Maize + PlantVillage)
│   └── crop_disease_colab_training.ipynb           # Self-contained Google Colab T4 GPU training notebook
├── src\
│   ├── dataset.py                                  # Dataset discovery, zip extraction, integrity checks, stratified splits
│   ├── model.py                                    # DenseNet121 / EfficientNet-B0 / ConvNeXt-Tiny / ResNet50 + checkpoint adaptation
│   ├── train.py                                    # CLI training & fine-tuning script
│   ├── evaluate.py                                 # CLI evaluation on held-out or updated splits
│   ├── predict.py                                  # CLI / Python inference with Test-Time Augmentation (TTA)
│   ├── web_demo.py                                 # Local browser UI (http://127.0.0.1:8501/) for trained checkpoints
│   └── agriguard_adapter.py                        # Optional structured output adapter without modifying external apps
└── tests\
    └── test_pipeline.py                            # Automated test suite
```

---

## Included Trained Models

### 1. `models/multicrop_56_efficientnet_b0/` (Latest — 56 Classes / 17 Crops)
Adapted directly from `plantvillage_38_efficientnet_b0` (`358` tensors transferred + 38 shared class output rows aligned) and trained on **62,574** deduplicated RGB images (80/10/10 stratified split) using `EfficientNet-B0` (`4.08M` params, `15.85 MB` checkpoint) with `--max-class-weight 6.0` on an NVIDIA GeForce RTX 3050 GPU (`1409.55s`):
- **Best Validation Accuracy**: `99.47%` (`val_macro_f1 = 95.06%`, epoch 9)
- **Held-Out Test Accuracy**: `99.46%` (`test_macro_f1 = 92.62%`, `test_weighted_f1 = 99.44%`)
- **Per-Crop Held-Out Highlights**:
  - `Rice` (5 classes, 629 test, deduplicated `sharmin3/Rice-Leaf-Disease`): `100.00%` macro-F1
  - `Potato` (3 classes, 215 test, PlantVillage): `100.00%` macro-F1
  - `Corn_(maize)` (4 classes, 385 test, PlantVillage): `100.00%` macro-F1
  - `Tomato` (10 classes, 1,817 test, PlantVillage): `100.00%` macro-F1
  - `Papaya` (5 classes, 102 test, deduplicated `Project-AgML/papaya_leaf_disease_detection`): `95.66%` macro-F1 (`96.08%` weighted recall)
  - `Bottle_Gourd` (8 classes, 95 test, deduplicated `InriaXagriscienceFM/bottle_gourd_a_for_of_bottle_g_classification`): `51.13%` macro-F1 (`69.47%` weighted recall; limited by rare classes such as `Angular_Leaf_Spot` with only 14 unique images total / 1 test sample)

### 2. `models/plantvillage_38_efficientnet_b0/` (38 Classes / 14 Crops)
Trained on the 38-class PlantVillage `color` dataset (54,305 images; 80/10/10 stratified split) using `EfficientNet-B0` (`4.06M` params, `15.8 MB` checkpoint) on an NVIDIA GeForce RTX 3050 GPU:
- **Best Validation Accuracy**: `99.87%` (`val_macro_f1 = 99.82%`, epoch 8)
- **Held-Out Test Accuracy**: `99.71%` (`test_macro_f1 = 99.58%`, `test_weighted_f1 = 99.71%`)

---

## 1. Environment Setup (Signed Conda GPU Environment)

This project uses `environment.yml` (Anaconda `main` channel) so all CUDA PyTorch and scientific binaries are digitally signed and run smoothly under Windows Application Control:

```powershell
conda env create -f environment.yml --prefix .\.venv
.\.venv\python.exe -m ipykernel install --user --name crop-disease-venv --display-name "Crop Disease Detection (.venv)"
```

---

## 2. Place Your Kaggle Dataset

Copy your downloaded Kaggle `.zip` archive (e.g. `archive.zip`) or extracted dataset folder (e.g. `PlantVillage/` or `tomato/`) into:

```text
c:\crop disease detection\data\
```

---

## 3. Run Everything Smoothly

### Train a Model via CLI
```powershell
# Auto-detect dataset inside data\ and train DenseNet121 on GPU
.\.venv\python.exe -m src.train --run-name plantvillage_densenet121 --arch densenet121

# Or pass an explicit path to a Kaggle zip/folder anywhere on disk
.\.venv\python.exe -m src.train --data-dir "C:\path\to\archive.zip" --arch efficientnet_b0 --run-name leaf_effnet
```

### Work on Trained Checkpoints (Inference, Evaluation, Fine-Tuning)
```powershell
# Predict on a single leaf photo or folder using the latest trained model in models\
.\.venv\python.exe -m src.predict "path\to\leaf.jpg"
.\.venv\python.exe -m src.predict "path\to\leaf_folder" --checkpoint models\plantvillage_densenet121\best_model.pt

# Evaluate a trained checkpoint on held-out test data
.\.venv\python.exe -m src.evaluate --checkpoint models\plantvillage_densenet121\best_model.pt --split test

# Continue training or adapt an already-trained model onto an updated dataset (even with new classes!)
.\.venv\python.exe -m src.train --data-dir "path\to\updated_dataset" --resume models\plantvillage_densenet121\best_model.pt --arch densenet121 --run-name plantvillage_v2
```

### Launch the Local Web Demo UI
```powershell
.\.venv\python.exe -m src.web_demo
```
Open `http://127.0.0.1:8501/` in your browser, choose any trained model in `models/`, and upload a leaf image.

### Run in Google Colab (T4 GPU)
Upload `notebooks/crop_disease_colab_training.ipynb` to [Google Colab](https://colab.research.google.com/), switch runtime to **T4 GPU**, choose your dataset mode (`kaggle_download`, `upload_zip`, or `google_drive`), and run all cells. Extract the downloaded `trained_model_<run_name>.zip` into `models\` to use it locally.

### Run the Jupyter Notebooks Locally
Launch Jupyter with the project kernel (`crop-disease-venv`) and execute:
1. `notebooks/01_plantvillage_multi_crop_improved.ipynb`
2. `notebooks/02_tomato_leaf_disease_improved.ipynb`
3. `notebooks/03_inference_and_finetune_on_trained.ipynb`

```powershell
.\.venv\python.exe -m jupyter lab
```

### Run Automated Tests
```powershell
.\.venv\python.exe -m pytest -v
```

---

## 4. Deploy (Docker, Render, Railway)

The project includes production container and PaaS configs (`Dockerfile`, `docker-compose.yml`, `render.yaml`, `Procfile`, `requirements-deploy.txt`, and `/health` check):

### Docker / Docker Compose
```powershell
# Place your trained checkpoint under models\<run_name>\best_model.pt (mounted into the container)
docker compose up --build -d
```
Then open `http://localhost:8501/` or check health at `http://localhost:8501/health`.

### Render / Railway
- Connect this repository to Render (`render.yaml` auto-configures build, start, and `/health`) or Railway (`Procfile`).
- Note: `.gitignore` excludes large local datasets (`data/*`) and large model weights (`models/*` except `README.md`) by default. If your trained checkpoint (`best_model.pt`) is under GitHub's 100 MB limit (e.g. `DenseNet121` ~30 MB or `EfficientNet-B0` ~17 MB), commit it explicitly with `git add -f models/<run_name>/best_model.pt models/<run_name>/model_config.json` or mount `models/` as a persistent disk.
