# Project guidance for coding agents

- This is a Windows local Python application. Read README.md before setup and explain that Antigravity uses each user's own Windows login and credentials.
- Never read, display, copy, commit, or upload contents of `profiles/`, `settings.json`, `~/.codex/auth.json`, Windows Credential Manager, or other credentials during setup or review. Do not ask users to paste tokens. Check ignore rules and staged files before any commit.
- Use a local `.venv`; do not hard-code another user's Python path. Install dependencies from requirements.txt, then run tests. Request login interactively when needed.
- Do not claim an Antigravity connection works until verified in the target user's own Windows session. Never expose the local web service to a public interface.
- When helping install, check for `agy.exe` on PATH or at `%LOCALAPPDATA%\agy\bin\agy.exe`. If missing, obtain the user's consent before installing via the official `irm https://antigravity.google/cli/install.ps1 | iex` command; guide the user to run `agy models` and complete `agy` login if needed. Confirm actual Antigravity usage separately before claiming the connection works.
