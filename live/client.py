"""Minimal Responses client. No automatic retries or credential logging."""
import json
import os
import re
import urllib.error
import urllib.request


def read_key():
    if os.name == "nt":
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as env:
                value, _ = winreg.QueryValueEx(env, "OPENAI_API_KEY")
                if isinstance(value, str) and value.strip():
                    return value.strip()
        except FileNotFoundError:
            pass
    value = os.environ.get("OPENAI_API_KEY", "").strip()
    if not value:
        raise RuntimeError("OPENAI_API_KEY is missing")
    return value


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class APIError(RuntimeError):
    pass


class ResponsesClient:
    def __init__(self, timeout=45):
        self.key = read_key()
        self.timeout = timeout

    def respond(self, payload):
        request = urllib.request.Request("https://api.openai.com/v1/responses", data=json.dumps(payload).encode("utf-8"),
                                         headers={"Authorization": "Bearer " + self.key, "Content-Type": "application/json"}, method="POST")
        try:
            with urllib.request.build_opener(NoRedirect()).open(request, timeout=self.timeout) as response:
                value = json.load(response)
        except urllib.error.HTTPError as exc:
            code = "unknown"
            try:
                candidate = json.loads(exc.read()).get("error", {}).get("code")
                if isinstance(candidate, str) and re.fullmatch(r"[A-Za-z0-9_-]+", candidate):
                    code = candidate
            except (ValueError, AttributeError):
                pass
            raise APIError(f"HTTP {exc.code}; code={code}") from None
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise APIError(f"Transport failure: {type(exc).__name__}") from None
        # Explicit allowlist excludes usage and HTTP headers from saved results.
        return {key: value.get(key) for key in ("id", "model", "status", "output", "incomplete_details")}
