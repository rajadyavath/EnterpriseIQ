# Local model setup

EnterpriseIQ calls a loopback Ollama server only, without automatic pulls or
a hosted API. If Ollama already uses the right cache, keep its existing
configuration. Otherwise point `OLLAMA_MODELS` at your existing Ollama model
directory before starting the server.

```powershell
ollama serve
# From a different PowerShell session in the project:
& .\.venv\Scripts\python.exe -m src.llm.ollama --smoke
```

The default is `gemma2:2b` with a 4,096-token context and a bounded output.
Do not run models concurrently on a 4 GB GPU. The HTTP smoke check demonstrates
the local API and model output, not full GPU offload, answer accuracy, or an SLA.
Tests also simulate an unavailable or malformed local model. The code does
not send input to non-loopback URLs or follow HTTP redirects.
