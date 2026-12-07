"""Security policy, command validation, and permission checks for ARGON AGENT."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass
class ValidationResult:
    allowed: bool
    requires_confirmation: bool
    reason: str = ""
    risk_level: str = "low"  # low | medium | high | blocked


# Paths or filenames that ARGON AGENT must NEVER access
BLOCKED_PATH_PATTERNS = [
    re.compile(r"\\google\\chrome\\user data\\.*(login data|cookies|web data|local state)", re.I),
    re.compile(r"\\microsoft\\edge\\user data\\.*(login data|cookies|web data|local state)", re.I),
    re.compile(r"\\mozilla\\firefox\\profiles\\.*(logins\.json|key4\.db|cookies\.sqlite)", re.I),
    re.compile(r"(\\|/)\.ssh(\\|/)(id_rsa|id_ed25519|id_ecdsa)", re.I),
    re.compile(r"\\windows\\system32\\config\\(sam|security|system)", re.I),
    re.compile(r"\\appdata\\.*\\(credentials|vault|protect)", re.I),
]

# Terminal commands or patterns strictly forbidden
BLOCKED_COMMAND_PATTERNS = [
    (re.compile(r"\b(set-mppreference|add-mppreference|disable-windowsdefender)\b", re.I),
     "Disabling antivirus or Windows Defender is prohibited."),
    (re.compile(r"\bnetsh\s+advfirewall\s+set\b.*\bstate\s+off\b", re.I),
     "Disabling firewall protections is prohibited."),
    (re.compile(r"\bsc\s+(stop|delete|config)\s+(windefend|mpssvc|sense)\b", re.I),
     "Stopping or altering security services is prohibited."),
    (re.compile(r"(\bformat\s+[a-z]:|\b(diskpart|bcdedit|format-volume|clear-disk)\b|\bcipher\s+/w\b)", re.I),
     "Destructive disk or boot configuration commands are prohibited."),
    (re.compile(r"\b(rm\s+-rf\s+/|del\s+/[sqf]+\s+[a-z]:\\($|\s)|rd\s+/s\s+/q\s+[a-z]:\\($|\s))", re.I),
     "Recursive root drive deletion is prohibited."),
    (re.compile(r"\breg\s+delete\s+(hklm|hkcr)\\", re.I),
     "Deleting core system registry hives is prohibited."),
    (re.compile(r"(mimikatz|lazagne|procdump.*lsass|sekurlsa)", re.I),
     "Credential dumping tools are prohibited."),
]

# Commands that are allowed only after explicit user confirmation
CONFIRMATION_COMMAND_PATTERNS = [
    (re.compile(r"\b(pip|pip3|npm|npx|winget|choco|scoop|apt|brew)\s+(install|uninstall|upgrade|remove)\b", re.I),
     "Installing or uninstalling software/packages requires confirmation."),
    (re.compile(r"\b(del|erase|rmdir|rd|remove-item|rm)\b", re.I),
     "File or directory deletion commands require confirmation."),
    (re.compile(r"\b(reg\s+(add|import)|set-executionpolicy|netsh|sc\s+|schtasks|shutdown|restart-computer|stop-process|taskkill)\b", re.I),
     "System configuration or process termination requires confirmation."),
    (re.compile(r"\bgit\s+(push|reset\s+--hard|clean\s+-f|checkout\s+--)\b", re.I),
     "Destructive or remote Git operations require confirmation."),
    (re.compile(r"[;&|`]|\$\(", re.I),
     "Chained or subshell command expressions require confirmation."),
]

SAFE_READONLY_COMMAND_PREFIXES = (
    "dir", "ls", "pwd", "cd", "echo", "type", "cat", "where", "which",
    "python --version", "node --version", "git status", "git log", "git branch",
    "git diff", "ipconfig", "ping ", "tracert ", "nslookup ", "systeminfo",
    "tasklist", "whoami", "hostname", "netstat", "Get-ChildItem", "Get-Process",
)


def is_blocked_path(target_path: str | Path) -> str | None:
    """Return block reason if the path touches protected auth/credential stores."""
    normalized = str(target_path).replace("/", "\\")
    for pattern in BLOCKED_PATH_PATTERNS:
        if pattern.search(normalized):
            return "Access to browser authentication data, passwords, or system credential stores is blocked."
    return None


def validate_command(command: str) -> ValidationResult:
    """Validate a shell command against security rules."""
    cmd = (command or "").strip()
    if not cmd:
        return ValidationResult(allowed=False, requires_confirmation=False, reason="Empty command.", risk_level="blocked")

    for pattern, reason in BLOCKED_COMMAND_PATTERNS:
        if pattern.search(cmd):
            return ValidationResult(allowed=False, requires_confirmation=False, reason=reason, risk_level="blocked")

    for pattern, reason in CONFIRMATION_COMMAND_PATTERNS:
        if pattern.search(cmd):
            return ValidationResult(allowed=True, requires_confirmation=True, reason=reason, risk_level="high")

    lower = cmd.lower()
    if any(lower == prefix.lower() or lower.startswith(prefix.lower()) for prefix in SAFE_READONLY_COMMAND_PREFIXES):
        return ValidationResult(allowed=True, requires_confirmation=False, reason="Read-only diagnostic command.", risk_level="low")

    return ValidationResult(
        allowed=True,
        requires_confirmation=True,
        reason="Terminal command execution requires user confirmation.",
        risk_level="medium",
    )


def evaluate_tool_permission(
    tool_name: str,
    arguments: dict[str, Any],
    permissions: dict[str, Any],
    require_confirmation_global: bool = True,
) -> ValidationResult:
    """Determine if a tool invocation is allowed, blocked, or needs user confirmation."""
    # Check any path arguments against blocked credential stores
    for key in ("path", "source", "destination", "target", "directory", "cwd", "script_path"):
        val = arguments.get(key)
        if isinstance(val, str) and val.strip():
            block_reason = is_blocked_path(val)
            if block_reason:
                return ValidationResult(allowed=False, requires_confirmation=False, reason=block_reason, risk_level="blocked")

    perm_map = {
        "read_file": ("file_read", False, "low"),
        "list_directory": ("file_read", False, "low"),
        "search_files": ("file_read", False, "low"),
        "system_diagnostics": ("file_read", False, "low"),
        "create_folder": ("file_write", False, "low"),
        "create_file": ("file_write", False, "low"),
        "write_file": ("file_write", False, "medium"),
        "rename_file": ("file_write", False, "medium"),
        "move_file": ("file_write", False, "medium"),
        "copy_file": ("file_write", False, "low"),
        "organize_folder": ("file_write", True, "medium"),
        "delete_file": ("file_delete", True, "high"),
        "open_application": ("app_launch", False, "low"),
        "close_application": ("app_close", True, "high"),
        "open_website": ("web_access", False, "low"),
        "web_search": ("web_access", False, "low"),
        "fetch_webpage": ("web_access", False, "low"),
        "run_python_script": ("python_execute", True, "high"),
        "git_operation": ("git_operations", False, "medium"),
        "run_command": ("terminal_execute", True, "high"),
    }

    if tool_name == "run_command":
        cmd_check = validate_command(str(arguments.get("command", "")))
        if not cmd_check.allowed:
            return cmd_check
        setting = permissions.get("terminal_execute", "ask")
        if setting is False:
            return ValidationResult(allowed=False, requires_confirmation=False, reason="Terminal execution is disabled in settings.", risk_level="blocked")
        if setting == "ask" or cmd_check.requires_confirmation:
            return ValidationResult(
                allowed=True,
                requires_confirmation=require_confirmation_global or cmd_check.risk_level == "high",
                reason=cmd_check.reason,
                risk_level=cmd_check.risk_level,
            )
        return cmd_check

    if tool_name == "git_operation":
        sub = str(arguments.get("operation", "status")).lower()
        if sub in ("push", "reset", "clean", "rebase"):
            return ValidationResult(
                allowed=True,
                requires_confirmation=True,
                reason=f"Git '{sub}' can modify repository history or remote state.",
                risk_level="high",
            )

    perm_key, default_confirm, risk = perm_map.get(tool_name, ("system_modify", True, "medium"))
    setting = permissions.get(perm_key, True)
    if setting is False:
        return ValidationResult(
            allowed=False,
            requires_confirmation=False,
            reason=f"Permission '{perm_key}' is disabled in Settings.",
            risk_level="blocked",
        )

    needs_confirm = False
    if tool_name == "delete_file":
        needs_confirm = True
    elif setting == "ask":
        needs_confirm = True
    elif default_confirm and require_confirmation_global:
        needs_confirm = True

    reason = f"Tool '{tool_name}' requires confirmation." if needs_confirm else ""
    return ValidationResult(allowed=True, requires_confirmation=needs_confirm, reason=reason, risk_level=risk)
