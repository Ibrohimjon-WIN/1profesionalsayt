# ARGON AGENT — Autonomous Personal AI Desktop Assistant

ARGON AGENT is a modular, portable personal AI desktop assistant built with **Python (FastAPI)**, **React + TypeScript (Vite)**, **Ollama** (local offline AI), **OpenAI-compatible Cloud AI**, **SQLite**, **Telegram Bot**, and **Electron**.

## Key Features

- **Dual Operating Modes**:
  - **OFFLINE MODE**: Runs locally with Ollama models (`Qwen 2.5`, `Qwen3`, `Llama`, `Gemma`, `DeepSeek` distilled) without internet.
  - **ONLINE MODE**: Connects to configured OpenAI-compatible Cloud AI and performs live web research.
  - Automatic internet connectivity detection with seamless fallback and conversation preservation.
- **Hardware-Aware Model Manager & Setup Wizard**:
  - Inspects RAM, CPU, GPU/VRAM, and free disk space.
  - Recommends compatible local models, downloads with live progress, switches, unloads, or removes models.
- **Secure Autonomous Computer Control**:
  - Natural-language planning & execution for files, folders, applications, diagnostics, Python scripts, Git, and web research.
  - Security policy blocks access to browser passwords/cookies/credentials, blocks disabling security protections, and requires explicit confirmation for sensitive operations (`delete_file`, system modifications, software installation).
  - Real-time **STOP** button cancels ongoing generation or tool execution.
- **Telegram Bot Integration**:
  - Authorized remote chat, document analysis, task execution, and notifications via `.env` (`TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`).
  - Rejects unauthorized chat/user IDs and enforces per-chat rate limiting.
- **Portability & Backups**:
  - Relative paths everywhere (`ARGON_ROOT_DIR`, `ARGON_DATA_DIR`).
  - Built-in ZIP Backup & Restore for SQLite chat history, settings, memory, and audit logs.

## Project Structure

```text
ARGON-AGENT/
├── backend/         FastAPI server, SQLite DB, AI router, tools, security, Telegram bot
├── frontend/        React + TypeScript + Vite UI (#111315 dark / #21C55D green accent)
├── desktop/         Electron main/preload + portable Windows builder config
├── scripts/         install.bat, start.bat, build.bat, setup_ollama.bat
├── config/          .env.example template (placeholders only)
├── data/            Portable SQLite DB, logs, backups, uploaded files
└── tests/           Automated backend & security test suite
```

## Quick Start (Windows)

1. **Copy environment template**:
   Copy `config\.env.example` to `.env` and configure any optional keys (`CLOUD_API_KEY`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`).
2. **Install dependencies**:
   ```bat
   scripts\install.bat
   ```
3. **Run the application**:
   ```bat
   scripts\start.bat
   ```
4. **(Optional) Install Ollama for Offline Mode**:
   ```bat
   scripts\setup_ollama.bat
   ```
   Then open **AI Models** inside ARGON AGENT to download a hardware-recommended model (e.g. `qwen2.5:3b` or `qwen3:1.7b`).

## Development Mode

- **Backend**:
  ```bat
  backend\.venv\Scripts\python.exe backend\main.py
  ```
- **Frontend**:
  ```bat
  cd frontend && npm.cmd run dev
  ```
- **Electron Dev**:
  ```bat
  cd desktop && npm.cmd run dev
  ```

## Portable Distribution for Another Computer

Run:
```bat
scripts\build.bat
```
This builds `frontend/dist` and packages a portable Windows distribution in `desktop/release/`.
Note: Because AI model weights can be several gigabytes, copy the portable app without model weights and use the built-in **Model Setup Wizard** on the destination PC to check hardware and download compatible Ollama models (or copy your backup archive via **Settings -> Portable Backup & Restore**).

## Running Tests

```bat
backend\.venv\Scripts\pytest.exe tests
```
