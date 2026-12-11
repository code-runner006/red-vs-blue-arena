# Arena UI — foundation

Run from the repository root with the existing virtual environment active.

```powershell
python -m pip install --dry-run -r requirements-ui.txt
python -m pip install -r requirements-ui.txt
python -m pip check
python -m pytest tests/test_ui_services.py -q
python -m streamlit run ui/app.py
```

Open http://127.0.0.1:8501 if the browser does not open automatically. Ctrl+C stops the server. OmniRoute is not required for this stage. The original root app.py is unchanged.

Overview uses the validated benchmark dataset and counts local report files. Settings checks installed versions and presence of configuration, not service connectivity. No secrets, raw fixtures or held-out prompts are displayed. No live execution or uploads are performed. The other navigation pages are explicitly marked as pending.

If dependency resolution fails, stop and inspect the conflict rather than forcing installation. Streamlit configuration binds the server to localhost. Do not expose this development UI publicly.
