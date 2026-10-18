# 🌿 AgriGuard AI
<p align="center">
  <img src="https://img.shields.io/badge/AGRI-TECH-1D5C37?style=for-the-badge&labelColor=0B2418" alt="AgriTech" />
  <img src="https://img.shields.io/badge/AI-SMART%20FARMING-6DAA45?style=for-the-badge&labelColor=16351F" alt="AI Smart Farming" />
  <img src="https://img.shields.io/badge/Django-5%2B-0C4B33?style=for-the-badge&logo=django&logoColor=white" alt="Django" />
  <img src="https://img.shields.io/badge/Python-3.11%2B-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python" />
  <img src="https://img.shields.io/badge/PWA-Ready-5A0FC8?style=for-the-badge" alt="PWA" />
</p>

<p align="center">
  <strong>From leaf to livelihood — one intelligent platform for smarter farming.</strong><br/>
  Crop health • Soil insights • Weather awareness • Market intelligence • Farm management
</p>

<p align="center">
  <a href="https://github.com/KishanHP1808/crop-disease-detection"><strong>Explore the Code</strong></a>
  &nbsp; · &nbsp;
  <a href="#-quick-start"><strong>Get Started</strong></a>
  &nbsp; · &nbsp;
  <a href="#-system-architecture"><strong>Architecture</strong></a>
</p>

---

## 🌱 The Idea

**AgriGuard AI** is a full-stack smart agriculture platform built to bring useful farm workflows together in one place. It combines crop disease guidance, soil-health insights, weather-aware recommendations, market information, farm records, government scheme references, and expert discovery in a farmer-oriented web experience.

Instead of treating crop disease detection as an isolated demo, AgriGuard connects crop-health information with the everyday decisions around growing, managing, and selling crops.

> **Project goal:** make agricultural information easier to access and help farmers make better-informed decisions with practical digital tools.

## 🌾 What You Can Do

<table>
  <tr>
    <td width="50%">
      <h3>🍃 Crop Health & Disease Guidance</h3>
      Submit a leaf image for a diagnostic report with disease information, confidence estimate, severity, symptoms, potential causes, treatment guidance, and prevention tips. Printable report support is included.
    </td>
    <td width="50%">
      <h3>🧪 Soil Health Intelligence</h3>
      Review nitrogen, phosphorus, potassium, pH, organic carbon, and moisture inputs to receive soil-health scoring and nutrient-oriented recommendations.
    </td>
  </tr>
  <tr>
    <td width="50%">
      <h3>🌦️ Weather-Aware Farming</h3>
      Access weather-related information, field suitability guidance, spray-safety support, and alerts for changing conditions.
    </td>
    <td width="50%">
      <h3>📈 Market & Selling Insights</h3>
      Explore crop and mandi information, current and previous prices, price movement, demand levels, and suggested selling-day guidance.
    </td>
  </tr>
  <tr>
    <td width="50%">
      <h3>🏛️ Government Scheme Discovery</h3>
      Browse agriculture scheme information, eligibility details, required documents, deadlines, funding notes, and application links.
    </td>
    <td width="50%">
      <h3>🤖 Farmer Assistant</h3>
      Use the agriculture-focused chatbot interface for questions about crop diseases, treatment options, weather and spray safety, and schemes.
    </td>
  </tr>
  <tr>
    <td width="50%">
      <h3>🚜 Farm, Field & Finance Records</h3>
      Maintain farm and field details, crop assignments, planting dates, and records for income, expenses, inputs, labour, equipment, and harvests.
    </td>
    <td width="50%">
      <h3>🧑‍🌾 Experts & Local Services</h3>
      Discover agriculture experts and service locations such as agriculture shops, diagnostic facilities, markets, warehouses, and cold storage.
    </td>
  </tr>
</table>

### More platform capabilities

- 🔐 User accounts and JWT/session authentication support
- 📊 Dashboard analytics and farm-related data views
- 🧾 PDF reporting for crop diagnosis
- 📱 Progressive Web App manifest and service worker
- 🗺️ Map-oriented location experiences
- 🛠️ Django admin support for application data
- 🐳 Docker and Docker Compose configuration
- ☁️ Gunicorn and Render deployment configuration

## 🧠 System Architecture

AgriGuard AI follows a layered web-application design: the browser UI communicates with Django views and REST endpoints, application services process agricultural workflows, and Django models persist user and farm data.

```mermaid
flowchart TB
    FARMER(["👩‍🌾 Farmer / Administrator"])

    subgraph CLIENT["🌿 Presentation Layer"]
      UI["Responsive Web Interface<br/>HTML · CSS · JavaScript"]
      PWA["PWA Shell<br/>Manifest · Service Worker"]
      CHARTS["Charts & Location Views"]
    end

    subgraph APP["⚙️ Django Application Layer"]
      DJANGO["Django Views · Templates · URL Routing"]
      AUTH["Authentication<br/>JWT · Session"]
      API["Django REST Framework<br/>Serializers · API Endpoints"]
    end

    subgraph SERVICES["🧠 Domain & Intelligence Services"]
      DISEASE["Crop Disease Guidance<br/>Image Handling · Knowledge Base"]
      SOIL["Soil Health Analysis"]
      WEATHER["Weather & Field Guidance"]
      MARKET["Market Prices & Schemes"]
      FARM["Farm · Field · Finance Records"]
      EXPERT["Expert & Location Services"]
      CHAT["Agriculture Assistant"]
      REPORT["PDF Diagnostic Reports"]
    end

    subgraph DATA["🗄️ Persistence Layer"]
      MODELS["Django ORM · Application Models"]
      DB[("SQLite Database<br/>Development Configuration")]
      MEDIA[("Uploaded Media<br/>Disease Scan Files")]
    end

    EXT["External / Configured Services<br/>Weather API · Email SMTP"]

    FARMER --> UI
    FARMER --> PWA
    UI <--> DJANGO
    UI <--> API
    PWA --- UI
    CHARTS --- UI
    DJANGO <--> AUTH
    DJANGO <--> API
    API --> DISEASE
    API --> SOIL
    API --> WEATHER
    API --> MARKET
    API --> FARM
    API --> EXPERT
    API --> CHAT
    DISEASE --> REPORT
    DISEASE --> MEDIA
    DISEASE --> MODELS
    SOIL --> MODELS
    MARKET --> MODELS
    FARM --> MODELS
    EXPERT --> MODELS
    CHAT --> EXT
    WEATHER <--> EXT
    MODELS --> DB

    classDef user fill:#173D2A,stroke:#65A96E,color:#FFFFFF,stroke-width:2px;
    classDef client fill:#E6F4E7,stroke:#43865A,color:#173D2A,stroke-width:1.5px;
    classDef app fill:#DCEBFA,stroke:#4779AD,color:#102F50,stroke-width:1.5px;
    classDef intelligence fill:#F6EBCB,stroke:#B48A32,color:#4D3710,stroke-width:1.5px;
    classDef data fill:#E8E3F8,stroke:#7866B2,color:#2F2459,stroke-width:1.5px;
    classDef external fill:#FBE2D9,stroke:#B65B3D,color:#5D2417,stroke-width:1.5px;

    class FARMER user;
    class UI,PWA,CHARTS client;
    class DJANGO,AUTH,API app;
    class DISEASE,SOIL,WEATHER,MARKET,FARM,EXPERT,CHAT,REPORT intelligence;
    class MODELS,DB,MEDIA data;
    class EXT external;
```

### 🔁 Example: crop-diagnosis journey

```mermaid
sequenceDiagram
    actor Farmer
    participant Browser as AgriGuard Interface
    participant Django as Django / API
    participant Engine as Disease Guidance Engine
    participant DB as Database & Media

    Farmer->>Browser: Upload or capture leaf image
    Browser->>Django: Submit image for analysis
    Django->>Engine: Validate and process image
    Engine->>DB: Access crop and disease reference data
    Engine-->>Django: Return diagnostic guidance
    Django->>DB: Save report and related scan data
    Django-->>Browser: Return diagnosis and recommendations
    Browser-->>Farmer: Display results and report options
```

> **Implementation note:** the current disease engine includes image-processing heuristics and a curated disease knowledge base. A trained deep-learning model should only be claimed once it has been integrated and evaluated. Weather results and other connected services may depend on environment configuration and network access.

## 🧰 Technology Stack

| Area | Technologies |
|---|---|
| Language | Python 3.11+ |
| Web framework | Django 5+, Django REST Framework |
| Authentication | SimpleJWT, Django sessions |
| Image processing | Pillow |
| Data persistence | Django ORM, SQLite by default |
| Reports | ReportLab |
| Frontend | HTML, CSS, JavaScript |
| Visualization & maps | Chart.js / Leaflet-style map UI components |
| Static & media | Django static files and media storage |
| Production server | Gunicorn |
| Containerization | Docker, Docker Compose |
| Deployment configuration | Render |
| Progressive web app | Web manifest and service worker |

## 🚀 Quick Start

### Requirements

- Python 3.11 or compatible Python version
- Git
- pip

### 1. Clone the project

```bash
git clone https://github.com/KishanHP1808/crop-disease-detection.git
cd crop-disease-detection
```

### 2. Create and activate a virtual environment

**Windows PowerShell**
```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
```

**Linux / macOS**
```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 3. Install dependencies

```bash
python -m pip install --upgrade pip
pip install -r requirements.txt
```

### 4. Prepare the database

```bash
python manage.py migrate
```

### 5. Create an administrator account (optional)

```bash
python manage.py createsuperuser
```

### 6. Run the application

```bash
python manage.py runserver
```

Open **http://127.0.0.1:8000/** in your browser.

The Django admin is available at **http://127.0.0.1:8000/admin/** after you create a superuser.

## 🐳 Run with Docker

The repository includes a Dockerfile and Compose configuration.

```bash
docker compose up --build
```

Then open **http://localhost:8000/**.

Before using a production deployment, configure secrets securely, use a production-grade database setup, and review the Compose environment values rather than using development credentials.

## ⚙️ Configuration

Weather and email integrations can be configured through environment variables. Available examples include:

```env
OPENWEATHER_API_KEY=your_weather_api_key

EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend
EMAIL_HOST=smtp.gmail.com
EMAIL_PORT=587
EMAIL_USE_TLS=True
EMAIL_HOST_USER=your_email@example.com
EMAIL_HOST_PASSWORD=your_email_app_password
DEFAULT_FROM_EMAIL=AgriGuard AI <your_email@example.com>
```

For production, also set a secure Django secret key, disable debug mode, restrict allowed hosts, and configure database credentials and static/media storage for the target hosting provider.

**Security note:** never commit API keys, email passwords, production secrets, or real user data to source control. Keep secrets in deployment environment settings and rotate any credential that has been exposed.

## 🗺️ Main Application Areas

| Module | Purpose |
|---|---|
| Disease diagnosis | Image-based crop-disease guidance and reports |
| Soil health | Nutrient and pH-oriented soil insights |
| Weather | Weather information and field/spray guidance |
| Market intelligence | Crop prices and market-related information |
| Schemes | Agricultural scheme reference data |
| Farmer assistant | Agriculture-focused question-and-answer interface |
| Farm and fields | Farm profiles, field details, crop assignments |
| Farm records | Income, expenses, inputs, and harvest records |
| Expert consultation | Expert profiles and appointment records |
| Local services | Agriculture shops, labs, warehouses, and market locations |
| Administration | Django admin and application-data management |

## 📡 API Overview

The API is mounted under `/api/v1/`. Example routes defined by the application include:

| Endpoint | Method | Purpose |
|---|---|---|
| `/api/v1/auth/register/` | POST | Register an account |
| `/api/v1/auth/login/` | POST | Authenticate |
| `/api/v1/auth/me/` | GET | Current-user information |
| `/api/v1/detect-disease/` | POST | Submit an image for disease guidance |
| `/api/v1/report-pdf/<id>/` | GET | Retrieve a diagnostic PDF |
| `/api/v1/soil-health/` | POST | Evaluate soil information |
| `/api/v1/weather/` | GET | Retrieve weather information |
| `/api/v1/chatbot/` | POST | Ask the agriculture assistant |
| `/api/v1/farms/` | GET / POST | Work with farm records |
| `/api/v1/market-prices/` | GET | Browse market-price data |
| `/api/v1/schemes/` | GET | Browse scheme information |
| `/api/v1/experts/` | GET | Browse expert profiles |

Endpoints and accepted parameters can change as the project evolves. Refer to `api/urls.py` and the associated views for the current implementation.

## 🌍 Deployment

The repository contains deployment configuration for **Render** and **Docker**. The Render setup uses the requirements file, applies Django migrations, and serves the application with Gunicorn.

A production deployment should include:

- A strong environment-managed Django secret key
- `DEBUG=False` and explicit allowed hosts
- A persistent production database
- A reliable strategy for uploaded media and collected static files
- Correct CORS/CSRF and HTTPS settings
- Secure email and weather API credentials
- Backups, logging, and monitoring

## 🛣️ Roadmap

Potential next steps for AgriGuard AI:

- Integrate and evaluate a trained crop-disease classification model
- Add model-quality metrics and a benchmark dataset
- Expand language support for local farming communities
- Add richer price data integrations and freshness indicators
- Improve offline-first workflows for low-connectivity regions
- Add notifications for important weather and crop-health events
- Expand automated tests, API documentation, and CI/CD
- Strengthen granular access control and production observability

## ⚠️ Responsible Use

AgriGuard AI is an educational and software-development project. Its outputs are informational and should not replace field inspection or guidance from a qualified agricultural expert. Disease suggestions may be inaccurate; verify diagnoses before acting. Always follow local rules, product labels, and professional advice when applying fertilizers or crop-protection products.

## 👨‍💻 Author

**Kishan H.P**  
Frontend & Web Developer | AI/ML Project Builder

- GitHub: [@KishanHP1808](https://github.com/KishanHP1808)
- Project: [AgriGuard AI — Crop Disease Detection](https://github.com/KishanHP1808/crop-disease-detection)

---

<p align="center">
  <strong>🌾 Better information. Healthier crops. Smarter farming.</strong><br/>
  Built with care for the future of agriculture.
</p>

<p align="center">
  <a href="https://github.com/KishanHP1808/crop-disease-detection">⭐ Star the repository</a>
  &nbsp; · &nbsp;
  <a href="https://github.com/KishanHP1808/crop-disease-detection/issues">Report an issue</a>
</p>
