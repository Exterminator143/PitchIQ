# Deploy PitchIQ on Render Free

1. Open the PitchIQ **Web Service** in Render. Select **Docker**, the Git branch containing the update, a blank Root Directory, and **Dockerfile Path** `./Dockerfile.render`. Leave the Docker command override blank.
2. Keep `GEMINI_API_KEY` and `PITCHIQ_DEMO_PASSWORD` in the Environment settings. Sign in to the deployed site as `demo` with the configured password.
3. If the Git integration has not deployed the update, select **Manual Deploy → Deploy latest commit**.
4. Check that `/api/health` reports `"uploads_only": true`. After signing in, open **Data Hub** and confirm it starts empty on a fresh instance. Upload a CSV and confirm that it appears in the dataset selector.

The hosted app starts without default datasets. It skips startup downloads and private seed restoration even if old initialization settings or seed groups are still attached. You can unlink Render environment groups used exclusively for old seed files. Keep groups that supply other settings.

Render Free uses ephemeral storage. Keep original copies of uploaded CSVs so they can be uploaded again after an instance replacement. Local source acquisition remains documented in [the dataset inventory](DATASET_INVENTORY.md).

## Verify a fresh container

```sh
docker build -f Dockerfile.render -t pitchiq-upload-demo .
docker run --rm --memory=512m --cpus=0.5 -e PITCHIQ_DEMO_PASSWORD=local-smoke-test -p 10000:10000 pitchiq-upload-demo
```

`curl -fsS http://localhost:10000/api/health` should report `uploads_only: true`. Both `curl -fsS -u demo:local-smoke-test http://localhost:10000/api/datasets` and the Data Hub selector should show an empty catalog before the first upload.
