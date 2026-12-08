# Deploy PitchIQ on Render Free

1. In the Render dashboard, open the existing **Web Service**. Use **Docker**, the branch containing this update, a blank Root Directory, and **Dockerfile Path** `./Dockerfile.render`. Leave the Docker command override blank so the image starts the hosted app. For a new service, the repository's Blueprint uses the Free plan.
2. Keep `GEMINI_API_KEY` and `PITCHIQ_DEMO_PASSWORD` in the service's Environment settings. Use the Free instance type with default single-worker startup.
3. Choose **Manual Deploy → Deploy latest commit** if the update has not already auto-deployed. Open the HTTPS URL and sign in as `demo` with your configured demo password.
4. Open **Data Hub**. The Default demo datasets panel updates as each provider import finishes. The same datasets appear in the global selector, AI Analyst and Tactical Analysis. Test the StatsBomb World Cup 2022 event heatmap and then select Metrica or SkillCorner for tracking.

Render Free storage is ephemeral. A new instance restores the built-in demo catalog from provider sources. Keep a copy of any CSV you upload if you want to reuse it. Initialization runs sequentially after the web server starts. Existing validated defaults are reused, and an unavailable source leaves the other datasets and CSV uploads available. Restart the service to retry failed sources.

The default catalog includes the five-match World Cup 2022 scope and the existing one-match World Cup 2018, Euro 2024, La Liga, and Champions League demos, plus 100-frame samples from Metrica and SkillCorner. Preserve the provider acknowledgements linked in [the dataset inventory](DATASET_INVENTORY.md). The hosted StatsBomb imports skip optional 360 freeze frames to keep cold starts bounded. Existing local imports retain those observations. Raw data and database files are excluded from Git and the Docker build.

## Premier League 2023/24

Football-Data.co.uk limits automated use for AI products. If the provider has granted permission for this hosted use, set `PITCHIQ_ENABLE_EPL_DOWNLOAD=1` in the Render service's Environment settings and redeploy. The original season importer will then download the source directly and verify all 380 matches and 20 clubs before registration. A valid season already on the instance is reused. The local import workflow remains in the README. [Football-Data.co.uk usage terms](https://football-data.co.uk/data.php).

## Clean container verification

Run these commands from the repository root. Use a disposable local password for this test.

```sh
docker build -f Dockerfile.render -t pitchiq-restore .
docker run --rm --memory=512m --cpus=0.5 -e PITCHIQ_DEMO_PASSWORD=local-smoke-test -p 10000:10000 pitchiq-restore
```

In a second terminal, check `curl -fsS http://localhost:10000/api/health` and `curl -fsS -u demo:local-smoke-test http://localhost:10000/api/datasets/initialization`. After the provider jobs finish, list the datasets using `curl -fsS -u demo:local-smoke-test http://localhost:10000/api/datasets`. The image starts with an empty data directory.

## Restore your private CSVs on Render Free

Add the two prepared seed files as Render Secret Files in **two separate Environment Groups**. Name the files exactly `pitchiq-seed-1.txt` and `pitchiq-seed-2.txt`, with one file in each group. Paste each text file's full contents into its group's secret file entry. Link both groups to the PitchIQ web service, then choose **Manual Deploy → Deploy latest commit**. Both files are read from `/etc/secrets` at runtime.

Data Hub lists the restored CSVs as defaults. The seed files stay in Render configuration, so every new instance can rebuild the datasets. Keep both parts private and outside Git. For local testing, enable `PITCHIQ_INITIALIZE_DATASETS=1` and point `PITCHIQ_SEED_DIR` to the folder containing both parts.
