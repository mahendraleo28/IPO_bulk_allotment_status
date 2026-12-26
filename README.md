# MAGNIFICO — IPO Equity Allocation Scanner

A Flask and server-sent-events application for sequentially checking IPO allotment status from the Link Intime registrar.

## Local development

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python app.py
```

Open `http://127.0.0.1:5000`.

## Deployment

This application requires a Python server because it streams live SSE results and calls registrar endpoints. GitHub Pages alone cannot run the Flask backend. Deploy this repository to Render, Railway, Azure App Service, or another Python-compatible host.

Render can import `render.yaml` directly.

## Data privacy

`pans.csv` is ignored by Git. PAN and applicant values are masked in the interface and export flow.
