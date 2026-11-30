from __future__ import annotations

import ipaddress
import json
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
STORE = PROJECT_ROOT / "configs" / "providers.json"

FIELDS = ("name", "base_url", "model", "api_key", "api_key_env",
          "timeout_s", "enabled", "priority", "direct")

BOOTSTRAP = {
    "name": "local",
    "base_url": "http://127.0.0.1:8082/v1",
    "model": "Qwen3.5-9B",
    "api_key": "",
    "api_key_env": "",
    "timeout_s": 180,
    "enabled": True,
    "priority": 10,
    "direct": False,
}


def _is_direct_host(host: str) -> bool:
    """Loopback and LAN endpoints must bypass the system proxy."""
    host = (host or "").strip("[]").lower()
    if host == "localhost" or host.endswith(".local"):
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return "." not in host
    return ip.is_loopback or ip.is_private or ip.is_link_local


def _defaults(cfg) -> list[dict]:
    items = []
    for index, provider in enumerate((cfg.llm.get("providers", []) if cfg else [])):
        item = {key: provider.get(key) for key in FIELDS}
        item.setdefault("name", f"provider{index + 1}")
        item["enabled"] = bool(provider.get("enabled", True))
        item["priority"] = int(provider.get("priority", (index + 1) * 10))
        item["timeout_s"] = int(provider.get("timeout_s", 180))
        item["direct"] = bool(provider.get("direct", False))
        items.append(item)
    if not items:
        items = [dict(BOOTSTRAP)]
    return items


def load(cfg=None) -> list[dict]:
    if STORE.exists():
        try:
            data = json.loads(STORE.read_text(encoding="utf-8"))
            if isinstance(data, list):
                return [item for item in data if item.get("name")]
        except json.JSONDecodeError:
            pass
    return _defaults(cfg) if cfg is not None else []


def save(items: list[dict]) -> None:
    STORE.parent.mkdir(parents=True, exist_ok=True)
    STORE.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")


def order(items: list[dict]) -> list[str]:
    enabled = [item for item in items if item.get("enabled", True)]
    enabled.sort(key=lambda item: int(item.get("priority", 100)))
    return [item["name"] for item in enabled]


def masked(item: dict) -> str:
    key = item.get("api_key") or ""
    if item.get("api_key_env"):
        return f"env:{item['api_key_env']}"
    return f"…{key[-4:]}" if key else "—"


def reachable(cfg, timeout: float = 3.0) -> str:
    """Return the first provider that answers, or an empty string."""
    items = cfg.llm.get("providers", [])
    order = cfg.llm.get("order") or [item.get("name") for item in items]
    by_name = {item.get("name"): item for item in items}
    for name in order:
        item = by_name.get(name)
        if not item or not item.get("enabled", True):
            continue
        if test(item, timeout=timeout)[0]:
            return name
    return ""


def _open(url: str, request: urllib.request.Request, timeout: float,
          direct: bool = False):
    host = urllib.parse.urlparse(url).hostname or ""
    if direct or _is_direct_host(host):
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        return opener.open(request, timeout=timeout)
    return urllib.request.urlopen(request, timeout=timeout)


def test(item: dict, timeout: float = 8.0) -> tuple[bool, str]:
    base = str(item.get("base_url", "")).rstrip("/")
    if not base:
        return False, "base_url is empty"
    key = item.get("api_key") or ""
    url = f"{base}/models"
    request = urllib.request.Request(
        url,
        headers={"Authorization": f"Bearer {key or 'EMPTY'}"},
        method="GET",
    )
    try:
        with _open(url, request, timeout, bool(item.get("direct", False))) as resp:
            body = resp.read().decode("utf-8", errors="ignore")
        return True, f"HTTP {resp.status}, {len(body)} bytes"
    except urllib.error.HTTPError as exc:
        # 401/403 still proves the endpoint is reachable and answering.
        return exc.code in (401, 403), f"HTTP {exc.code}"
    except Exception as exc:  # noqa: BLE001
        return False, str(exc)[:120]
