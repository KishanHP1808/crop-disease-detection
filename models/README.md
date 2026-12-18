# Trained Model Checkpoints Directory

Trained runs are saved here automatically (`models/<run_name>/`):
- `best_model.pt` — Highest validation Macro-F1 checkpoint + class names + image preprocessing metadata
- `last_model.pt` — Latest epoch checkpoint (for `--resume`)
- `model_config.json` — Portable metadata (`arch`, `class_names`, `img_size`, `metrics`)
- `metrics.json` & `history.csv` — Epoch-by-epoch metrics and held-out test report
- `training_curves.png` & `confusion_matrix.png` — Diagnostic plots
