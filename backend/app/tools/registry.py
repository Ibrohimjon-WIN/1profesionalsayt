"""Permission-based tool registry for autonomous computer control."""

from __future__ import annotations

import asyncio
import json
import os
import platform
import shutil
import subprocess
import sys
import webbrowser
from pathlib import Path
from typing import Any, Callable, Coroutine
from urllib.parse import quote_plus, urlparse

import httpx
from bs4 import BeautifulSoup

from app.core.paths import get_project_root
from app.security.policy import is_blocked_path
from app.services.hardware import get_system_metrics

ToolFn = Callable[[dict[str, Any]], Coroutine[Any, Any, dict[str, Any]]]


def resolve_user_path(raw_path: str) -> Path:
    """Resolve user-friendly paths (Desktop, Documents, Downloads, relative) portably."""
    text = (raw_path or ".").strip().strip('"').strip("'")
    home = Path.home()

    # Check common Windows/Uzbek/English folder aliases
    lower = text.lower().replace("\\", "/")
    desktop_dir = home / "Desktop"
    if not desktop_dir.exists() and (home / "OneDrive" / "Desktop").exists():
        desktop_dir = home / "OneDrive" / "Desktop"

    aliases = {
        "desktop": desktop_dir,
        "ish stoli": desktop_dir,
        "documents": home / "Documents",
        "hujjatlar": home / "Documents",
        "downloads": home / "Downloads",
        "yuklamalar": home / "Downloads",
        "home": home,
    }

    for alias, base in aliases.items():
        if lower == alias:
            return base
        if lower.startswith(alias + "/"):
            rel = text[len(alias) + 1 :]
            return (base / rel).resolve()

    p = Path(os.path.expandvars(text)).expanduser()
    if not p.is_absolute():
        p = (get_project_root() / p).resolve()
    return p


def _ensure_safe_path(path: Path) -> None:
    reason = is_blocked_path(path)
    if reason:
        raise PermissionError(reason)


async def tool_create_folder(args: dict[str, Any]) -> dict[str, Any]:
    target = resolve_user_path(args.get("path", ""))
    _ensure_safe_path(target)
    target.mkdir(parents=True, exist_ok=True)
    return {"ok": True, "path": str(target), "message": f"Folder created: {target}"}


async def tool_create_file(args: dict[str, Any]) -> dict[str, Any]:
    target = resolve_user_path(args.get("path", ""))
    _ensure_safe_path(target)
    overwrite = bool(args.get("overwrite", False))
    content = str(args.get("content", ""))
    if target.exists() and not overwrite:
        return {"ok": False, "error": f"File already exists: {target}"}
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return {"ok": True, "path": str(target), "bytes": len(content.encode("utf-8"))}


async def tool_write_file(args: dict[str, Any]) -> dict[str, Any]:
    target = resolve_user_path(args.get("path", ""))
    _ensure_safe_path(target)
    content = str(args.get("content", ""))
    append = bool(args.get("append", False))
    target.parent.mkdir(parents=True, exist_ok=True)
    if append and target.exists():
        with open(target, "a", encoding="utf-8") as f:
            f.write(content)
    else:
        target.write_text(content, encoding="utf-8")
    return {"ok": True, "path": str(target), "bytes": len(content.encode("utf-8"))}


def _read_document_sync(target: Path, max_chars: int) -> str:
    suffix = target.suffix.lower()
    if suffix == ".pdf":
        from pypdf import PdfReader

        reader = PdfReader(str(target))
        pages = [page.extract_text() or "" for page in reader.pages[:30]]
        return "\n\n".join(pages)[:max_chars]
    if suffix == ".docx":
        from docx import Document

        doc = Document(str(target))
        return "\n".join(p.text for p in doc.paragraphs)[:max_chars]
    return target.read_text(encoding="utf-8", errors="replace")[:max_chars]


async def tool_read_file(args: dict[str, Any]) -> dict[str, Any]:
    target = resolve_user_path(args.get("path", ""))
    _ensure_safe_path(target)
    if not target.exists() or not target.is_file():
        return {"ok": False, "error": f"File not found: {target}"}
    if target.name == ".env":
        return {"ok": False, "error": "Reading .env secret files is blocked for security."}
    max_chars = int(args.get("max_chars", 20000))
    content = await asyncio.to_thread(_read_document_sync, target, max_chars)
    return {"ok": True, "path": str(target), "size_bytes": target.stat().st_size, "content": content}


async def tool_rename_file(args: dict[str, Any]) -> dict[str, Any]:
    target = resolve_user_path(args.get("path", ""))
    _ensure_safe_path(target)
    new_name = Path(str(args.get("new_name", ""))).name
    if not new_name:
        return {"ok": False, "error": "new_name is required."}
    if not target.exists():
        return {"ok": False, "error": f"Path not found: {target}"}
    dest = target.with_name(new_name)
    _ensure_safe_path(dest)
    target.rename(dest)
    return {"ok": True, "old_path": str(target), "new_path": str(dest)}


async def tool_move_file(args: dict[str, Any]) -> dict[str, Any]:
    src = resolve_user_path(args.get("source", ""))
    dst = resolve_user_path(args.get("destination", ""))
    _ensure_safe_path(src)
    _ensure_safe_path(dst)
    if not src.exists():
        return {"ok": False, "error": f"Source not found: {src}"}
    dst.parent.mkdir(parents=True, exist_ok=True)
    moved = shutil.move(str(src), str(dst))
    return {"ok": True, "source": str(src), "destination": str(moved)}


async def tool_copy_file(args: dict[str, Any]) -> dict[str, Any]:
    src = resolve_user_path(args.get("source", ""))
    dst = resolve_user_path(args.get("destination", ""))
    _ensure_safe_path(src)
    _ensure_safe_path(dst)
    if not src.exists():
        return {"ok": False, "error": f"Source not found: {src}"}
    if src.is_dir():
        shutil.copytree(src, dst, dirs_exist_ok=True)
    else:
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
    return {"ok": True, "source": str(src), "destination": str(dst)}


async def tool_delete_file(args: dict[str, Any]) -> dict[str, Any]:
    target = resolve_user_path(args.get("path", ""))
    _ensure_safe_path(target)
    if not target.exists():
        return {"ok": False, "error": f"Path not found: {target}"}
    # Safety check: refuse deleting root or home directory
    if target in (Path(target.anchor), Path.home()):
        return {"ok": False, "error": "Refusing to delete system root or user home directory."}
    if target.is_dir():
        shutil.rmtree(target)
    else:
        target.unlink()
    return {"ok": True, "deleted": str(target)}


async def tool_list_directory(args: dict[str, Any]) -> dict[str, Any]:
    target = resolve_user_path(args.get("path", "."))
    _ensure_safe_path(target)
    if not target.exists() or not target.is_dir():
        return {"ok": False, "error": f"Directory not found: {target}"}
    items = []
    for entry in sorted(target.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))[:200]:
        items.append(
            {
                "name": entry.name,
                "type": "dir" if entry.is_dir() else "file",
                "size_bytes": entry.stat().st_size if entry.is_file() else 0,
            }
        )
    return {"ok": True, "path": str(target), "count": len(items), "items": items}


def _search_files_sync(directory: Path, pattern: str, extension: str, max_results: int) -> list[str]:
    matches: list[str] = []
    ext = extension.lower().lstrip(".")
    glob_pat = pattern or "*"
    if ext and glob_pat == "*":
        glob_pat = f"*.{ext}"

    for root, dirs, files in os.walk(directory):
        # Skip heavy system/venv/node_modules folders by default
        dirs[:] = [
            d for d in dirs if d not in {"node_modules", ".git", ".venv", "venv", "__pycache__", "$Recycle.Bin", "Windows"}
        ]
        for fname in files:
            fpath = Path(root) / fname
            if ext and fpath.suffix.lower().lstrip(".") != ext:
                continue
            if glob_pat != "*" and not fpath.match(glob_pat) and glob_pat.lower() not in fname.lower():
                continue
            matches.append(str(fpath))
            if len(matches) >= max_results:
                return matches
    return matches


async def tool_search_files(args: dict[str, Any]) -> dict[str, Any]:
    raw_dir = args.get("directory") or str(Path.home())
    directory = resolve_user_path(raw_dir)
    _ensure_safe_path(directory)
    if not directory.exists():
        return {"ok": False, "error": f"Directory not found: {directory}"}
    pattern = str(args.get("pattern", "*"))
    extension = str(args.get("extension", ""))
    max_results = min(int(args.get("max_results", 100)), 300)
    matches = await asyncio.to_thread(_search_files_sync, directory, pattern, extension, max_results)
    return {"ok": True, "directory": str(directory), "count": len(matches), "matches": matches}


async def tool_organize_folder(args: dict[str, Any]) -> dict[str, Any]:
    directory = resolve_user_path(args.get("directory", "."))
    _ensure_safe_path(directory)
    if not directory.exists() or not directory.is_dir():
        return {"ok": False, "error": f"Directory not found: {directory}"}

    categories = {
        "Documents": {".pdf", ".docx", ".doc", ".txt", ".md", ".xlsx", ".csv", ".pptx"},
        "Images": {".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".bmp"},
        "Code": {".py", ".js", ".ts", ".tsx", ".jsx", ".html", ".css", ".json", ".sql", ".sh", ".bat"},
        "Archives": {".zip", ".rar", ".7z", ".tar", ".gz"},
        "Media": {".mp3", ".mp4", ".wav", ".mkv", ".avi", ".mov"},
    }
    moved: list[dict[str, str]] = []
    for entry in list(directory.iterdir()):
        if not entry.is_file():
            continue
        ext = entry.suffix.lower()
        target_cat = "Other"
        for cat, exts in categories.items():
            if ext in exts:
                target_cat = cat
                break
        dest_dir = directory / target_cat
        dest_dir.mkdir(exist_ok=True)
        dest_file = dest_dir / entry.name
        if dest_file.exists():
            dest_file = dest_dir / f"{entry.stem}_copy{entry.suffix}"
        shutil.move(str(entry), str(dest_file))
        moved.append({"file": entry.name, "folder": target_cat})
    return {"ok": True, "directory": str(directory), "moved_count": len(moved), "moved": moved[:50]}


async def tool_open_application(args: dict[str, Any]) -> dict[str, Any]:
    app_name = str(args.get("name", "")).strip()
    if not app_name:
        return {"ok": False, "error": "Application name is required."}
    lower = app_name.lower()

    system = platform.system()
    windows_apps = {
        "vscode": ["code"],
        "vs code": ["code"],
        "visual studio code": ["code"],
        "code": ["code"],
        "notepad": ["notepad.exe"],
        "calculator": ["calc.exe"],
        "calc": ["calc.exe"],
        "explorer": ["explorer.exe"],
        "file explorer": ["explorer.exe"],
        "cmd": ["cmd.exe"],
        "powershell": ["powershell.exe"],
        "terminal": ["wt.exe"],
        "chrome": ["chrome.exe"],
        "edge": ["msedge.exe"],
        "browser": ["msedge.exe"],
    }

    target_cmd: list[str] | None = None
    if system == "Windows":
        for key, cmd in windows_apps.items():
            if key in lower:
                target_cmd = cmd
                break
        if target_cmd is None and shutil.which(app_name):
            target_cmd = [app_name]
        # Special fallback for VS Code default install path
        if target_cmd == ["code"] and not shutil.which("code"):
            vscode_exe = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Microsoft VS Code" / "Code.exe"
            if vscode_exe.exists():
                target_cmd = [str(vscode_exe)]
        if target_cmd == ["chrome.exe"] and not shutil.which("chrome.exe"):
            for p in [
                Path("C:/Program Files/Google/Chrome/Application/chrome.exe"),
                Path("C:/Program Files (x86)/Google/Chrome/Application/chrome.exe"),
            ]:
                if p.exists():
                    target_cmd = [str(p)]
                    break
    else:
        if shutil.which(lower):
            target_cmd = [lower]

    if not target_cmd:
        return {"ok": False, "error": f"Application '{app_name}' was not found on this system."}

    try:
        if system == "Windows" and target_cmd[0] in ("msedge.exe", "chrome.exe"):
            subprocess.Popen(["cmd", "/c", "start", "", target_cmd[0]], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        else:
            subprocess.Popen(target_cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return {"ok": True, "application": app_name, "command": target_cmd}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


async def tool_close_application(args: dict[str, Any]) -> dict[str, Any]:
    name = str(args.get("name", "")).strip()
    if not name:
        return {"ok": False, "error": "Process name is required."}
    # Protect critical OS processes
    protected = {"explorer.exe", "svchost.exe", "csrss.exe", "wininit.exe", "lsass.exe", "system"}
    if name.lower() in protected:
        return {"ok": False, "error": f"Refusing to terminate protected system process: {name}"}

    if platform.system() == "Windows":
        proc_name = name if name.lower().endswith(".exe") else f"{name}.exe"
        proc = await asyncio.create_subprocess_exec(
            "taskkill", "/IM", proc_name, "/F",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
    else:
        proc = await asyncio.create_subprocess_exec(
            "pkill", "-f", name,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
    stdout, stderr = await proc.communicate()
    if proc.returncode == 0:
        return {"ok": True, "closed": name, "output": stdout.decode(errors="ignore").strip()}
    return {"ok": False, "error": stderr.decode(errors="ignore").strip() or f"Failed to close {name}"}


async def tool_open_website(args: dict[str, Any]) -> dict[str, Any]:
    url = str(args.get("url", "")).strip()
    if not url.startswith(("http://", "https://")):
        url = f"https://{url}"
    parsed = urlparse(url)
    if not parsed.netloc:
        return {"ok": False, "error": "Invalid URL."}
    opened = await asyncio.to_thread(webbrowser.open, url)
    return {"ok": bool(opened), "url": url}


async def tool_web_search(args: dict[str, Any], is_online: bool = True) -> dict[str, Any]:
    if not is_online:
        return {"ok": False, "error": "Offline mode: internet search is unavailable."}
    query = str(args.get("query", "")).strip()
    if not query:
        return {"ok": False, "error": "Search query is required."}
    max_results = min(int(args.get("max_results", 5)), 10)
    url = f"https://html.duckduckgo.com/html/?q={quote_plus(query)}"
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) ARGON-AGENT/1.0"}
    async with httpx.AsyncClient(timeout=12.0, follow_redirects=True) as client:
        resp = await client.get(url, headers=headers)
        resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")
    results = []
    for item in soup.select(".result")[:max_results]:
        a = item.select_one(".result__a")
        snippet_el = item.select_one(".result__snippet")
        if a:
            results.append(
                {
                    "title": a.get_text(strip=True),
                    "url": a.get("href", ""),
                    "snippet": snippet_el.get_text(strip=True) if snippet_el else "",
                }
            )
    return {"ok": True, "query": query, "results": results}


async def tool_fetch_webpage(args: dict[str, Any], is_online: bool = True) -> dict[str, Any]:
    if not is_online:
        return {"ok": False, "error": "Offline mode: cannot fetch web pages."}
    url = str(args.get("url", "")).strip()
    if not url.startswith(("http://", "https://")):
        url = f"https://{url}"
    max_chars = min(int(args.get("max_chars", 8000)), 20000)
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) ARGON-AGENT/1.0"}
    async with httpx.AsyncClient(timeout=15.0, follow_redirects=True) as client:
        resp = await client.get(url, headers=headers)
        resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()
    title = soup.title.get_text(strip=True) if soup.title else ""
    text = "\n".join(line.strip() for line in soup.get_text("\n").splitlines() if line.strip())
    return {
        "ok": True,
        "url": str(resp.url),
        "title": title,
        "untrusted_external_content": text[:max_chars],
    }


async def tool_run_command(args: dict[str, Any]) -> dict[str, Any]:
    command = str(args.get("command", "")).strip()
    cwd = resolve_user_path(args.get("cwd", "."))
    if not cwd.exists():
        cwd = get_project_root()
    timeout = min(int(args.get("timeout_seconds", 30)), 120)

    if platform.system() == "Windows":
        proc = await asyncio.create_subprocess_exec(
            "powershell", "-NoProfile", "-Command", command,
            cwd=str(cwd),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
    else:
        proc = await asyncio.create_subprocess_shell(
            command,
            cwd=str(cwd),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )

    try:
        stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=timeout)
    except asyncio.TimeoutError:
        proc.kill()
        return {"ok": False, "error": f"Command timed out after {timeout}s."}
    except asyncio.CancelledError:
        proc.kill()
        raise

    return {
        "ok": proc.returncode == 0,
        "returncode": proc.returncode,
        "stdout": stdout.decode(errors="replace")[:8000],
        "stderr": stderr.decode(errors="replace")[:4000],
    }


async def tool_run_python_script(args: dict[str, Any]) -> dict[str, Any]:
    script_path = str(args.get("script_path", "")).strip()
    code = str(args.get("code", ""))
    cwd = resolve_user_path(args.get("cwd", "."))
    if not cwd.exists():
        cwd = get_project_root()

    if script_path:
        target = resolve_user_path(script_path)
        _ensure_safe_path(target)
        if not target.exists():
            return {"ok": False, "error": f"Script not found: {target}"}
        cmd = [sys.executable, str(target)]
    elif code.strip():
        cmd = [sys.executable, "-c", code]
    else:
        return {"ok": False, "error": "Provide script_path or code."}

    proc = await asyncio.create_subprocess_exec(
        *cmd,
        cwd=str(cwd),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=30)
    except asyncio.TimeoutError:
        proc.kill()
        return {"ok": False, "error": "Python script timed out after 30s."}
    except asyncio.CancelledError:
        proc.kill()
        raise

    return {
        "ok": proc.returncode == 0,
        "returncode": proc.returncode,
        "stdout": stdout.decode(errors="replace")[:8000],
        "stderr": stderr.decode(errors="replace")[:4000],
    }


async def tool_git_operation(args: dict[str, Any]) -> dict[str, Any]:
    if not shutil.which("git"):
        return {"ok": False, "error": "Git is not installed or not in PATH."}
    op = str(args.get("operation", "status")).strip().lower()
    allowed_ops = {"status", "log", "diff", "branch", "init", "add", "commit", "pull", "push", "remote"}
    if op not in allowed_ops:
        return {"ok": False, "error": f"Unsupported git operation: {op}"}
    directory = resolve_user_path(args.get("directory", "."))
    extra = str(args.get("args", "")).strip()
    cmd = ["git", op]
    if op == "log" and not extra:
        cmd.extend(["-n", "10", "--oneline"])
    elif extra:
        cmd.extend(extra.split())

    proc = await asyncio.create_subprocess_exec(
        *cmd,
        cwd=str(directory),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    stdout, stderr = await proc.communicate()
    return {
        "ok": proc.returncode == 0,
        "returncode": proc.returncode,
        "stdout": stdout.decode(errors="replace")[:8000],
        "stderr": stderr.decode(errors="replace")[:4000],
    }


async def tool_system_diagnostics(_args: dict[str, Any]) -> dict[str, Any]:
    metrics = await get_system_metrics(include_gpu_details=True)
    return {"ok": True, "diagnostics": metrics}


TOOL_DESCRIPTIONS: list[dict[str, str]] = [
    {"name": "create_folder", "category": "filesystem", "description": "Create a directory (supports Desktop, Documents, Downloads aliases)."},
    {"name": "create_file", "category": "filesystem", "description": "Create a new file with text or code content."},
    {"name": "write_file", "category": "filesystem", "description": "Write or append text to a file."},
    {"name": "read_file", "category": "filesystem", "description": "Read text, code, PDF, or DOCX files."},
    {"name": "rename_file", "category": "filesystem", "description": "Rename a file or directory."},
    {"name": "move_file", "category": "filesystem", "description": "Move a file or folder to a new destination."},
    {"name": "copy_file", "category": "filesystem", "description": "Copy a file or folder."},
    {"name": "delete_file", "category": "filesystem", "description": "Delete a file or folder (requires confirmation)."},
    {"name": "list_directory", "category": "filesystem", "description": "List contents of a folder."},
    {"name": "search_files", "category": "filesystem", "description": "Search files by name pattern or extension."},
    {"name": "organize_folder", "category": "filesystem", "description": "Organize loose files in a folder by type."},
    {"name": "open_application", "category": "desktop", "description": "Open an installed desktop application (e.g., VS Code, Chrome, Notepad)."},
    {"name": "close_application", "category": "desktop", "description": "Close a running application (requires confirmation)."},
    {"name": "open_website", "category": "web", "description": "Open a URL in the default browser."},
    {"name": "web_search", "category": "web", "description": "Search the internet (Online mode only)."},
    {"name": "fetch_webpage", "category": "web", "description": "Extract clean text from a webpage (Online mode only)."},
    {"name": "run_command", "category": "terminal", "description": "Execute a validated shell command (requires confirmation for modifying commands)."},
    {"name": "run_python_script", "category": "terminal", "description": "Execute a Python script or snippet."},
    {"name": "git_operation", "category": "developer", "description": "Run Git operations (status, log, diff, commit, etc.)."},
    {"name": "system_diagnostics", "category": "system", "description": "Inspect CPU, RAM, GPU, disk, and OS status."},
]


async def execute_tool(
    tool_name: str, arguments: dict[str, Any], is_online: bool = False
) -> dict[str, Any]:
    """Dispatch a validated tool call."""
    if tool_name == "web_search":
        return await tool_web_search(arguments, is_online=is_online)
    if tool_name == "fetch_webpage":
        return await tool_fetch_webpage(arguments, is_online=is_online)

    dispatch: dict[str, ToolFn] = {
        "create_folder": tool_create_folder,
        "create_file": tool_create_file,
        "write_file": tool_write_file,
        "read_file": tool_read_file,
        "rename_file": tool_rename_file,
        "move_file": tool_move_file,
        "copy_file": tool_copy_file,
        "delete_file": tool_delete_file,
        "list_directory": tool_list_directory,
        "search_files": tool_search_files,
        "organize_folder": tool_organize_folder,
        "open_application": tool_open_application,
        "close_application": tool_close_application,
        "open_website": tool_open_website,
        "run_command": tool_run_command,
        "run_python_script": tool_run_python_script,
        "git_operation": tool_git_operation,
        "system_diagnostics": tool_system_diagnostics,
    }
    fn = dispatch.get(tool_name)
    if not fn:
        return {"ok": False, "error": f"Unknown tool: {tool_name}"}
    return await fn(arguments)
