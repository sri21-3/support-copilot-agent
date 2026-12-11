# Support Copilot — Autonomous IT Incident Triage & Runbook Resolution Agent

A Windows 11 desktop AI support assistant and CLI tool built with **LangGraph**, **Groq LLMs**, **FAISS**, **CustomTkinter**, and **SQLite**. It helps end users troubleshoot computer/app issues (via text or screenshots), install/uninstall/update Windows software with `winget`, draft escalation emails in Gmail, and lets enterprise IT teams upload internal Markdown runbooks directly into the local vector database.

---

## Features

- **Modern Chatbot Desktop App (`desktop_app.py`)**
  - Conversational CustomTkinter UI with Dark/Light mode, live sidebar status, quick-prompt chips, and inline action buttons.
  - Supports pasting screenshots from the clipboard (`Win+Shift+S`) or uploading image files with OCR extraction via `pytesseract` + `Pillow`.
  - Scope guardrails (`agent/guardrails.py`) route requests between IT troubleshooting, software install/uninstall, Windows updates, and out-of-scope prompts.
- **Enterprise IT Knowledge Base (`rag/`)**
  - Upload `.md` / `.txt` runbooks or author Markdown runbooks directly in the **IT Knowledge Base** tab.
  - Automatically chunks and embeds runbooks using `sentence-transformers/all-MiniLM-L6-v2` into a local **FAISS** vector store (`data/local_vectorstore`), refreshing the in-memory retriever cache immediately.
- **Windows Software & Update Management (`chatbot/rag_chat.py`)**
  - Uses `winget` with header-offset table parsing, already-installed detection, and automatic Windows UAC elevation fallback (`Start-Process winget -Verb RunAs`) when admin rights are required.
  - Lets users inspect available updates and selectively install approved updates.
- **Past Records & Cumulative Issue Metrics (`storage/sqlite_store.py`)**
  - Stores at most the **10 most recent** incident records (`MAX_STORED_INCIDENTS = 10`) in SQLite.
  - Tracks cumulative **all-time issues solved**, **total issues logged**, **issue name**, and **issue type** (`App`, `Network`, `System`, `Configuration`) in `issue_stats`.
- **LangGraph CLI Workflow (`app.py`, `agent/graph.py`)**
  - Human-in-the-loop `StateGraph` with SQLite checkpointing (`data/checkpoints.db`) and interrupts before issue confirmation and resolution outcome routing.
- **Gmail Escalation & Resolution Drafts (`agent/gmail_service.py`)**
  - Generates structured tech-team escalation or resolution emails, copies the draft to the clipboard, and opens Gmail compose in the browser.

---

## Project Structure

```text
support-copilot-agent/
├── app.py                     # CLI assistant powered by LangGraph
├── desktop_app.py             # Modern CustomTkinter chatbot desktop app
├── build_windows_exe.ps1      # PyInstaller build script + Windows 11 installer generator
├── requirements.txt           # Python dependencies
├── config/
│   └── settings.py            # Paths, frozen-exe AppData handling, and user config
├── agent/
│   ├── diagnostics.py         # Screenshot OCR & safe read-only OS diagnostics
│   ├── gmail_service.py       # LLM email drafting & Gmail compose helper
│   ├── graph.py               # LangGraph workflow with SqliteSaver checkpoints
│   ├── guardrails.py          # Request scope classifier & plain-language sanitization
│   ├── nodes.py               # LangGraph nodes
│   └── state.py               # IncidentState TypedDict schema
├── chatbot/
│   └── rag_chat.py            # KB classification, auto-remediation, and winget actions
├── rag/
│   ├── ingest.py              # Markdown loading, chunking, and FAISS indexing
│   ├── kb_updater.py          # Online snippet search + Markdown KB generation
│   └── retriever.py           # Cached FAISS vectorstore retrieval
├── storage/
│   └── sqlite_store.py        # SQLite incidents (max 10), issue_stats, and chat history
├── watcher/
│   └── error_listener.py      # Log file watcher and incident payload builder
└── data/
    ├── kb_docs/               # Markdown troubleshooting runbooks
    └── local_vectorstore/     # Persisted FAISS index
```

---

## Setup (Development)

1. **Install dependencies**:
   ```powershell
   pip install -r requirements.txt
   ```
2. **Optional OCR prerequisite (for screenshots)**:
   - Install [Tesseract OCR for Windows](https://github.com/UB-Mannheim/tesseract/wiki) if you want text extraction from pasted/uploaded screenshots.
3. **Configure API key & settings**:
   - Either set `GROQ_API_KEY` in `.env` (or open **Settings** inside the desktop app to save your Groq API key, model name, and tech team email to `%APPDATA%\SupportCopilot\user_config.json`).
4. **Build the local FAISS knowledge base (optional if `data/local_vectorstore` already exists)**:
   ```powershell
   python -m rag.ingest
   ```
5. **Run the app**:
   - **Desktop Chatbot App**:
     ```powershell
     python desktop_app.py
     ```
   - **CLI App**:
     ```powershell
     python app.py
     ```

---

## Building & Installing on Windows 11

To package the desktop app as a standalone Windows 11 executable:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\build_windows_exe.ps1
```

This creates:
- `dist\SupportCopilot\SupportCopilot.exe` — Standalone Windows 11 application
- `dist\Install-SupportCopilot.bat` — One-click Windows 11 installer

### Installing on Any Windows 11 Desktop
1. Copy the `dist\SupportCopilot` folder and `dist\Install-SupportCopilot.bat` to the target Windows 11 PC.
2. Double-click `Install-SupportCopilot.bat` to install to `%LOCALAPPDATA%\Programs\SupportCopilot` and create **Support Copilot** shortcuts on the Desktop and Start Menu.
3. Launch **Support Copilot** and enter your Groq API key and tech team email in **Settings**.
