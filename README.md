# Support Copilot — Autonomous IT Incident Triage & Runbook Resolution Agent

A **FastAPI Web App & installable Progressive Web App (PWA)** (plus CLI tool) built with **LangGraph**, **Groq LLMs**, **FAISS**, and **SQLite**. It helps end users troubleshoot computer/app issues (via text or screenshots), install/uninstall/update Windows software with `winget`, draft escalation emails in Gmail, and lets enterprise IT teams upload internal Markdown runbooks directly into the local vector database.

---

## Features

- **Modern Chatbot Web App & PWA (`web_app.py`, `web/`)**
  - Conversational web UI with Dark/Light mode, live status indicator, quick-prompt chips, and inline action buttons.
  - Installable as a standalone Windows 11 PWA from Microsoft Edge or Google Chrome.
  - Supports pasting screenshots (`Ctrl+V`) or uploading image files with OCR extraction via `pytesseract` + `Pillow`.
  - Scope guardrails (`agent/guardrails.py`) route requests between IT troubleshooting, software install/uninstall, Windows updates, and out-of-scope prompts.
- **Enterprise IT Knowledge Base (`rag/`)**
  - Upload `.md` / `.txt` runbooks or author Markdown runbooks directly in the **IT Knowledge Base** tab.
  - Automatically chunks and embeds runbooks using `sentence-transformers/all-MiniLM-L6-v2` into a local **FAISS** vector store (`data/local_vectorstore`), refreshing the in-memory retriever cache immediately.
- **Windows Software & Update Management (`chatbot/rag_chat.py`)**
  - Uses `winget` with header-offset table parsing, already-installed detection, interactive fallback, and Windows UAC elevation when admin rights are required.
  - Lets users inspect available updates and selectively install approved updates.
- **Past Records & Cumulative Issue Metrics (`storage/sqlite_store.py`)**
  - Stores at most the **10 most recent** incident records (`MAX_STORED_INCIDENTS = 10`) in SQLite.
  - Tracks cumulative **all-time issues solved**, **total issues logged**, **issue name**, and **issue type** (`App`, `Network`, `System`, `Configuration`) in `issue_stats`.
- **LangGraph CLI Workflow (`app.py`, `agent/graph.py`)**
  - Human-in-the-loop `StateGraph` with SQLite checkpointing (`data/checkpoints.db`).
- **Gmail Escalation & Resolution Drafts (`agent/gmail_service.py`)**
  - Generates structured tech-team escalation or resolution emails, copies the draft to the clipboard, and opens Gmail compose in the browser.

---

## Project Structure

```text
support-copilot-agent/
├── app.py                       # CLI assistant powered by LangGraph
├── native_app.py                # Native Windows 11 WebView2 launcher (pywebview)
├── build_installer.ps1          # Builds SupportCopilot.msi (WiX) & SupportCopilot-Setup.exe
├── installer.wxs                # WiX v7 MSI installer definition
├── installer.iss                # Inno Setup installer definition
├── backend/                     # FastAPI backend server (main.py)
├── frontend/                    # Futuristic Web & PWA frontend + auto-backend launcher (launch.py)
├── requirements.txt             # Python dependencies
├── config/
│   └── settings.py              # Paths and user config
├── agent/
│   ├── diagnostics.py           # Screenshot OCR & safe read-only OS diagnostics
│   ├── gmail_service.py         # LLM email drafting & Gmail compose helper
│   ├── graph.py                 # LangGraph workflow with SqliteSaver checkpoints
│   ├── guardrails.py            # Request scope classifier & plain-language sanitization
│   ├── nodes.py                 # LangGraph nodes
│   └── state.py                 # IncidentState TypedDict schema
├── chatbot/
│   └── rag_chat.py              # KB classification, auto-remediation, and winget actions
├── rag/
│   ├── ingest.py                # Markdown loading, chunking, and FAISS indexing
│   ├── kb_updater.py            # Online snippet search + Markdown KB generation
│   └── retriever.py             # Cached FAISS vectorstore retrieval
├── storage/
│   └── sqlite_store.py          # SQLite incidents (max 10), issue_stats, and chat history
├── watcher/
│   └── error_listener.py        # Log file watcher and incident payload builder
└── data/
    ├── kb_docs/                 # Markdown troubleshooting runbooks
    └── local_vectorstore/       # Persisted FAISS index
```

---

## Setup & Running

1. **Install dependencies**:
   ```powershell
   pip install -r requirements.txt
   ```
2. **Optional OCR prerequisite (for screenshots)**:
   - Install [Tesseract OCR for Windows](https://github.com/UB-Mannheim/tesseract/wiki) if you want text extraction from pasted/uploaded screenshots.
3. **Configure API key & settings**:
   - Set `GROQ_API_KEY` in `.env`, or open **Settings** inside the web app to save your Groq API key, model name, and tech team email to `%APPDATA%\SupportCopilot\user_config.json`.
4. **Build the local FAISS knowledge base (optional if `data/local_vectorstore` already exists)**:
   ```powershell
   python -m rag.ingest
   ```
5. **Run as a Native Windows 11 App (Recommended)**:
   ```powershell
   python native_app.py
   ```
   Opens the futuristic UI inside a native Windows 11 WebView2 window (`pywebview`) with an instant loading screen while the local FastAPI backend and FAISS knowledge base warm up in the background.

6. **Run in Browser / PWA Mode**:
   ```powershell
   python -m frontend
   ```
   Automatically starts the FastAPI backend (`backend/main.py`) on `http://127.0.0.1:8000` and opens the futuristic frontend in your browser. Click **Install Support Copilot** in Edge/Chrome's address bar (or **⬇ Install Windows PWA** in the sidebar) to install it as a Windows 11 PWA.

7. **Run the CLI App (optional)**:
   ```powershell
   python app.py
   ```

---

## Enterprise Windows 11 Packaging (`.msi` & Setup `.exe`)

To package `native_app.py` (including `backend/`, `frontend/`, `kb_docs`, `local_vectorstore`, and Python) for Windows 11 devices **without Python installed**:

### Prerequisites (Build Machine Only)
- [WiX Toolset CLI](https://wixtoolset.org/) (`winget install WiXToolset.WiXCLI`) for `SupportCopilot.msi`
- *(Optional)* [Inno Setup 6](https://jrsoftware.org/isinfo.php) (`winget install JRSoftware.InnoSetup`) for `SupportCopilot-Setup.exe`

### Build the Installers
```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\build_installer.ps1
```
This outputs:
- `dist\SupportCopilot.msi` — Enterprise Windows Installer (for Microsoft Intune, SCCM, GPO, or interactive install)
- `dist\SupportCopilot-Setup.exe` — Per-user Windows Setup wizard

### Enterprise Silent Deployment (`.msi`)
- **Silent install** (installs to `C:\Program Files\SupportCopilot`, creates Desktop & Start Menu shortcuts):
  ```powershell
  msiexec /i SupportCopilot.msi /qn
  ```
- **Silent uninstall**:
  ```powershell
  msiexec /x SupportCopilot.msi /qn
  ```
- Each user's Groq API key, SQLite records, and Enterprise Knowledge Base runbooks are stored per-user in `%APPDATA%\SupportCopilot`, so standard (non-admin) users can run the app cleanly after IT deploys the `.msi`.
