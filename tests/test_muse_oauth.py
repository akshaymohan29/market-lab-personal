import re
import unittest
from base64 import b64encode
from secrets import token_urlsafe
from urllib.parse import parse_qs, urlsplit
from unittest.mock import Mock, patch

try:
    from authlib.oauth2.rfc7636 import create_s256_code_challenge
    from lab import muse_oauth
except ModuleNotFoundError as exc:
    if exc.name not in {"authlib", "flask", "waitress"}:
        raise
    raise unittest.SkipTest("Optional Muse OAuth requirements are not installed.") from exc


class MuseOAuthTests(unittest.TestCase):
    issuer = "https://marketlab.example"
    owner_url = "http://127.0.0.1:8813"
    callback = "https://muse.ai/oauth/market-lab-test"

    def setUp(self):
        app, owner = muse_oauth.create_apps(self.issuer, 8813, 8811, "private-upstream-key")
        self.public = app.test_client()
        self.owner = owner.test_client()

    def register(self, callback=None):
        return self.public.post("/oauth/register", base_url=self.issuer, json={
            "redirect_uris": [callback or self.callback],
            "token_endpoint_auth_method": "none",
            "scope": "market:read",
        })

    def start_request(self, client_id):
        verifier = token_urlsafe(32)
        query = {
            "response_type": "code", "client_id": client_id, "redirect_uri": self.callback,
            "scope": "market:read", "code_challenge_method": "S256",
            "code_challenge": create_s256_code_challenge(verifier), "state": "connector-state",
        }
        return verifier, query

    def authorize(self, query):
        return self.public.get("/oauth/authorize", base_url=self.issuer, query_string=query)

    def owner_page(self):
        return self.owner.get("/", base_url=self.owner_url).get_data(as_text=True)

    def test_trial_requires_local_consent_and_supports_pkce_and_revocation(self):
        registration = self.register()
        self.assertEqual(registration.status_code, 201)
        self.assertNotIn("client_secret", registration.json)
        self.check_read_only_flow(registration.json["client_id"])

    def test_existing_muse_client_works_without_registration_only_with_exact_callback(self):
        client_id = "market-lab-muse"
        _, query = self.start_request(client_id)
        self.assertEqual(self.authorize(query).status_code, 400)
        self.callback = "https://agent.meta.ai/api/hatch/oauth/callback"
        _, query = self.start_request(client_id)
        self.assertEqual(self.authorize({**query, "redirect_uri": self.callback + "/other"}).status_code, 400)
        self.assertEqual(self.authorize({**query, "code_challenge_method": "plain"}).status_code, 400)
        self.assertEqual(self.authorize({**query, "scope": "market:write"}).status_code, 400)
        self.assertIn("No requests waiting", self.owner.get("/", base_url=self.owner_url).get_data(as_text=True))
        self.check_read_only_flow(client_id)

    def check_read_only_flow(self, client_id):
        verifier, query = self.start_request(client_id)
        waiting = self.authorize(query)
        self.assertEqual(waiting.status_code, 200)
        self.assertEqual(waiting.headers["Referrer-Policy"], "no-referrer")
        self.assertIsNone(waiting.location)
        consent = self.owner.get("/", base_url=self.owner_url)
        self.assertEqual(consent.headers["Referrer-Policy"], "same-origin")
        page = consent.get_data(as_text=True)
        data = {name: re.search(f'name="{name}" value="([^"]+)"', page)[1] for name in ("key", "csrf")}
        data["decision"] = "approve"
        for headers, form in [
            ({}, data), ({"Origin": "null"}, data), ({"Origin": self.issuer}, data),
            ({"Origin": self.owner_url}, {**data, "csrf": "stale"}),
        ]:
            with self.assertLogs(muse_oauth.__name__, level="WARNING"):
                rejected = self.owner.post("/", base_url=self.owner_url, headers=headers, data=form)
            self.assertEqual(rejected.status_code, 403)
            self.assertIn("Open a fresh approval page", rejected.get_data(as_text=True))
        self.assertEqual(self.authorize(query).status_code, 200)
        approved = self.owner.post("/", base_url=self.owner_url, headers={"Origin": self.owner_url}, data=data)
        self.assertEqual(approved.status_code, 303)
        self.assertIn("Approved on this Mac", self.owner_page())
        self.assertNotIn("Read access active", self.owner_page())
        callback = self.authorize(query)
        self.assertEqual(callback.status_code, 303)
        parts = urlsplit(callback.location)
        self.assertEqual(parts._replace(query="").geturl(), self.callback)
        result = parse_qs(parts.query)
        self.assertEqual(result["state"], ["connector-state"])
        page = self.owner_page()
        self.assertIn("Waiting for Muse", page)
        self.assertNotIn("No requests waiting", page)
        self.assertNotIn(result["code"][0], page)
        self.assertNotIn(query["state"], page)

        form = {
            "grant_type": "authorization_code", "client_id": client_id, "redirect_uri": self.callback,
            "code": result["code"][0], "code_verifier": token_urlsafe(32),
        }
        self.assertEqual(self.public.post("/oauth/token", base_url=self.issuer, data=form).json["error"], "invalid_grant")
        self.assertIn("Sign-in exchange failed", self.owner_page())
        self.assertNotIn("Read access active", self.owner_page())
        form["code_verifier"] = verifier
        issued = self.public.post("/oauth/token", base_url=self.issuer, data=form)
        self.assertEqual(issued.status_code, 200)
        self.assertEqual(issued.json["scope"], "market:read")
        self.assertNotIn("refresh_token", issued.json)
        self.assertEqual(self.public.post("/oauth/token", base_url=self.issuer, data=form).json["error"], "invalid_grant")

        token = issued.json["access_token"]
        self.assertIn("Read access active", self.owner_page())
        self.assertNotIn(token, self.owner_page())
        self.assertNotIn("Waiting for Muse", self.owner_page())
        headers = {"Authorization": f"Bearer {token}"}
        link = Mock()
        link.getresponse.return_value.status = 200
        link.getresponse.return_value.read.return_value = b'{"swing":{"qualified":3},"bookmarks":{"symbols":["TCS"]}}'
        with patch.object(muse_oauth.http.client, "HTTPConnection", return_value=link):
            self.assertEqual(self.public.get("/v1/paper-status", base_url=self.issuer, headers=headers).status_code, 404)
            result = self.public.get("/v1/review", base_url=self.issuer, headers=headers)
            self.assertEqual(result.json["swing"]["qualified"], 3)
            self.assertNotIn("bookmarks", result.json)
            link.request.assert_called_once_with("GET", "/v1/review", headers={"Authorization": "Bearer private-upstream-key"})
        revoked = self.public.post("/oauth/revoke", base_url=self.issuer, data={"token": token, "client_id": client_id})
        self.assertEqual(revoked.status_code, 200)
        self.assertIn("No active connection", self.owner_page())
        self.assertEqual(self.public.get("/v1/review", base_url=self.issuer, headers=headers).status_code, 401)

    def test_redirect_and_pkce_conditions_are_checked_before_consent(self):
        self.assertEqual(self.register("https://muse.ai.example.org/callback").status_code, 400)
        self.assertEqual(self.register(muse_oauth.MUSE_CALLBACK).status_code, 201)
        self.assertEqual(self.register(muse_oauth.MUSE_CALLBACK + "/different").status_code, 400)
        self.assertEqual(self.register("https://other.meta.ai/api/hatch/oauth/callback").status_code, 400)
        client_id = self.register().json["client_id"]
        _, query = self.start_request(client_id)
        self.assertEqual(self.authorize({**query, "redirect_uri": self.callback + "/different"}).status_code, 400)
        self.assertEqual(self.authorize({**query, "code_challenge_method": "plain"}).status_code, 400)
        self.assertIn("No requests waiting", self.owner.get("/", base_url=self.owner_url).get_data(as_text=True))
        self.assertEqual(self.public.get("/v1/review", base_url=self.issuer).status_code, 401)

    def test_expired_handoff_explains_retry_without_logging_secrets(self):
        self.callback = muse_oauth.MUSE_CALLBACK
        _, query = self.start_request(muse_oauth.MUSE_CLIENT_ID)
        with self.assertLogs(muse_oauth.__name__, level="INFO") as log:
            self.assertEqual(self.authorize(query).status_code, 200)
            page = self.owner_page()
            form = {name: re.search(f'name="{name}" value="([^"]+)"', page)[1] for name in ("key", "csrf")}
            form["decision"] = "approve"
            self.owner.post("/", base_url=self.owner_url, headers={"Origin": self.owner_url}, data=form)
            with patch.object(muse_oauth, "CODE_SECONDS", 0):
                callback = self.authorize(query)
            code = parse_qs(urlsplit(callback.location).query)["code"][0]
            result = self.owner_page()
        self.assertIn("Sign-in timed out", result)
        self.assertNotIn("Read access active", result)
        self.assertNotIn('http-equiv="refresh"', result)
        messages = "\n".join(log.output)
        self.assertIn("Local Muse decision approve", messages)
        self.assertIn("GET /oauth/authorize 303", messages)
        self.assertIn("expired before exchange", messages)
        for value in (form["key"], form["csrf"], code, query["state"], query["code_challenge"]):
            self.assertNotIn(value, messages)
            self.assertNotIn(value, result)

    def test_discovery_is_public_and_the_market_review_requires_access(self):
        root = self.public.get("/", base_url=self.issuer)
        self.assertEqual(root.json["oauth_metadata"], self.issuer + "/.well-known/oauth-authorization-server")
        resource = self.public.get("/.well-known/oauth-protected-resource", base_url=self.issuer)
        self.assertEqual(resource.json["authorization_servers"], [self.issuer])
        self.assertEqual(resource.json["scopes_supported"], ["market:read"])
        self.assertEqual(self.public.get("/v1/review", base_url=self.issuer).status_code, 401)

    def test_automatic_registration_supports_default_and_post_client_authentication(self):
        for method in ("client_secret_basic", "client_secret_post"):
            with self.subTest(method=method):
                metadata = {"redirect_uris": [self.callback]}
                if method == "client_secret_post":
                    metadata["token_endpoint_auth_method"] = method
                registered = self.public.post("/oauth/register", base_url=self.issuer, json=metadata)
                self.assertEqual(registered.status_code, 201)
                self.assertEqual(registered.json["token_endpoint_auth_method"], method)
                client_id = registered.json["client_id"]
                client_secret = registered.json["client_secret"]
                verifier, query = self.start_request(client_id)
                self.assertEqual(self.authorize(query).status_code, 200)
                page = self.owner.get("/", base_url=self.owner_url).get_data(as_text=True)
                consent = {name: re.search(f'name="{name}" value="([^"]+)"', page)[1] for name in ("key", "csrf")}
                self.assertEqual(self.owner.post("/", base_url=self.owner_url, headers={"Origin": self.owner_url},
                                                data={**consent, "decision": "approve"}).status_code, 303)
                code = parse_qs(urlsplit(self.authorize(query).location).query)["code"][0]
                form = {"grant_type": "authorization_code", "client_id": client_id, "redirect_uri": self.callback,
                        "code": code, "code_verifier": verifier}
                headers = {}
                self.assertEqual(self.public.post("/oauth/token", base_url=self.issuer, data=form).status_code, 401)
                if method == "client_secret_basic":
                    encoded = b64encode(f"{client_id}:{client_secret}".encode()).decode("ascii")
                    headers = {"Authorization": f"Basic {encoded}"}
                else:
                    form["client_secret"] = client_secret
                issued = self.public.post("/oauth/token", base_url=self.issuer, data=form, headers=headers)
                self.assertEqual(issued.status_code, 200)
                self.assertEqual(issued.json["scope"], "market:read")
