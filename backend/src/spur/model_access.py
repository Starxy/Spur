"""Backend-only model destination and a per-user, endpoint-scoped Windows credential."""

import ipaddress
import json
import os
from dataclasses import dataclass
from hashlib import sha256
from urllib.parse import quote, urlsplit


DEFAULT_URL = "http://192.168.100.10:18443/v1"
DEFAULT_MODEL = "qwen4-35b-open"
CHAT_PROVIDER = "chat-completions/v1"
OLLAMA_PROVIDER = "ollama-local/v1"
OLLAMA_MODEL = "qwen3.5:9b-q4_K_M"
OLLAMA_DIGEST = "56671c2ab9385f9cfcb404638e32cd62d88e3501d44822208363c010179a3c90"


@dataclass(frozen=True)
class Endpoint:
    url: str
    model: str

    def __post_init__(self):
        u = urlsplit(self.url)
        if (u.scheme not in ("http", "https") or not u.hostname or u.username is not None or u.password is not None
                or u.query or u.fragment or u.path.endswith("/") or u.port == 0 or not self.model.strip()
                or any(ord(ch) <= 32 or ch == "\\" for ch in self.url + self.model)):
            raise ValueError("Invalid model destination")
        if u.scheme == "http" and u.hostname != "localhost":
            address = ipaddress.ip_address(u.hostname)
            if not (address.is_private or address.is_loopback) or address.is_unspecified:
                raise ValueError("Use HTTPS outside the local network")

    @property
    def target(self):
        return "Spur/model/" + self.url + "/" + quote(self.model, safe="")

    @property
    def digest(self):
        """Public deployment identity. The chat API does not attest its weights."""
        return sha256(json.dumps([CHAT_PROVIDER, self.url, self.model], ensure_ascii=False).encode()).hexdigest()

    def key(self):
        value = os.environ.get("SPUR_MODEL_API_KEY")
        if value is None and os.name == "nt":
            value = _credential(self.target)
        if value and value.isascii() and value.isprintable() and not any(c.isspace() for c in value):
            return value
        return None

    def save(self, value):
        if os.name != "nt":
            raise OSError("Use SPUR_MODEL_API_KEY outside Windows")
        if not value or not value.isascii() or not value.isprintable() or any(c.isspace() for c in value):
            raise ValueError("Invalid API key")
        _credential(self.target, value)


def configured_endpoint():
    return Endpoint(os.getenv("SPUR_MODEL_BASE_URL", DEFAULT_URL).rstrip("/"),
                    os.getenv("SPUR_MODEL_NAME", DEFAULT_MODEL))


def selected_endpoint() -> Endpoint | None:
    provider = os.getenv("SPUR_MODEL_PROVIDER", "chat_completions")
    if provider == "chat_completions":
        return configured_endpoint()
    if provider == "ollama":
        return None
    raise ValueError("Unknown SPUR_MODEL_PROVIDER")


def binding():
    endpoint = selected_endpoint()
    if endpoint is None:
        return {"provider": OLLAMA_PROVIDER, "model": OLLAMA_MODEL, "digest": OLLAMA_DIGEST}
    return {"provider": CHAT_PROVIDER, "model": endpoint.model, "digest": endpoint.digest}


def grant_executor() -> str:
    """A read grant must not move to a different service, even under the same model name."""
    endpoint = selected_endpoint()
    return CHAT_PROVIDER + ":" + endpoint.digest if endpoint else OLLAMA_PROVIDER


def public_destination():
    endpoint = selected_endpoint()
    if endpoint:
        return {"model": endpoint.model, "modelUrl": endpoint.url, "modelBinding": endpoint.digest}
    return {"model": OLLAMA_MODEL}


def destination_matches(digest: str | None) -> bool:
    """Legacy local-only commands cannot authorize a network destination."""
    endpoint = selected_endpoint()
    return digest == (endpoint.digest if endpoint else None)


def _credential(target, value=None):
    """Read/write a generic credential in the current user's local Windows vault."""
    import ctypes as ct
    from ctypes import wintypes as win

    class Credential(ct.Structure):
        _fields_ = [
            ("Flags", win.DWORD), ("Type", win.DWORD), ("TargetName", win.LPWSTR),
            ("Comment", win.LPWSTR), ("LastWritten", win.FILETIME),
            ("CredentialBlobSize", win.DWORD), ("CredentialBlob", ct.c_void_p),
            ("Persist", win.DWORD), ("AttributeCount", win.DWORD), ("Attributes", ct.c_void_p),
            ("TargetAlias", win.LPWSTR), ("UserName", win.LPWSTR),
        ]

    api = ct.WinDLL("Advapi32", use_last_error=True)
    pointer = ct.POINTER(Credential)
    generic, local_machine = 1, 2
    if value is not None:
        blob = ct.create_unicode_buffer(value)
        data = Credential(Type=generic, TargetName=target, UserName="Spur", Persist=local_machine,
                          CredentialBlobSize=ct.sizeof(blob) - ct.sizeof(ct.c_wchar),
                          CredentialBlob=ct.addressof(blob))
        api.CredWriteW.argtypes = (pointer, win.DWORD)
        try:
            if not api.CredWriteW(ct.byref(data), 0):
                raise ct.WinError(ct.get_last_error())
        finally:
            ct.memset(ct.addressof(blob), 0, ct.sizeof(blob))
        return None
    api.CredReadW.argtypes = (win.LPCWSTR, win.DWORD, win.DWORD, ct.POINTER(pointer))
    api.CredFree.argtypes = (ct.c_void_p,)
    api.CredFree.restype = None
    stored = pointer()
    if not api.CredReadW(target, generic, 0, ct.byref(stored)):
        return None
    try:
        data = stored.contents
        return ct.wstring_at(data.CredentialBlob, data.CredentialBlobSize // ct.sizeof(ct.c_wchar))
    finally:
        api.CredFree(stored)
