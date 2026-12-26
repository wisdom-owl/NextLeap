"""Start NextLeap with Windows, and show notifications. Only this module does either."""

import logging
import os
import subprocess
import sys
from pathlib import Path
from xml.sax.saxutils import escape

from backend.nightly.settings import NightlyError

PROJECT = Path(__file__).parents[2]
APP_URL = "http://127.0.0.1:8000"

_log = logging.getLogger(__name__)
# Every value comes from the environment, so that none can be read as a command.
_ADD_SHORTCUT = """
$link = (New-Object -ComObject WScript.Shell).CreateShortcut($env:NL_LINK)
$link.TargetPath = $env:NL_PYTHON
$link.Arguments = '-m backend.api --quiet'
$link.WorkingDirectory = $env:NL_FOLDER
$link.Description = 'NextLeap, a job application helper'
$link.Save()
"""
# Windows shows notifications only for an app it knows, such as PowerShell.
_NOTIFY = """
$ui = 'Windows.UI.Notifications, ContentType=WindowsRuntime'
[void][Type]"Windows.UI.Notifications.ToastNotificationManager, $ui"
[void][Type]"Windows.UI.Notifications.ToastNotification, $ui"
$xml = 'Windows.Data.Xml.Dom, ContentType=WindowsRuntime'
[void][Type]"Windows.Data.Xml.Dom.XmlDocument, $xml"
$xml = New-Object Windows.Data.Xml.Dom.XmlDocument
$xml.LoadXml($env:NL_XML)
$app = '{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\\WindowsPowerShell\\v1.0\\powershell.exe'
$manager = [Windows.UI.Notifications.ToastNotificationManager]
$notifier = $manager::CreateToastNotifier($app)
$notifier.Show((New-Object Windows.UI.Notifications.ToastNotification $xml))
"""


def starts_with_windows() -> bool:
    return _shortcut().exists()


def start_with_windows(wanted: bool) -> None:
    """Add or remove NextLeap's shortcut in the user's own Startup folder."""
    shortcut = _shortcut()
    if not wanted:
        shortcut.unlink(missing_ok=True)
        return
    python = Path(sys.executable).with_name("pythonw.exe")
    is_done = _run_powershell(
        _ADD_SHORTCUT,
        NL_LINK=str(shortcut),
        NL_PYTHON=str(python),
        NL_FOLDER=str(PROJECT),
    )
    if not is_done or not shortcut.exists():
        raise NightlyError(
            "Windows didn't allow NextLeap to start by itself. Start it yourself."
        )


def notify(title: str, text: str) -> None:
    """Show a notification that opens the report. The report is there without it."""
    xml = (
        f'<toast activationType="protocol" launch="{APP_URL}/#report"><visual>'
        f'<binding template="ToastGeneric"><text>{escape(title)}</text>'
        f"<text>{escape(text)}</text></binding></visual></toast>"
    )
    if not _run_powershell(_NOTIFY, NL_XML=xml):
        _log.warning("The notification could not be shown")


def _shortcut() -> Path:
    programs = "Microsoft/Windows/Start Menu/Programs/Startup"
    return Path(os.environ.get("APPDATA", "")) / programs / "NextLeap.lnk"


def _run_powershell(script: str, **values: str) -> bool:
    script = f"$ErrorActionPreference = 'Stop'\n{script}"
    try:
        result = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
            env=os.environ | values,
            capture_output=True,
            timeout=30,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return result.returncode == 0
