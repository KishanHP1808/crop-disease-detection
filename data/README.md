# Local Kaggle Dataset Folder

Place your Kaggle crop disease dataset here (either as a `.zip` archive or as an extracted folder), then run training or the notebooks in `../notebooks/`.

## Supported Folder Layouts

### 1. Flat Class Folders (e.g. `PlantVillage` from `crop-disease-detection.ipynb`)
```text
data/
  PlantVillage/
    Pepper__bell___Bacterial_spot/
    Pepper__bell___healthy/
    Potato___Early_blight/
    ...
    Tomato_healthy/
```

### 2. Pre-Split Folders (e.g. `tomatoleaf` from `tomato-leaf-disease-94-accuracy.ipynb`)
```text
data/
  tomato/
    train/
      Tomato___Bacterial_spot/
      ...
    val/
      Tomato___Bacterial_spot/
      ...
```

### 3. Zip Archive
Drop `archive.zip` (or any `.zip` containing one of the layouts above) into `data/` — `src/dataset.py` will automatically extract and validate it into `data/extracted/`.
