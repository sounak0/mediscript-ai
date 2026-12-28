# MediScribe AI

MediScribe AI is a teleconsultation prototype. A patient joins a waiting room, a doctor starts a video call, and both participants can consent to English transcription. The doctor can write notes, review optional AI drafts and approve a downloadable patient summary.

**Use fictional data only.** The local demo works without API keys. Optional AI drafting sends transcript text to an external provider.

## Quick start

You need Git, Docker with Compose v2 or later, and Bash or Zsh with OpenSSL and curl. Docker runs the application, PostgreSQL and Redis. You can skip installing Python, Node.js and uv on your computer for this walkthrough.

- **Linux** — Start Docker Engine with the Compose plugin.
- **macOS** — Start Docker Desktop.
- **Windows** — Enable Docker Desktop integration for your WSL 2 distribution. Run all commands inside its Linux terminal, starting in your home directory.

### 1. Clone the repository

```bash
git clone https://github.com/sounak0/mediscript-ai.git
cd mediscript-ai
docker compose version
docker info >/dev/null
```

Run the remaining commands from this directory. If Docker reports a connection error, start Docker and retry before continuing.

### 2. Create local credentials and start the app

```bash
sh scripts/init-env.sh
docker compose up -d --build
docker compose ps
```

The script creates a private `.env` from `.env.example` and generates the database password, JWT secret and demo password. Keep this file private and retain it when reusing the database. The backend applies migrations automatically.

The first build needs internet access. The transcription worker also downloads the English Whisper model in the background. You can sign in and use manual notes while it loads.

### 3. Wait for the API

```bash
for attempt in {1..30}; do
  if curl -fs http://localhost:8000/health/ready; then break; fi
  echo "Waiting for the API ($attempt/30)..."
  sleep 2
done
```

Continue when the response shows `status` as `ok` and both `postgres` and `redis` as `true`. If the command runs out of retries, see [Troubleshooting](#troubleshooting).

### 4. Create the demo accounts

Run this before your first login. It loads fictional appointments and passes the generated password to the seed process.

```bash
export DEMO_PASSWORD="$(sed -n 's/^DEMO_PASSWORD=//p' .env)"
docker compose exec -T -e DEMO_PASSWORD backend python -m app.seed
unset DEMO_PASSWORD
```

You can repeat this step to refresh the schedule for today. Existing accounts keep their original passwords.

### 5. Sign in

Open [the login page](http://localhost:5173/login). Choose a role and enter the value of `DEMO_PASSWORD` from your local `.env` file.

| Role | Email |
| --- | --- |
| Doctor | `doctor1@example.test` |
| Patient | `patient09@example.test` |
| Admin reviewer | `admin@example.test` |

## Try a consultation

1. Sign in as the doctor and find **Mira Kapoor** in Appointments.
2. Open a private browser window so the two accounts have separate sessions. Sign in as the patient and choose **Join consultation**. Use headphones if both windows share a computer.
3. In the doctor window, choose **Start consultation** after the patient joins. For transcription, both participants must consent. Speak in English, pause and check **Live Transcript**.
4. Write a fictional note under **Clinical Notes**. Wait for **All changes saved**, then choose **End consultation**. The doctor can review and approve the summary before the patient downloads it.

## Optional AI features

- **Local transcription** uses CPU by default with six threads and the `medium.en` model. The first download needs disk space and loading the model uses additional RAM. See [CPU test results](docs/progress.md#mediumen-cpu-verification) for a tested configuration.
- **AI drafting** requires a provider key. For Groq, set `GROQ_API_KEY` in `.env` and run `docker compose up -d backend`. See [assisted documentation](docs/development.md#assisted-documentation) for consent and provider settings.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| API stays unavailable | Run `docker compose ps` and `docker compose logs --tail 50 backend`. Check [system status](http://localhost:5173/status). |
| A port is in use | Change `FRONTEND_PORT` (5173), `BACKEND_PORT` (8000), `POSTGRES_PORT` (15432) or `REDIS_PORT` (16379) in `.env`. Run `docker compose up -d` and use the new ports in URLs. |
| Login fails | Confirm step 4 completed in development mode. Use the original demo password for an existing database. Open the app via `localhost` consistently. |
| The call works but transcription is missing | Check both participants’ consent and run `docker compose logs --tail 30 worker`. API readiness does not check the model. |
| Both windows show the same user | Use a normal window and a private window or two separate browser profiles. |

## Stop and restart

Run `docker compose down` to stop the demo and preserve the database and model cache. Run `docker compose up -d` to restart it. Add `--build` after source changes. Avoid `down -v` unless you intend to delete the stored data and model cache.

## Developer resources

- [Tests, native development and detailed demo walkthroughs](docs/development.md)
- [Architecture](docs/architecture.md) and [consultation flow](docs/consultation-flow.md)
- [API documentation](http://localhost:8000/docs) while the backend is running
- [Development milestones](docs/progress.md) and [contributor guidance](AGENTS.md)
