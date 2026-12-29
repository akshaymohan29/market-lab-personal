"""OAuth authorization for the single-user, read-only Muse bridge."""
import argparse
import hmac
import http.client
import json
import logging
import os
import re
import secrets
import threading
import time
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from authlib.integrations.flask_oauth2 import AuthorizationServer, ResourceProtector
from authlib.oauth2.rfc6749 import ClientMixin, OAuth2Error, TokenMixin, grants
from authlib.oauth2.rfc6750 import BearerTokenValidator
from authlib.oauth2.rfc7009 import RevocationEndpoint
from authlib.oauth2.rfc7591 import ClientRegistrationEndpoint, InvalidClientMetadataError
from authlib.oauth2.rfc7636 import CodeChallenge
from flask import Flask, Response, abort, redirect, render_template_string, request, session
from waitress import create_server

SCOPE = "market:read"
OWNER = "market-lab-owner"
APPROVAL_SECONDS = 300
CODE_SECONDS = 90
TOKEN_SECONDS = 3600
MUSE_DOMAINS = ("muse.ai", "meta.com", "facebook.com")
MUSE_CALLBACK = "https://agent.meta.ai/api/hatch/oauth/callback"
MUSE_CLIENT_ID = "market-lab-muse"
READ_ROUTES = ("/v1/review", "/v1/market-summary", "/v1/daily-chart")
CLIENT_AUTH_METHODS = ("none", "client_secret_basic", "client_secret_post")
DISCOVERY_ROUTES = frozenset(("/", "/.well-known/oauth-authorization-server",
                              "/.well-known/oauth-protected-resource", "/.well-known/openid-configuration",
                              "/oauth/register", "/register", "/mcp"))


def https_host(uri):
    parts = urlsplit(uri)
    if (parts.scheme != "https" or not parts.hostname or parts.username is not None
            or parts.password is not None or parts.port not in (None, 443) or parts.fragment):
        raise ValueError("Use an HTTPS hostname without credentials or a fragment.")
    return parts.hostname


@dataclass
class Client(ClientMixin):
    client_id: str
    redirects: list[str]
    expires: float | None
    auth_method: str
    secret: str | None = field(repr=False)

    def get_client_id(self):
        return self.client_id

    def get_default_redirect_uri(self):
        return self.redirects[0]

    def check_redirect_uri(self, redirect_uri):
        return redirect_uri in self.redirects

    def get_allowed_scope(self, scope):
        return SCOPE if scope in (None, "", SCOPE) else ""

    def check_endpoint_auth_method(self, method, endpoint):
        return method == self.auth_method

    def check_client_secret(self, client_secret):
        return (self.secret is not None and isinstance(client_secret, str)
                and hmac.compare_digest(self.secret.encode(), client_secret.encode()))

    def check_response_type(self, response_type):
        return response_type == "code"

    def check_grant_type(self, grant_type):
        return grant_type == "authorization_code"


@dataclass
class AuthorizationCode:
    value: str
    client_id: str
    redirect_uri: str
    code_challenge: str
    code_challenge_method: str
    expires: float
    exchange_failed: bool = False

    def get_redirect_uri(self):
        return self.redirect_uri

    def get_scope(self):
        return SCOPE


@dataclass
class AccessToken(TokenMixin):
    value: str
    client_id: str
    expires: float

    def check_client(self, client):
        return self.client_id == client.get_client_id()

    def get_scope(self):
        return SCOPE

    def is_expired(self):
        return time.monotonic() >= self.expires

    def is_revoked(self):
        return False


@dataclass
class Approval:
    query: bytes
    redirect_uri: str
    number: str
    expires: float
    allowed: bool | None = None


def log_registration(status, data):
    """Log protocol options and callback hosts, never paths or credentials."""
    data = data if isinstance(data, dict) else {}
    method = data.get("token_endpoint_auth_method")
    if method is not None and method not in CLIENT_AUTH_METHODS:
        method = "unsupported"
    grant_values = data.get("grant_types")
    grants = []
    grant_names = ("authorization_code", "refresh_token", "client_credentials", "implicit")
    if isinstance(grant_values, list):
        grants = [value if value in grant_names else "unsupported" for value in grant_values[:4]]
    redirects = data.get("redirect_uris")
    hosts = []
    if isinstance(redirects, list):
        for uri in redirects[:4]:
            try:
                host = https_host(uri) if isinstance(uri, str) else ""
            except ValueError:
                host = ""
            hosts.append(host if re.fullmatch(r"[a-z0-9.-]{1,180}", host) else "invalid")
    logging.getLogger(__name__).info(
        "Muse registration HTTP %d, auth method %s, grants %s, callback hosts %s",
        status, method or "omitted", grants, hosts,
    )


def create_apps(issuer, owner_port, bridge_port, bridge_token):
    host = https_host(issuer)
    if issuer != f"https://{host}":
        raise ValueError("Use the HTTPS base URL with no path or trailing slash.")

    owner_host = f"127.0.0.1:{owner_port}"
    owner_url = f"http://{owner_host}"
    public = Flask(__name__, static_folder=None)
    owner = Flask(__name__ + ".owner", static_folder=None)
    public.config.update(
        TRUSTED_HOSTS=[host], MAX_CONTENT_LENGTH=8192, SECRET_KEY=secrets.token_bytes(32),
        SESSION_COOKIE_SECURE=True, SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax",
        OAUTH2_SCOPES_SUPPORTED=[SCOPE], OAUTH2_TOKEN_EXPIRES_IN={"authorization_code": TOKEN_SECONDS},
        OAUTH2_REFRESH_TOKEN_GENERATOR=False,
    )
    owner.config.update(TRUSTED_HOSTS=["127.0.0.1"], MAX_CONTENT_LENGTH=2048)
    csrf = secrets.token_urlsafe(32)
    lock = threading.Lock()
    clients, codes, tokens, approvals = {}, {}, {}, {}
    # Keep just the outcome after an unused authorization code expires.
    exchange_timed_out = False
    # An existing public client can start with authorization, even if Muse
    # cannot register dynamically. Only its ID survives a service restart.
    muse_client = Client(MUSE_CLIENT_ID, [MUSE_CALLBACK], None, "none", None)

    def query_client(client_id):
        return muse_client if client_id == MUSE_CLIENT_ID else clients.get(client_id)

    meta = {
        "issuer": issuer,
        "authorization_endpoint": issuer + "/oauth/authorize",
        "token_endpoint": issuer + "/oauth/token",
        "registration_endpoint": issuer + "/oauth/register",
        "revocation_endpoint": issuer + "/oauth/revoke",
        "response_types_supported": ["code"],
        "grant_types_supported": ["authorization_code"],
        "token_endpoint_auth_methods_supported": list(CLIENT_AUTH_METHODS),
        "revocation_endpoint_auth_methods_supported": list(CLIENT_AUTH_METHODS),
        "code_challenge_methods_supported": ["S256"],
        "scopes_supported": [SCOPE],
    }

    def prune(*stores):
        nonlocal exchange_timed_out
        now = time.monotonic()
        for store in stores:
            for key in [key for key, value in store.items() if now >= value.expires]:
                del store[key]
                if store is codes and not codes and not tokens:
                    exchange_timed_out = True
                    logging.getLogger(__name__).info("Muse authorization code expired before exchange")

    def save_token(token, grant_request):
        nonlocal exchange_timed_out
        exchange_timed_out = False
        prune(tokens)
        value = token["access_token"]
        client_id = grant_request.client.get_client_id()
        tokens[value] = AccessToken(value, client_id, time.monotonic() + token["expires_in"])
        if client_id in clients:
            clients[client_id].expires = time.monotonic() + TOKEN_SECONDS

    server = AuthorizationServer(public, query_client=query_client, save_token=save_token)

    class Registration(ClientRegistrationEndpoint):
        def authenticate_token(self, request):
            return True

        def get_server_metadata(self):
            return meta

        def extract_client_metadata(self, request):
            metadata = super().extract_client_metadata(request)
            redirects = metadata.get("redirect_uris") or []
            try:
                hosts = [https_host(uri) for uri in redirects]
            except (AttributeError, TypeError, ValueError):
                raise InvalidClientMetadataError("A valid HTTPS callback is required.") from None
            if not hosts or len(hosts) > 4 or not all(
                uri == MUSE_CALLBACK or any(
                    host == domain or host.endswith("." + domain) for domain in MUSE_DOMAINS
                )
                for uri, host in zip(redirects, hosts)
            ):
                raise InvalidClientMetadataError("Use the HTTPS callback provided by Meta Muse.")
            if (metadata.get("scope") not in (None, "", SCOPE)
                    or metadata.get("grant_types", ["authorization_code"]) != ["authorization_code"]
                    or metadata.get("response_types", ["code"]) != ["code"]):
                raise InvalidClientMetadataError("Use the authorization code grant with market:read.")
            return {"redirect_uris": redirects, "token_endpoint_auth_method": metadata["token_endpoint_auth_method"],
                    "grant_types": ["authorization_code"], "response_types": ["code"], "scope": SCOPE}

        def save_client(self, client_info, client_metadata, request):
            prune(clients)
            if len(clients) >= 32:
                raise InvalidClientMetadataError("The trial has reached its client registration limit.")
            key = client_info["client_id"]
            client = Client(key, client_metadata["redirect_uris"], time.monotonic() + 1800,
                            client_metadata["token_endpoint_auth_method"], client_info.get("client_secret"))
            clients[key] = client
            return client

    class ProofKey(CodeChallenge):
        SUPPORTED_CODE_CHALLENGE_METHOD = ["S256"]

        def is_code_challenge_required(self, request):
            return True

    class CodeGrant(grants.AuthorizationCodeGrant):
        TOKEN_ENDPOINT_AUTH_METHODS = list(CLIENT_AUTH_METHODS)

        def save_authorization_code(self, code, request):
            prune(codes)
            data = request.payload.data
            codes[code] = AuthorizationCode(
                code, request.client.get_client_id(), data["redirect_uri"], data["code_challenge"],
                data["code_challenge_method"], time.monotonic() + CODE_SECONDS,
            )

        def query_authorization_code(self, code, client):
            prune(codes)
            match = codes.get(code)
            if match and match.client_id == client.get_client_id():
                return match
            return None

        def delete_authorization_code(self, authorization_code):
            del codes[authorization_code.value]

        def authenticate_user(self, authorization_code):
            return OWNER

    class Revocation(RevocationEndpoint):
        def query_token(self, token_string, token_type_hint):
            return tokens.get(token_string)

        def revoke_token(self, token, request):
            tokens.pop(token.value, None)

    class ReadToken(BearerTokenValidator):
        def authenticate_token(self, token_string):
            with lock:
                prune(tokens)
                return tokens.get(token_string)

    protect = ResourceProtector()
    protect.register_token_validator(ReadToken())
    server.register_grant(CodeGrant, [ProofKey()])
    server.register_endpoint(Registration)
    server.register_endpoint(Revocation)

    @public.after_request
    @owner.after_request
    def private_response(response):
        response.headers["Cache-Control"] = "no-store"
        # no-referrer makes a browser send Origin: null on a form POST.
        # Only the local consent form needs to preserve its own origin.
        response.headers["Referrer-Policy"] = "same-origin" if request.endpoint == "consent" else "no-referrer"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Content-Security-Policy"] = "default-src 'none'; form-action 'self'; frame-ancestors 'none'"
        return response

    @public.after_request
    def log_oauth_path(response):
        if (request.path in DISCOVERY_ROUTES or request.endpoint in ("token", "revoke", "read")
                or response.status_code >= 300):
            path = request.path if request.path in DISCOVERY_ROUTES else (
                request.url_rule.rule if request.url_rule else "(unmatched)"
            )
            method = request.method if request.method in ("GET", "HEAD", "POST", "OPTIONS") else "(other)"
            logging.getLogger(__name__).info("Muse HTTP %s %s %d", method, path, response.status_code)
        return response

    @public.get("/")
    def service():
        return {"name": "Market Lab", "oauth_metadata": issuer + "/.well-known/oauth-authorization-server"}

    @public.get("/.well-known/oauth-authorization-server")
    def metadata():
        return meta

    @public.get("/.well-known/oauth-protected-resource")
    def resource_metadata():
        return {"resource": issuer, "resource_name": "Market Lab", "authorization_servers": [issuer],
                "scopes_supported": [SCOPE], "bearer_methods_supported": ["header"]}

    @public.post("/oauth/register")
    def register():
        with lock:
            response = server.create_endpoint_response("client_registration")
        log_registration(response.status_code, request.get_json(silent=True))
        return response

    @public.get("/oauth/authorize")
    def authorize():
        if "scope" in request.args and request.args.getlist("scope") != [SCOPE]:
            return {"error": "invalid_scope"}, 400
        if (not all(request.args.get(key) for key in ("redirect_uri", "state", "client_id"))
                or request.args.get("code_challenge_method") != "S256"
                or not re.fullmatch(r"[A-Za-z0-9_-]{43}", request.args.get("code_challenge", ""))):
            return {"error": "invalid_request"}, 400
        with lock:
            prune(clients, approvals)
            try:
                grant = server.get_consent_grant()
            except OAuth2Error as error:
                return {"error": error.error, "error_description": error.description}, 400
            if grant.request.client is None:
                return {"error": "invalid_request"}, 400
            key = session.get("approval")
            approval = approvals.get(key)
            if approval is None or approval.query != request.query_string:
                if len(approvals) >= 32:
                    return {"error": "temporarily_unavailable"}, 503
                key = secrets.token_urlsafe(24)
                approval = Approval(request.query_string, request.args["redirect_uri"],
                                    secrets.token_hex(3).upper(), time.monotonic() + APPROVAL_SECONDS)
                approvals[key] = approval
                session["approval"] = key
                logging.getLogger(__name__).info("Muse authorization awaiting local approval")
            if approval.allowed is not None:
                del approvals[key]
                session.pop("approval", None)
                return server.create_authorization_response(grant=grant, grant_user=OWNER if approval.allowed else None)
            number = approval.number
        return render_template_string(
            """<!doctype html><title>Approve Market Lab in Muse</title>
            <meta http-equiv="refresh" content="3">
            <h1>Approve Market Lab</h1>
            <p>On the Mac running Market Lab, open <a href="{{ url }}" target="_blank" rel="noreferrer">{{ url }}</a>.</p>
            <p>Match request <strong>{{ number }}</strong> and choose Approve.</p>
            <p>Return to this tab after approval. It will take you back to Muse automatically.</p>
            <p>If the number stays on screen after approval, refresh this tab once.</p>""",
            url=owner_url, number=number,
        )

    @public.post("/oauth/token")
    def token():
        with lock:
            prune(clients)
            response = server.create_token_response()
            if response.status_code >= 400:
                code = codes.get(request.form.get("code"))
                if code is not None:
                    code.exchange_failed = True
            return response

    @public.post("/oauth/revoke")
    def revoke():
        with lock:
            return server.create_endpoint_response("revocation")

    @public.get("/v1/<path:name>")
    @protect(SCOPE)
    def read(name):
        path = "/v1/" + name
        if path not in READ_ROUTES:
            abort(404)
        try:
            query = request.query_string.decode("ascii")
        except UnicodeDecodeError:
            abort(400)
        if query:
            path += "?" + query
        connection = http.client.HTTPConnection("127.0.0.1", bridge_port, timeout=6)
        try:
            connection.request("GET", path, headers={"Authorization": f"Bearer {bridge_token}"})
            upstream = connection.getresponse()
            body = upstream.read(2 * 1024 * 1024 + 1)
            if len(body) > 2 * 1024 * 1024 or upstream.status not in (200, 400, 404):
                return {"error": "Market Lab is unavailable."}, 503
            if name == "review" and upstream.status == 200:
                review = json.loads(body)
                review.pop("bookmarks", None)
                return review
            return Response(body, status=upstream.status, mimetype="application/json")
        except (OSError, ValueError, http.client.HTTPException):
            return {"error": "Market Lab is unavailable."}, 503
        finally:
            connection.close()

    @owner.before_request
    def local_owner():
        if request.host != owner_host:
            abort(403)
        if request.method == "POST" and (request.headers.get("Origin") != owner_url
                or not hmac.compare_digest(request.form.get("csrf", "").encode(), csrf.encode())):
            logging.getLogger(__name__).warning("Local approval rejected by origin or form check")
            return ('<h1>Approval could not be verified</h1>'
                    '<p><a href="/">Open a fresh approval page</a> and match the current request number '
                    'with your Muse sign-in tab.</p>'), 403

    @owner.get("/")
    def consent():
        with lock:
            prune(approvals, tokens, codes)
            pending = [(key, approval) for key, approval in approvals.items() if approval.allowed is None]
            approved = any(item.allowed for item in approvals.values())
            waiting = bool(codes)
            failed = any(code.exchange_failed for code in codes.values())
            connected = bool(tokens)
            timed_out = exchange_timed_out
        return render_template_string(
            """<!doctype html><title>Market Lab connector approvals</title>
            {% if not pending and (approved or waiting) %}<meta http-equiv="refresh" content="3">{% endif %}
            <h1>Market Lab connector approvals</h1>
            {% if connected %}
            <h2>Read access active</h2>
            <p>Ask Muse to read the latest scan date and qualified stock count from <code>GET /v1/market-summary</code>.</p>
            {% endif %}
            {% if approved %}
            <h2>Approved on this Mac</h2>
            <p>Return to the original sign-in tab with the request number. Keep it open so it can return to Muse.</p>
            {% elif failed %}
            <h2>Sign-in exchange failed</h2>
            <p>Check the message in the original Muse tab. Leave the address and codes private.</p>
            {% elif waiting %}
            <h2>Waiting for Muse</h2>
            <p>Market Lab sent the browser back to Muse. Return to that tab to finish connecting.
            Muse has up to {{ code_seconds }} seconds to complete this step.</p>
            {% elif not connected and not pending %}
            <h2>No active connection</h2>
            {% if timed_out %}<p>Sign-in timed out. Muse did not complete the exchange within {{ code_seconds }} seconds.</p>{% endif %}
            <p>No requests waiting. Open a fresh Connect link for Market Lab Read in Muse, then refresh this page.</p>
            {% endif %}
            {% if pending %}
            <p>Approve a request only when its number matches the one shown in your Muse setup.</p>
            {% endif %}
            {% for key, approval in pending %}
            <h2>Request {{ approval.number }}</h2>
            <p>Callback <code>{{ approval.redirect_uri }}</code></p>
            <p>Approve read access to market reviews and daily candles.</p>
            <form method="post">
              <input type="hidden" name="csrf" value="{{ csrf }}">
              <input type="hidden" name="key" value="{{ key }}">
              <button name="decision" value="approve">Approve</button>
              <button name="decision" value="deny">Deny</button>
            </form>
            {% endfor %}
            {% if connected %}
            <form method="post"><input type="hidden" name="csrf" value="{{ csrf }}">
              <button name="decision" value="disconnect">Disconnect Muse</button>
            </form>
            {% endif %}""",
            pending=pending, csrf=csrf, connected=connected, approved=approved,
            waiting=waiting, failed=failed, timed_out=timed_out, code_seconds=CODE_SECONDS,
        )

    @owner.post("/")
    def decide():
        nonlocal exchange_timed_out
        decision = request.form.get("decision")
        with lock:
            if decision == "disconnect":
                tokens.clear()
                codes.clear()
                approvals.clear()
            else:
                prune(approvals)
                approval = approvals.get(request.form.get("key"))
                if approval is None or approval.allowed is not None or decision not in ("approve", "deny"):
                    abort(400)
                approval.allowed = decision == "approve"
            exchange_timed_out = False
            logging.getLogger(__name__).info("Local Muse decision %s", decision)
        return redirect("/", code=303)

    return public, owner


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--issuer", required=True)
    parser.add_argument("--port", default=8812, type=int)
    parser.add_argument("--owner-port", default=8813, type=int)
    parser.add_argument("--bridge-port", default=8811, type=int)
    args = parser.parse_args()
    bridge_token = os.environ.get("MARKETLAB_MUSE_TOKEN")
    if not bridge_token or len(bridge_token) < 32:
        parser.error("Set the existing bridge credential through the local service environment.")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("authlib").setLevel(logging.WARNING)
    try:
        public, owner = create_apps(args.issuer, args.owner_port, args.bridge_port, bridge_token)
    except ValueError as error:
        parser.error(str(error))
    admin = create_server(owner, host="127.0.0.1", port=args.owner_port, threads=2, clear_untrusted_proxy_headers=True)
    endpoint = create_server(public, host="127.0.0.1", port=args.port, threads=8, url_scheme="https",
                             clear_untrusted_proxy_headers=True, max_request_header_size=16384, max_request_body_size=8192)
    threading.Thread(target=admin.run, daemon=True).start()
    print(f"Market Lab OAuth issuer {args.issuer}. Local approvals at http://127.0.0.1:{args.owner_port}/", flush=True)
    endpoint.run()


if __name__ == "__main__":
    main()
