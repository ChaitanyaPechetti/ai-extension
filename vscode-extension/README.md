# VS Code Extension: Ollama Chat (Local)

Chat with your local FastAPI → Ollama service from inside VS Code, with optional streaming.

## Prereqs

- FastAPI service running (default `http://localhost:8000`) with CORS enabled (already added in this repo).
- Node.js >= 18 (for building the extension).
- `npm` available.

## Install & run (development)

```bash
cd vscode-extension
npm install
npm run build
```

Then in VS Code:
- Open the `vscode-extension` folder.
- Press `F5` (or `Run and Debug`) to launch an Extension Development Host.
- Run the command “Ollama Chat: Open Panel”.

## Settings

- `ollamaChat.apiBaseUrl` (default `http://localhost:8000`)
- `ollamaChat.model` (default `llama3`)
- `ollamaChat.defaultStream` (default `false`)

## Usage

1) Open the command palette → “Ollama Chat: Open Panel”.  
2) Enter your prompt, adjust model/stream as needed, click Send.  
3) For streaming, check “Stream” — tokens will appear incrementally.

## Packaging (optional)

If you want a VSIX, install `vsce` globally and run:
```bash
npm install -g @vscode/vsce
vsce package
```

