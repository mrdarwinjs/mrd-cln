"""System restore points for the Restore page.

List (read-only) and create. Restore points and shadow copies are NEVER deleted by this program: the page
sends the user to Windows' own System Protection dialog for that. All commands go through mrdcln.system
and take an injectable `runner`, so the tests never start PowerShell.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable, Optional

from . import system

# Get-ComputerRestorePoint needs administrator rights ("Access denied" otherwise).
LIST_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
try {
  $p = @(Get-ComputerRestorePoint | ForEach-Object {
    [pscustomobject]@{ Seq = [int]$_.SequenceNumber; Desc = [string]$_.Description;
                       Time = $_.ConvertToDateTime($_.CreationTime).ToString('o'); Type = [int]$_.RestorePointType }
  })
  ConvertTo-Json -InputObject @($p) -Compress
} catch { Write-Output ('FAILED ' + $_.Exception.Message); exit 1 }
"""

CREATE_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
try {
  $last = Get-ComputerRestorePoint -ErrorAction SilentlyContinue | Sort-Object SequenceNumber | Select-Object -Last 1
  if ($last) {
    $age = (Get-Date) - $last.ConvertToDateTime($last.CreationTime)
    if ($age.TotalMinutes -lt 1440) { Write-Output "RECENT $([int]$age.TotalMinutes)"; exit 0 }
  }
  Enable-ComputerRestore -Drive "$env:SystemDrive\"
  Checkpoint-Computer -Description '__DESC__' -RestorePointType 'MODIFY_SETTINGS'
  Write-Output 'CREATED'; exit 0
} catch { Write-Output "FAILED $($_.Exception.Message)"; exit 1 }
"""

DEFAULT_NAME = "mrd-cln manual"
# RestorePointType values -> English label (translated by the page)
TYPE_NAMES = {0: "Application install", 1: "Application uninstall", 10: "Device driver install",
              12: "Modify settings", 13: "Cancelled operation"}


@dataclass
class RestorePoint:
    sequence: int
    description: str
    created: Optional[datetime]
    type_code: int = 12


@dataclass
class RestoreList:
    points: list = field(default_factory=list)       # newest first
    status: str = "ok"                               # ok | admin | error
    message: str = ""


@dataclass
class CreateResult:
    status: str                                      # created | recent | failed
    message: str = ""
    minutes: int = 0                                 # age of the existing point when status == "recent"


def parse_time(text: str) -> Optional[datetime]:
    """PowerShell's round-trip time ('2026-11-29T16:35:00.1234567+03:00') -> datetime, None if unreadable."""
    if not isinstance(text, str):
        return None
    text = re.sub(r"(\.\d{6})\d+", r"\1", text.strip())
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return None


def parse_points(output: str) -> list[RestorePoint]:
    """The JSON array the list script prints (tolerates warnings before/after it and a single object)."""
    a, b = output.find("["), output.rfind("]")
    if a < 0 or b < a:
        a, b = output.find("{"), output.rfind("}")
        if a < 0 or b < a:
            return []
        raw = "[" + output[a:b + 1] + "]"
    else:
        raw = output[a:b + 1]
    try:
        data = json.loads(raw)
    except ValueError:
        return []
    out: dict[int, RestorePoint] = {}
    for row in data if isinstance(data, list) else []:
        if not isinstance(row, dict):
            continue
        try:
            seq = int(row.get("Seq"))
        except (TypeError, ValueError):
            continue
        try:
            code = int(row.get("Type"))
        except (TypeError, ValueError):
            code = 12
        out[seq] = RestorePoint(seq, str(row.get("Desc") or "").strip(), parse_time(row.get("Time")), code)
    return sorted(out.values(), key=lambda p: (p.created is None, -(p.created.timestamp() if p.created else 0),
                                               -p.sequence))


def list_restore_points(runner: Callable = system.run) -> RestoreList:
    """Lists the restore points (read-only). Needs administrator rights."""
    if not system.IS_WINDOWS:
        return RestoreList([], "error", "Not available on this system.")
    res = runner(system.powershell_cmd(LIST_SCRIPT), timeout=120)
    out = (res.stdout or "").strip()
    if "FAILED" in out:
        msg = out.split("FAILED", 1)[1].strip() or out
        if "denied" in msg.lower() or "access" in msg.lower():
            return RestoreList([], "admin", msg)
        return RestoreList([], "error", msg)
    if not res.ok and not out:
        return RestoreList([], "error", f"PowerShell failed (exit code {res.returncode}).")
    return RestoreList(parse_points(out))


def safe_description(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9 _\-]", "", name)[:60] or DEFAULT_NAME


def create_restore_point(name: str = DEFAULT_NAME, runner: Callable = system.run) -> CreateResult:
    """Creates a restore point (needs admin). Windows allows one automatic point per 24 hours by default:
    when the newest one is younger than that nothing is created and status is 'recent'."""
    if not system.IS_WINDOWS:
        return CreateResult("failed", "Not available on this system.")
    script = CREATE_SCRIPT.replace("__DESC__", safe_description(name))
    res = runner(system.powershell_cmd(script), timeout=600)
    out = (res.stdout or "").strip()
    m = re.search(r"RECENT\s+(\d+)", out)
    if res.ok and m:
        return CreateResult("recent", minutes=int(m.group(1)))
    if res.ok and "CREATED" in out:
        return CreateResult("created")
    return CreateResult("failed", out.replace("FAILED", "", 1).strip() or f"exit code {res.returncode}")


def open_system_protection(opener: Optional[Callable[[str], None]] = None) -> None:
    """Opens Windows' own System Protection dialog (where restore points are configured and deleted)."""
    (opener or system.open_target)("SystemPropertiesProtection.exe")
