#!/usr/bin/env python3
"""One-time local Canva OAuth PKCE authorization. Never commit .canva-tokens.json."""
import base64, hashlib, http.server, json, os, secrets, threading, urllib.parse, urllib.request, webbrowser
from pathlib import Path

HOST, PORT = "127.0.0.1", 8765
REDIRECT = f"http://{HOST}:{PORT}/callback"
SCOPES = "design:meta:read design:content:read"
CLIENT_ID = os.environ.get("CANVA_CLIENT_ID", "").strip()
CLIENT_SECRET = os.environ.get("CANVA_CLIENT_SECRET", "").strip()
if not CLIENT_ID or not CLIENT_SECRET:
    raise SystemExit("Set CANVA_CLIENT_ID and CANVA_CLIENT_SECRET environment variables first.")
verifier = secrets.token_urlsafe(64)
challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
state = secrets.token_urlsafe(32)
result = {}
done = threading.Event()

class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        path = urllib.parse.urlparse(self.path)
        params = urllib.parse.parse_qs(path.query)
        if path.path != "/callback" or params.get("state", [None])[0] != state:
            self.send_error(400, "Invalid OAuth callback")
            return
        if "error" in params:
            result["error"] = params["error"][0]
        else:
            result["code"] = params.get("code", [None])[0]
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.end_headers()
        self.wfile.write(b"Canva authorization received. Return to the terminal.")
        done.set()
    def log_message(self, *_):
        pass

auth_url = "https://www.canva.com/api/oauth/authorize?" + urllib.parse.urlencode({
    "response_type": "code", "client_id": CLIENT_ID, "redirect_uri": REDIRECT,
    "scope": SCOPES, "state": state, "code_challenge": challenge,
    "code_challenge_method": "s256"
})
with http.server.HTTPServer((HOST, PORT), Handler) as server:
    server.timeout = 1
    print("Opening Canva authorization. If needed, paste this URL into your browser:\n" + auth_url)
    webbrowser.open(auth_url)
    for _ in range(300):
        server.handle_request()
        if done.is_set():
            break
if not result.get("code"):
    raise SystemExit("Authorization failed or timed out: " + result.get("error", "no code"))
body = urllib.parse.urlencode({
    "grant_type": "authorization_code", "code": result["code"],
    "code_verifier": verifier, "redirect_uri": REDIRECT
}).encode()
basic = base64.b64encode(f"{CLIENT_ID}:{CLIENT_SECRET}".encode()).decode()
req = urllib.request.Request("https://api.canva.com/rest/v1/oauth/token", data=body, headers={
    "Authorization": "Basic " + basic,
    "Content-Type": "application/x-www-form-urlencoded"
})
with urllib.request.urlopen(req, timeout=30) as response:
    token = json.load(response)
if not token.get("refresh_token"):
    raise SystemExit("No refresh token received")
path = Path(".canva-tokens.json")
with path.open("x", encoding="utf-8") as file:
    json.dump(token, file)
os.chmod(path, 0o600)
print("Authorization successful. Tokens saved locally in .canva-tokens.json. NEVER commit or share this file.")
