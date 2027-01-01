# Motivational Companion

Talk through something hard, by voice or by typing, in your own language. You bring your own Google Gemini or OpenAI key and choose from the voice models it can use.

It is an AI, not a therapist or a crisis service. If you might be in danger, call your local emergency number or find a helpline at [findahelpline.com](https://findahelpline.com/).

## Run it

You need Python 3.11 or newer and a key from [Google AI Studio](https://aistudio.google.com/apikey) or [OpenAI](https://platform.openai.com/api-keys).

```bash
python -m venv .venv
.venv\Scripts\activate            # Windows
source .venv/bin/activate         # macOS, Linux
pip install -r backend/requirements.txt
python run.py
```

The website opens at http://localhost:8000, where you can hear the voices without a key. Press **Start talking** for the app: choose a provider, paste your key, choose a voice model, and tap a voice to hear it.

Use `python run.py --port 8080` for another port, or `--reload` while changing code.

## What happens to your key and your words

- Your key stays in the browser tab until you close it. The server passes it to your provider and doesn't save or log it.
- Your talks are saved only in your browser, where you can delete them.
- Google or OpenAI receives what you say, answers it, checks it for signs of risk, and bills you.

## Put it online

Microphones need HTTPS, which the included setup provides. On a server with Docker and a domain pointing to it:

```bash
export DOMAIN=companion.example.com METRICS_TOKEN=$(openssl rand -hex 24)
docker compose -f deploy/docker-compose.yml up -d --build
```

This runs two copies of the app, enough for about 40 calls at once. It needs Docker Compose 2.23 or newer. Read [operations](docs/high-level-design.md#8-operations) before updating it.

## If something goes wrong

| What you see | Try |
|---|---|
| "didn't accept this key" | Copy the whole key again and check the right provider is chosen |
| "out of credit or over its limit" | Wait a minute, choose another model, or check billing with your provider |
| "The microphone is blocked" | Allow it in the browser's site settings. Away from localhost the page must use https |
| It hears itself | Use headphones |

## Documentation

| Document | For |
|---|---|
| [High-level design](docs/high-level-design.md) | Requirements, capacity, architecture, reliability |
| [Low-level design](docs/low-level-design.md) | API, call protocol, modules, settings |
| [Use cases](docs/use-cases.md) | What people do, step by step |
| [AI safety design](docs/ai-safety-design.md) | Prompts, guardrails, attacks, results |
| [Product](docs/PRODUCT.md) and [Design](docs/DESIGN.md) | Who it is for, how it looks |

Mona Sans by GitHub and Anek by Ek Type, both SIL Open Font License. Icons by Lucide. Product names and logos are trademarks of their owners.
