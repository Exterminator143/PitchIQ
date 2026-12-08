# Deploy PitchIQ to Render

1. Push the project source to a GitHub repository with `render.yaml` at its root. Keep local environment files and datasets excluded by `.gitignore`.
2. In the Render dashboard, create a Blueprint and connect the GitHub repository. Review the paid Starter service and the persistent disk before applying.
3. Enter your existing Gemini key as `GEMINI_API_KEY`. Choose a strong, separate `PITCHIQ_DEMO_PASSWORD`.
4. Open the deployed HTTPS URL. Sign in as `demo` with the password you set in Render.
5. In Data Hub, upload your original `E0.csv` to populate the hosted service. The disk starts empty and keeps uploaded datasets across restarts. If you prefer the named default season, run `python scripts/download_data.py` in the Render service shell, with `data/raw/E0.csv` present if the source download fails.
6. Verify that the season shows 380 matches and 20 clubs. Ask the Analyst which five teams scored the most goals and open the executed SQL.

The service stores DuckDB files on its persistent disk. Saved analyses and dashboards stay in the browser. Render receives the Gemini key only as a backend secret. The Blueprint uses paid storage and compute; review the total in Render before approving.

