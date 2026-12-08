# Deploy PitchIQ on Render Free

1. Open the PitchIQ **Web Service** in Render. Select **Docker**, the Git branch containing the update, a blank Root Directory, and **Dockerfile Path** `./Dockerfile.render`. Leave the Docker command override blank.
2. Keep the Gemini API key in the Environment settings. The private sample mode also requires a demo password.
3. If the Git integration has not deployed the update, select **Manual Deploy → Deploy latest commit**.
4. Check that `/api/health` reports `"uploads_only": true`. Open **Data Hub** and confirm it starts empty on a fresh instance. Upload a CSV and confirm that it appears in the dataset selector.

Without private sample mode, the hosted app starts with an empty catalog. It skips startup downloads and ignores the old seed files.

## Enable the five private sample datasets

The five-dataset mode protects the site with demo authentication. Give credentials only to viewers authorized to access the sample data.

1. Link the service to the Git branch containing this change and keep Dockerfile Path set to ./Dockerfile.render.
2. Create three Render Environment Groups. Add one Secret File per group using these exact names: pitchiq-five-seed-1.txt, pitchiq-five-seed-2.txt, and pitchiq-five-seed-3.txt. Paste the contents of the corresponding prepared local text files. Each group stays below Render's 1 MB limit. Link the three groups to this service.
3. Under Environment, set PITCHIQ_DEFAULT_DATASETS to private-five. Keep GEMINI_API_KEY in the service environment. Set PITCHIQ_DEMO_PASSWORD to a password for authorized viewers.
4. When approved, select Manual Deploy > Deploy latest commit. Sign in as demo, then open Data Hub and wait for five ready datasets. Use the top-right Sample datasets group to select data for Ask AI. To check the combined European sample, open Team Stats and choose a competition.

The manifest in backend/app/seed_datasets.py accepts the supplied CSV names and the documented alternate names. Each CSV is limited to 10 MiB uncompressed and each encoded part to 900,000 bytes. To regenerate the parts, base64-encode a flat ZIP of the five CSVs and split the encoded text into three ordered parts. Keep the ZIP and parts private. The five-dataset mode runs no provider downloads. Existing user-uploaded databases on the same storage are preserved. Render Free may replace its filesystem during deployment or restarts.

Render Free uses ephemeral storage. Keep original copies of uploaded CSVs so they can be uploaded again after an instance replacement. Local source acquisition remains documented in [the dataset inventory](DATASET_INVENTORY.md).

## Verify a fresh container

```sh
docker build -f Dockerfile.render -t pitchiq-upload-demo .
docker run --rm --memory=512m --cpus=0.5 -p 10000:10000 pitchiq-upload-demo
```

`curl -fsS http://localhost:10000/api/health` should report `uploads_only: true`. Both `curl -fsS http://localhost:10000/api/datasets` and the Data Hub selector should show an empty catalog before the first upload.
