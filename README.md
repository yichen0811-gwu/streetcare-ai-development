# StreetCare Outreach Companion

A local-first guided outreach interaction log. The backend controls the required questionnaire and conditional help-request workflow; an optional Ollama model handles open conversation after the form is complete.

## Run locally

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Open <http://127.0.0.1:8000>. Interactive API documentation is at <http://127.0.0.1:8000/docs>.

Complete English integration documentation: [`docs/API_INTEGRATION.md`](docs/API_INTEGRATION.md)

The questionnaire works without an AI model. Sessions are stored as local JSON files under `data/` and are excluded from Git.

## Optional Ollama integration

Ollama is enabled from the first workflow question, not only after the questionnaire. The backend selects the required field and conditional branch; Qwen turns it into a natural conversational message. After installing Ollama and downloading a model:

```bash
ollama pull qwen3:4b-instruct
./run_local.sh
```

The default is the non-thinking `qwen3:4b-instruct`, which is better suited to short conversational turns. A remote GPU deployment can later set `OLLAMA_URL` and use a larger model without changing the workflow.

For good response speed on an 8 GB M1, fixed workflow questions use the curated conversational wording in `questionnaire.json` and appear immediately. Ollama stays loaded for 30 minutes and handles open conversation. On a faster GPU, set `OLLAMA_DYNAMIC_QUESTIONS=1` to let the model generate a fresh transition before every fixed question.

## Configuration

Edit `questionnaire.json` to change prompts, choices, required fields, or conditional questions. Each saved session records the questionnaire version.

## Public demo mode

Public demo mode keeps sessions in bounded memory instead of writing them to `data/`, disables API documentation, adds API rate limiting, and shows a warning not to enter real information.

```bash
PUBLIC_DEMO_PASSWORD='choose-a-demo-password' ./run_public_demo.sh
cloudflared tunnel --url http://127.0.0.1:8001
```

The generated `trycloudflare.com` URL is temporary and works only while this computer, Ollama, the API, and the tunnel are running. Quick Tunnels are for development demos, not production hosting.

## Streamlit Community Cloud with Ollama Qwen

The complete Streamlit version lives in `streamlit_app.py`. It keeps the questionnaire, conditional workflow, Qwen-assisted question transitions and answer validation, summary, and open conversation in one cloud-hosted app.

1. Push this repository to GitHub.
2. At [Streamlit Community Cloud](https://share.streamlit.io/), create an app and select `streamlit_app.py` as the entrypoint.
3. Create an API key in your Ollama account.
4. In the Streamlit app's **Advanced settings > Secrets**, add:

```toml
DEMO_PASSWORD = "a-password-to-share-with-testers"
OLLAMA_API_KEY = "your-ollama-api-key"
OLLAMA_URL = "https://ollama.com"
OLLAMA_MODEL = "gpt-oss:20b"
```

Use a model name that is available to your Ollama Cloud account. `gpt-oss:20b` works with the basic account used to verify this demo. The key stays in Streamlit Secrets and must never be committed. If the Ollama settings are omitted, the deterministic questionnaire still works, but AI validation and open conversation use fallback behavior.

## Current privacy model

This is an MVP, not a production data store. Do not enter real sensitive information until authentication, encryption, retention rules, audit logging, and organizational review have been added.
