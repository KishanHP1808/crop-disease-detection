"""Lightweight standalone local Web UI for running predictions against any trained checkpoint."""

from __future__ import annotations

import argparse
import io
import json
import os
from email.parser import BytesParser
from email.policy import default as email_policy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Dict, Tuple

from PIL import Image

from . import DEFAULT_MODELS_DIR
from .model import find_latest_checkpoint, get_device, list_trained_models
from .predict import CropDiseasePredictor

MAX_UPLOAD_BYTES = 20 * 1024 * 1024

HTML_PAGE = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Crop Disease Detector — Trained Model Runner</title>
  <style>
    :root {
      --bg: #0c1713; --card: #13241d; --border: #254638;
      --text: #eef7f2; --muted: #9ec0b0; --accent: #3ddc84; --warn: #f59e0b;
    }
    body {
      margin: 0; font-family: system-ui, -apple-system, Segoe UI, Roboto, sans-serif;
      background: radial-gradient(circle at top right, #173528, var(--bg));
      color: var(--text); min-height: 100vh; display: grid; place-items: center; padding: 24px;
    }
    .wrap {
      width: 100%; max-width: 780px; background: var(--card); border: 1px solid var(--border);
      border-radius: 16px; padding: 28px; box-shadow: 0 20px 50px rgba(0,0,0,0.4);
    }
    h1 { margin: 0 0 8px; font-size: 1.6rem; color: var(--accent); }
    p { margin: 0 0 20px; color: var(--muted); line-height: 1.5; }
    .row { display: grid; gap: 14px; margin-bottom: 18px; }
    label { font-size: 0.9rem; font-weight: 600; color: var(--muted); display: block; margin-bottom: 6px; }
    select, input[type="file"], button {
      width: 100%; box-sizing: border-box; padding: 12px 14px; border-radius: 10px;
      border: 1px solid var(--border); background: #0d1a15; color: var(--text); font-size: 0.95rem;
    }
    button {
      background: var(--accent); color: #072213; font-weight: 700; border: none; cursor: pointer;
    }
    button:disabled { opacity: 0.5; cursor: not-allowed; }
    .preview-box { display: grid; grid-template-columns: 220px 1fr; gap: 20px; margin-top: 20px; align-items: start; }
    img#preview { width: 220px; height: 220px; object-fit: cover; border-radius: 12px; border: 1px solid var(--border); display: none; }
    .result { background: #0d1a15; border: 1px solid var(--border); border-radius: 12px; padding: 16px; display: none; }
    .bar { height: 8px; border-radius: 99px; background: #1c362a; overflow: hidden; margin: 6px 0 12px; }
    .bar > div { height: 100%; background: var(--accent); }
    .badge { display: inline-block; padding: 4px 10px; border-radius: 99px; font-size: 0.8rem; font-weight: 700; }
    .healthy { background: rgba(61, 220, 132, 0.16); color: var(--accent); }
    .diseased { background: rgba(245, 158, 11, 0.18); color: var(--warn); }
    @media (max-width: 680px) { .preview-box { grid-template-columns: 1fr; } img#preview { width: 100%; } }
  </style>
</head>
<body>
  <div class="wrap">
    <h1>Crop Leaf Disease Inference Runner</h1>
    <p>Upload any leaf image and select a trained model checkpoint from <code>models/</code>.</p>
    <div class="row">
      <div>
        <label for="modelSelect">Trained Model Checkpoint</label>
        <select id="modelSelect"></select>
      </div>
      <div>
        <label for="fileInput">Leaf Image (.jpg, .png, .webp)</label>
        <input id="fileInput" type="file" accept="image/*" />
      </div>
      <button id="predictBtn" disabled>Analyze Leaf Image</button>
    </div>
    <div class="preview-box">
      <img id="preview" alt="Leaf preview" />
      <div id="result" class="result"></div>
    </div>
  </div>
  <script>
    const modelSelect = document.getElementById('modelSelect');
    const fileInput = document.getElementById('fileInput');
    const predictBtn = document.getElementById('predictBtn');
    const preview = document.getElementById('preview');
    const result = document.getElementById('result');

    async function loadModels() {
      const resp = await fetch('/api/models');
      const data = await resp.json();
      modelSelect.innerHTML = '';
      if (!data.models.length) {
        const opt = document.createElement('option');
        opt.value = '';
        opt.textContent = 'No trained models found yet — train a model into models/ first';
        modelSelect.appendChild(opt);
        predictBtn.disabled = true;
        return;
      }
      data.models.forEach((m) => {
        const opt = document.createElement('option');
        opt.value = m.checkpoint_path;
        const acc = m.metrics && m.metrics.test_acc ? ` | test_acc=${(m.metrics.test_acc * 100).toFixed(1)}%` : '';
        opt.textContent = `${m.run_name} (${m.arch || 'model'}, ${m.num_classes || '?'} classes${acc})`;
        modelSelect.appendChild(opt);
      });
      predictBtn.disabled = !fileInput.files.length;
    }

    fileInput.addEventListener('change', () => {
      const f = fileInput.files[0];
      if (!f) { predictBtn.disabled = true; return; }
      preview.src = URL.createObjectURL(f);
      preview.style.display = 'block';
      predictBtn.disabled = !modelSelect.value;
    });

    predictBtn.addEventListener('click', async () => {
      const f = fileInput.files[0];
      if (!f || !modelSelect.value) return;
      predictBtn.disabled = true;
      predictBtn.textContent = 'Running inference...';
      const fd = new FormData();
      fd.append('image', f);
      fd.append('checkpoint', modelSelect.value);
      try {
        const resp = await fetch('/api/predict', { method: 'POST', body: fd });
        const data = await resp.json();
        result.style.display = 'block';
        if (data.error) {
          result.innerHTML = `<strong>Error:</strong> ${data.error}`;
        } else {
          const badgeCls = data.is_healthy ? 'healthy' : 'diseased';
          const status = data.is_healthy ? 'Healthy' : 'Disease Detected';
          const topHtml = data.top_k.map(t => `
            <div>
              <div style="display:flex;justify-content:space-between;font-size:0.9rem;">
                <span>${t.display_label}</span><strong>${t.confidence_pct}%</strong>
              </div>
              <div class="bar"><div style="width:${t.confidence_pct}%"></div></div>
            </div>`).join('');
          result.innerHTML = `
            <span class="badge ${badgeCls}">${status}</span>
            <h2 style="margin:10px 0 4px;">${data.disease_name}</h2>
            <div style="color:#9ec0b0;font-size:0.88rem;margin-bottom:14px;">
              Crop: <strong>${data.crop_name}</strong> &middot; Model: ${data.arch} (${data.device}) &middot; ${data.latency_ms} ms
            </div>
            ${topHtml}`;
        }
      } finally {
        predictBtn.disabled = false;
        predictBtn.textContent = 'Analyze Leaf Image';
      }
    });

    loadModels();
  </script>
</body>
</html>
"""


def parse_multipart_form(content_type: str, body: bytes) -> Tuple[Dict[str, str], Dict[str, bytes]]:
    """Parse multipart/form-data cleanly using stdlib email parser (Python 3.14 compatible)."""
    header_bytes = f"Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n".encode("utf-8")
    msg = BytesParser(policy=email_policy).parsebytes(header_bytes + body)
    fields: Dict[str, str] = {}
    files: Dict[str, bytes] = {}
    if not msg.is_multipart():
        return fields, files
    for part in msg.iter_parts():
        name = part.get_param("name", header="content-disposition")
        if not name:
            continue
        filename = part.get_filename()
        payload = part.get_payload(decode=True) or b""
        if filename is not None:
            files[name] = payload
        else:
            fields[name] = payload.decode("utf-8", errors="replace")
    return fields, files


def create_handler(models_dir: Path):
    models_root = models_dir.resolve()
    predictor_cache: Dict[str, CropDiseasePredictor] = {}

    def _resolve_checkpoint(requested: str | None) -> Path:
        if requested:
            candidate = Path(requested).resolve()
            if not str(candidate).startswith(str(models_root)):
                raise ValueError("Checkpoint path must reside inside the models directory.")
            if not candidate.exists():
                raise FileNotFoundError(f"Checkpoint not found: {candidate.name}")
            return candidate
        latest = find_latest_checkpoint(models_root)
        if latest is None:
            raise FileNotFoundError("No trained model checkpoint (.pt) is available in models/.")
        return latest

    class Handler(BaseHTTPRequestHandler):
        def _send_json(self, payload: dict, status: int = 200) -> None:
            raw = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_HEAD(self) -> None:
            if self.path in ("/", "/index.html", "/health", "/api/models"):
                self.send_response(200)
                self.end_headers()
                return
            self.send_error(404)

        def do_GET(self) -> None:
            if self.path == "/health":
                self._send_json(
                    {
                        "status": "ok",
                        "models_available": len(list_trained_models(models_root)),
                        "device": str(get_device()),
                    }
                )
                return
            if self.path == "/api/models":
                self._send_json({"models": list_trained_models(models_root)})
                return
            if self.path == "/" or self.path == "/index.html":
                raw = HTML_PAGE.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
                return
            self.send_error(404)

        def do_POST(self) -> None:
            if self.path != "/api/predict":
                self.send_error(404)
                return
            try:
                content_length = int(self.headers.get("Content-Length", "0"))
                if content_length <= 0 or content_length > MAX_UPLOAD_BYTES:
                    self._send_json(
                        {"error": f"Request size must be between 1 byte and {MAX_UPLOAD_BYTES} bytes."},
                        status=413 if content_length > MAX_UPLOAD_BYTES else 400,
                    )
                    return

                body = self.rfile.read(content_length)
                fields, files = parse_multipart_form(self.headers.get("Content-Type", ""), body)
                img_bytes = files.get("image")
                if not img_bytes:
                    self._send_json({"error": "No image file provided."}, status=400)
                    return

                ckpt_path = _resolve_checkpoint(fields.get("checkpoint"))
                ckpt_key = str(ckpt_path)
                if ckpt_key not in predictor_cache:
                    predictor_cache[ckpt_key] = CropDiseasePredictor(checkpoint_path=ckpt_path)
                with Image.open(io.BytesIO(img_bytes)) as img:
                    pred = predictor_cache[ckpt_key].predict_pil(img)
                self._send_json(pred)
            except (FileNotFoundError, ValueError) as exc:
                self._send_json({"error": str(exc)}, status=400)
            except Exception as exc:
                self._send_json({"error": str(exc)}, status=500)

        def log_message(self, format: str, *args) -> None:
            return

    return Handler


def main() -> None:
    default_port = int(os.environ.get("PORT", "8501"))
    default_host = os.environ.get("HOST", "0.0.0.0" if "PORT" in os.environ else "127.0.0.1")
    default_models = os.environ.get("MODELS_DIR", str(DEFAULT_MODELS_DIR))

    parser = argparse.ArgumentParser(description="Start standalone web UI for trained crop disease models.")
    parser.add_argument("--host", default=default_host)
    parser.add_argument("--port", type=int, default=default_port)
    parser.add_argument("--models-dir", default=default_models)
    args = parser.parse_args()

    server = ThreadingHTTPServer((args.host, args.port), create_handler(Path(args.models_dir)))
    print(f"Crop Disease Detector UI running at http://{args.host}:{args.port}/ (health: /health)", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
