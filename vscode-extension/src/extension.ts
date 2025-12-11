import * as vscode from "vscode";

type WebConfig = {
    baseUrl: string;
    model: string;
    defaultStream: boolean;
};

export function activate(context: vscode.ExtensionContext) {
    let panel: vscode.WebviewPanel | undefined;

    const openPanel = () => {
        if (panel) {
            panel.reveal(vscode.ViewColumn.Beside);
            return panel;
        }
        const cfg = vscode.workspace.getConfiguration("ollamaChat");
        const baseUrl = cfg.get<string>("apiBaseUrl", "http://localhost:5000");
        const model = cfg.get<string>("model", "tinyllama");
        const defaultStream = cfg.get<boolean>("defaultStream", false);

        panel = vscode.window.createWebviewPanel(
            "ollamaChat",
            "Ollama Chat",
            vscode.ViewColumn.Beside,
            {
                enableScripts: true,
                retainContextWhenHidden: true,
            }
        );

        panel.onDidDispose(() => {
            panel = undefined;
        });

        panel.webview.html = getWebviewContent(panel.webview, {
            baseUrl,
            model,
            defaultStream,
        });
        return panel;
    };

    const disposableOpen = vscode.commands.registerCommand(
        "ollama-chat.openChat",
        () => {
            openPanel();
        }
    );

    const disposableSummarize = vscode.commands.registerCommand(
        "ollama-chat.summarizeSelection",
        () => {
            const p = openPanel();
            const editor = vscode.window.activeTextEditor;
            const selection = editor
                ? editor.document.getText(editor.selection)
                : "";
            const prompt = selection
                ? `Summarize in at least 5 bullet points:\n${selection}`
                : "Summarize in at least 5 bullet points:\n";
            p.webview.postMessage({ type: "prefillPrompt", prompt });
        }
    );

    context.subscriptions.push(disposableOpen, disposableSummarize);
}

export function deactivate() {
    // no-op
}

function getWebviewContent(
    webview: vscode.Webview,
    config: WebConfig
): string {
    const nonce = getNonce();
    const configJson = JSON.stringify(config);

    return `<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src ${webview.cspSource} https:; script-src 'nonce-${nonce}'; style-src 'nonce-${nonce}'; connect-src *;">
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Ollama Chat</title>
  <style nonce="${nonce}">
    body { font-family: sans-serif; padding: 12px; color: #e5e5e5; background: #1e1e1e; }
    .row { margin-bottom: 10px; display: flex; gap: 8px; align-items: center; }
    label { min-width: 70px; }
    input[type="text"] { flex: 1; padding: 6px; background: #2a2a2a; color: #e5e5e5; border: 1px solid #444; }
    textarea { width: 100%; min-height: 120px; padding: 8px; background: #2a2a2a; color: #e5e5e5; border: 1px solid #444; resize: vertical; }
    button { padding: 8px 12px; background: #0e639c; color: white; border: none; cursor: pointer; }
    button:disabled { opacity: 0.6; cursor: not-allowed; }
    .output { white-space: pre-wrap; background: #111; border: 1px solid #444; padding: 10px; min-height: 120px; margin-top: 10px; }
    .status { font-size: 12px; color: #c5c5c5; margin-bottom: 6px; }
  </style>
</head>
<body>
  <div class="row">
    <label for="model">Model</label>
    <input id="model" type="text" value="${config.model}" />
  </div>
  <div class="row">
    <label for="stream">Stream</label>
    <input id="stream" type="checkbox" ${config.defaultStream ? "checked" : ""} />
    <span style="font-size: 12px; color: #c5c5c5;">Receive tokens as they arrive</span>
  </div>
  <div class="row">
    <label for="prompt">Prompt</label>
  </div>
  <textarea id="prompt" placeholder="Ask something..."></textarea>
  <div class="row">
    <button id="send">Send</button>
    <button id="summarize">Summarize (5 bullets)</button>
    <span class="status" id="status"></span>
  </div>
  <div class="output" id="output"></div>

  <script nonce="${nonce}">
    const config = ${configJson};

    const promptEl = document.getElementById("prompt");
    const modelEl = document.getElementById("model");
    const streamEl = document.getElementById("stream");
    const sendBtn = document.getElementById("send");
    const summarizeBtn = document.getElementById("summarize");
    const outputEl = document.getElementById("output");
    const statusEl = document.getElementById("status");

    function setStatus(text) {
      statusEl.textContent = text || "";
    }

    function append(text, replace = false) {
      if (replace) {
        outputEl.textContent = text;
      } else {
        outputEl.textContent += text;
      }
    }

    async function sendChat() {
      const prompt = (promptEl.value || "").trim();
      if (!prompt) {
        setStatus("Prompt is required.");
        return;
      }
      const model = (modelEl.value || "").trim() || config.model;
      const stream = !!streamEl.checked;
      setStatus("Sending...");
      sendBtn.disabled = true;
      outputEl.textContent = "";

      const body = { prompt, model, stream };
      try {
        const resp = await fetch(config.baseUrl.replace(/\\/$/, "") + "/prompt", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        });

        if (!resp.ok) {
          const errText = await resp.text();
          throw new Error(errText || resp.statusText);
        }

        if (stream) {
          const reader = resp.body.getReader();
          const decoder = new TextDecoder();
          let buffer = "";
          while (true) {
            const { value, done } = await reader.read();
            if (done) break;
            buffer += decoder.decode(value, { stream: true });
            append(buffer, true);
          }
          append(decoder.decode(), true);
        } else {
          const json = await resp.json();
          append(json.reply ?? JSON.stringify(json, null, 2), true);
        }
        setStatus("Done.");
      } catch (err) {
        append("Error: " + (err?.message || err), true);
        setStatus("Failed.");
      } finally {
        sendBtn.disabled = false;
      }
    }

    sendBtn.addEventListener("click", sendChat);
    promptEl.addEventListener("keydown", (e) => {
      if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) {
        sendChat();
      }
    });

    summarizeBtn.addEventListener("click", () => {
      const current = promptEl.value || "";
      promptEl.value = "Summarize in at least 5 bullet points:\\n" + current;
      sendChat();
    });

    // Handle messages from extension (prefill prompt)
    window.addEventListener("message", (event) => {
      const msg = event.data;
      if (msg?.type === "prefillPrompt" && msg.prompt) {
        promptEl.value = msg.prompt;
        promptEl.focus();
      }
    });
  </script>
</body>
</html>`;
}

function getNonce() {
    const possible =
        "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789";
    let text = "";
    for (let i = 0; i < 32; i++) {
        text += possible.charAt(Math.floor(Math.random() * possible.length));
    }
    return text;
}

