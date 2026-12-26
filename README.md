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

The dashboard is protected with HTTP Basic Auth. Set `APP_USERNAME` and `APP_PASSWORD` in Render's environment settings before deployment. The local development defaults are `admin` / `magnifico`; change the environment variables for production.

## Data privacy

`pans.csv` is ignored by Git. PAN and applicant values are masked in the interface and export flow.
