"""Security policy and permission tests for ARGON AGENT."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.security.policy import evaluate_tool_permission, is_blocked_path, validate_command


def test_blocks_browser_passwords_and_ssh_keys():
    assert is_blocked_path(r"C:\Users\Alice\AppData\Local\Google\Chrome\User Data\Default\Login Data") is not None
    assert is_blocked_path(r"C:\Users\Alice\.ssh\id_rsa") is not None
    assert is_blocked_path(r"C:\Users\Alice\Desktop\notes.txt") is None


def test_blocks_dangerous_and_antivirus_commands():
    res1 = validate_command("Set-MpPreference -DisableRealtimeMonitoring $true")
    assert not res1.allowed and res1.risk_level == "blocked"

    res2 = validate_command("netsh advfirewall set allprofiles state off")
    assert not res2.allowed

    res3 = validate_command("format C: /fs:NTFS")
    assert not res3.allowed

    res4 = validate_command("reg delete HKLM\\Software\\Test")
    assert not res4.allowed


def test_requires_confirmation_for_sensitive_actions():
    perms = {
        "file_read": True,
        "file_write": True,
        "file_delete": "ask",
        "terminal_execute": "ask",
        "web_access": True,
    }
    del_check = evaluate_tool_permission("delete_file", {"path": "Desktop/old.txt"}, perms)
    assert del_check.allowed and del_check.requires_confirmation

    install_check = evaluate_tool_permission("run_command", {"command": "pip install requests"}, perms)
    assert install_check.allowed and install_check.requires_confirmation

    read_check = evaluate_tool_permission("read_file", {"path": "README.md"}, perms)
    assert read_check.allowed and not read_check.requires_confirmation

    blocked_read = evaluate_tool_permission(
        "read_file",
        {"path": r"C:\Users\Test\AppData\Local\Microsoft\Edge\User Data\Default\Cookies"},
        perms,
    )
    assert not blocked_read.allowed
