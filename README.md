# Build Live with AI

Workshop kit from the **Manitoba AI Tech User Group (MAIT UG)** meeting on December 9, 2026, at RRC Polytech.

In one hour, attendees build a **meeting-notes assistant** on an open model running on one shared GPU: first conversation, a system prompt, a document in context, schema-guided structured output, and a small shareable web app.

## What's here

| Folder | What it is |
|---|---|
| `notebook/build-live-with-ai.ipynb` | The code-track notebook (Google Colab or any Jupyter). Works with any OpenAI-compatible API: set `BASE_URL` and `API_KEY`. |
| `samples/` | Three fictional meeting transcripts to practise on. |
| `server/` | How we served the room: vLLM on one GPU, a small key gateway with fair-use limits, and Open WebUI for the no-code track. |

## Try it at home

Run the notebook against a model on your own machine, for example with [Ollama](https://ollama.com):

```
ollama pull gpt-oss:20b
```

Then in the notebook set `BASE_URL = "http://localhost:11434/v1"` and use any text (e.g. `ollama`) as the key.

## Server (for organizers)

```
bash server/pod-setup.sh                       # one-time install, ~15 min
cd server && python make_keys.py --workspace-url https://maitug.ai/chat --notebook-url https://maitug.ai/build
bash start.sh                                  # vLLM (private), gateway :4000, Open WebUI :8080
python loadtest.py --api-url https://<POD>-4000.proxy.runpod.net/v1 --users 25
```

`make_keys.py` writes the keys and printable cards into `server/`; they are ignored by git. Never commit them.

More at [maitug.ai](https://maitug.ai).
