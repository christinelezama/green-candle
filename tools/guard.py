"""Build guard: fails when trading code, credentials or data enter the project.

Run: python tools/guard.py [project folder]. Standard library only.
"""

from __future__ import annotations

import ast
import re
import subprocess
import sys
import tomllib
from pathlib import Path

NETWORK_FILE = "src/green_candle/scout/http.py"
MOCK_FILE = "src/green_candle/scout/synthetic.py"  # builds a mock transport only
REDACTION_FILE = "src/green_candle/logging_setup.py"
NETWORK = {
    *("httpx", "requests", "urllib3", "aiohttp", "websocket", "websockets", "socket", "ssl"),
    *("urllib.request", "http.client", "ftplib", "smtplib", "telnetlib", "asyncio", "grpc"),
    *("paramiko", "pycurl", "curl_cffi", "socketserver", "xmlrpc", "imaplib", "quickfix"),
}
FORBIDDEN_IMPORTS = {
    *("web3", "eth_account", "eth_keys", "solana", "solders", "nacl", "cryptography", "ecdsa"),
    *("coincurve", "bip_utils", "ccxt", "pmxt", "polymarket_us", "py_clob_client", "polymarket"),
    *("kalshi_python", "kalshi", "nautilus_trader", "keyring", "getpass", "hmac", "pickle"),
    *("ctypes", "importlib", "runpy"),
}
FORBIDDEN_NAME = re.compile(
    r"(?i)^(?:(?:place|submit|create|send|cancel|modify|replace|sign|execute|route|amend)_?\w*"
    r"(?:order|orders|trade|transaction)|withdraw\w*|deposit\w*|transfer_funds|"
    r"(?:live|enable)_?trading|dry_?run|private_?key|secret_?key|api_?secret|api_?key|mnemonic|"
    r"seed_?phrase|wallet\w*)$"
)
FORBIDDEN_CALLS = {"eval", "exec", "compile", "__import__", "breakpoint"}
FORBIDDEN_TEXT = re.compile(
    r"api\.polymarket\.us|/v1/orders?\b|/portfolio|/v1/account|/v1/rfqs|/v1/combos|"
    r"clob\.polymarket\.com|trade-api|wss?://|(?i:authorization)"
)
WRITE_METHODS = {"post", "put", "patch", "delete", "request", "build_request", "send"}
SECRET = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----|\bAKIA[0-9A-Z]{16}\b|\bgh[pousr]_[A-Za-z0-9]{36}\b|"
    r"\bsk-[A-Za-z0-9_-]{32,}\b|(?i:(?:secret|private)[_-]?key)\s*[:=]\s*[\"'][A-Za-z0-9+/=]{32,}"
)
DATA_SUFFIXES = {
    *(".parquet", ".duckdb", ".sqlite", ".db", ".ndjson", ".zst", ".part", ".csv", ".zip"),
    *(".gz", ".pkl", ".pickle", ".feather", ".arrow", ".pem", ".key", ".env"),
}
MAX_FILE = 1_000_000


def _forbidden(module: str, banned: set[str]) -> bool:
    parts = module.split(".")
    return any(".".join(parts[:n]) in banned for n in range(1, len(parts) + 1))


def _may_import(path: str, module: str) -> bool:
    return path == NETWORK_FILE or (path == MOCK_FILE and module.split(".")[0] == "httpx")


def scan_source(path: str, text: str) -> list[str]:
    """Problems in one Python file. path is relative to the project."""
    found: list[str] = []

    def add(node: ast.AST, why: str) -> None:
        found.append(f"{path}:{getattr(node, 'lineno', 0)}: {why}")

    tree = ast.parse(text)
    for node in ast.walk(tree):
        modules: list[str] = []
        names: list[str] = []
        if isinstance(node, ast.Import):
            modules = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            modules = [base, *(f"{base}.{a.name}" for a in node.names)]
        elif isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            names = [node.name]
        elif isinstance(node, ast.arg):
            names = [node.arg]
        elif isinstance(node, ast.Name):
            names = [node.id]
        elif isinstance(node, ast.Attribute):
            names = [node.attr]
        elif isinstance(node, ast.keyword) and node.arg:
            names = [node.arg]
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            allowed = path == REDACTION_FILE  # it must name what it removes
            if FORBIDDEN_TEXT.search(node.value) and not allowed:
                add(node, "text names a trading, account or streaming endpoint")
        for module in modules:
            if _forbidden(module, FORBIDDEN_IMPORTS):
                add(node, f"import of {module}")
            elif _forbidden(module, NETWORK) and not _may_import(path, module):
                add(node, f"network import {module} outside {NETWORK_FILE}")
        for name in names:
            if FORBIDDEN_NAME.match(name):
                add(node, f"forbidden name {name}")
        if isinstance(node, ast.Call) and (why := _bad_call(path, node)):
            add(node, why)
    return found


def _bad_call(path: str, node: ast.Call) -> str | None:
    func = node.func
    if isinstance(func, ast.Name) and func.id in FORBIDDEN_CALLS:
        return f"call to {func.id}"
    if not isinstance(func, ast.Attribute) or path not in (NETWORK_FILE, MOCK_FILE):
        return None
    if func.attr in WRITE_METHODS:
        return f"HTTP method {func.attr}"
    first = node.args[0] if node.args else None
    if func.attr == "stream" and not (isinstance(first, ast.Constant) and first.value == "GET"):
        return "HTTP request that is not a literal GET"
    return None


def scan_lock(text: str) -> list[str]:
    names = {p["name"].replace("-", "_") for p in tomllib.loads(text).get("package", [])}
    banned = FORBIDDEN_IMPORTS | {"websockets", "websocket_client", "aiohttp", "pynacl"}
    return [f"uv.lock: forbidden package {n}" for n in sorted(names & banned)]


def scan_tracked(root: Path, files: list[str]) -> list[str]:
    found = []
    for name in files:
        path = root / name
        if not path.is_file():
            continue
        if path.suffix.lower() in DATA_SUFFIXES or path.name.startswith(".env"):
            found.append(f"{name}: data or credential file in Git")
        if name.startswith("data/"):
            found.append(f"{name}: the data folder must stay out of Git")
        if path.stat().st_size > MAX_FILE:
            found.append(f"{name}: larger than 1 MB")
        elif SECRET.search(path.read_text(encoding="utf-8", errors="replace")):
            found.append(f"{name}: looks like it contains a secret")
    return found


def tracked_files(root: Path) -> list[str]:
    """Tracked files, plus new ones that are not ignored."""
    done = subprocess.run(
        ["git", "-C", str(root), "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        capture_output=True,
        text=True,
        check=True,
    )
    return [f for f in done.stdout.split("\0") if f]


def check(root: Path) -> list[str]:
    sources = sorted((root / "src").rglob("*.py"))
    if not sources:
        return ["src: no source files found, so nothing was checked"]
    found = []
    for path in sources:
        found += scan_source(path.relative_to(root).as_posix(), path.read_text(encoding="utf-8"))
    found += scan_lock((root / "uv.lock").read_text(encoding="utf-8"))
    found += scan_tracked(root, tracked_files(root))
    return found


def main() -> int:
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1]
    problems = check(root)
    for problem in problems:
        print(problem)
    print(f"guard: {len(problems)} problems")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
