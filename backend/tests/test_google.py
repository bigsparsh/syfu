"""No Google login, credential storage or remote I/O in these tests."""

import base64
import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

from fastapi import FastAPI
from fastapi.testclient import TestClient
from syfu import google_actions as actions
from syfu import google_auth as auth
from syfu import google_sync as sync


class GoogleTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.enterContext(patch.object(auth.database, "DATA", Path(temp.name)))
        self.enterContext(patch.dict("os.environ", SYFU_HOME=temp.name))
        self.enterContext(patch.object(auth, "active", True))
        self.enterContext(patch.dict(auth.tokens, clear=True))
        self.enterContext(patch.dict(sync.sessions, clear=True))
        self.keys = {}

        def secret(key, value=None):
            if value is not None:
                self.keys[key] = value
            return self.keys.get(key)

        self.enterContext(patch.object(auth, "secret", side_effect=secret))
        self.network = self.enterContext(
            patch.object(auth.httpx, "stream", side_effect=AssertionError("No network"))
        )
        self.app = FastAPI()
        self.app.include_router(auth.router, prefix="/api")
        self.client = self.enterContext(TestClient(self.app))
        self.path = "/api/google/one"
        self.flags = {
            name: dict(read=True, ai=True, memory=True, write=name != "photos")
            for name in auth.SCOPES
        }
        with auth.store() as c:
            for uid in ["one", "two"]:
                c.execute(
                    "INSERT INTO accounts(id,email,permissions) VALUES(?,?,?)",
                    (uid, uid + "@example.com", json.dumps(self.flags)),
                )

    def seed(self, service, **kw):
        with auth.store() as c:
            sync.put(
                c, "one", service, dict(id="abc", title="Example", text="Body", **kw)
            )

    def publish(self, service, **kw):
        return self.client.post(
            self.path + "/publish/" + service,
            json={"confirmed": True, "title": "Example", **kw},
        )

    def test_oauth_callback_and_refresh(self):
        import httpx

        self.keys["client"] = json.dumps(
            dict(client_id="example.apps.googleusercontent.com", client_secret="abc")
        )
        choices = dict(permissions={"gmail": {"read": True}, "docs": {"read": True}})
        data = self.client.post("/api/google/connect", json=choices).json()
        args = parse_qs(urlsplit(data["url"]).query)
        self.assertEqual(args["code_challenge_method"], ["S256"])
        self.assertNotIn("gmail.send", args["scope"][0])
        self.assertIn("drive.metadata.readonly", args["scope"][0])
        callback = args["redirect_uri"][0]
        with httpx.Client(trust_env=False) as local:
            self.assertEqual(
                local.get(callback, params={"state": "bad"}).status_code, 400
            )
            tokens = dict(
                access_token="test",
                refresh_token="only-in-vault",
                scope=args["scope"][0],
            )
            profile = Mock()
            profile.json.return_value = dict(
                sub="test", email_verified=True, email="test@example.com"
            )
            with (
                patch.object(auth, "exchange", return_value=tokens),
                patch.object(auth.httpx, "get", return_value=profile),
            ):
                self.assertEqual(
                    local.get(
                        callback, params={"state": args["state"][0], "code": "fake"}
                    ).status_code,
                    200,
                )
        self.assertEqual(auth.result(data["ticket"])["status"], "Connected")
        self.assertNotIn("only-in-vault", self.client.get("/api/google").text)
        auth.tokens.clear()
        with patch.object(auth, "exchange", return_value=tokens) as exchange:
            self.assertEqual(auth.access("test"), "test")
            self.assertEqual(exchange.call_args.args[0]["grant_type"], "refresh_token")
        self.assertEqual(self.client.delete("/api/google/test").status_code, 200)
        self.assertFalse(self.keys["test"])

    def test_read_cache_and_account_boundary(self):
        def fake(uid, url, **kw):
            if url == sync.CAL:
                return dict(
                    items=[
                        dict(
                            id=str(i),
                            start=dict(dateTime="2096-01-01T10:00:00"),
                            end=dict(dateTime="2096-01-01T11:30:00"),
                            summary="Meeting",
                        )
                        for i in range(2)
                    ]
                )
            if url == sync.TASKS:
                return dict(
                    items=[dict(id="t", title="Plan", due="2096-01-01T00:00:00Z")]
                )
            if url == sync.FILES:
                return dict(
                    files=[
                        dict(
                            id="f",
                            name="Plan",
                            mimeType="text/plain",
                            modifiedTime="2096-01-01",
                        )
                    ]
                )
            if url.endswith("/messages"):
                return dict(messages=[dict(id="m")])
            return dict(
                id="m",
                threadId="thread",
                payload=dict(headers=[dict(name="From", value="user@example.com")]),
            )

        with patch.object(sync, "call", side_effect=fake):
            self.assertFalse(sync.sync("one")["error"])
        for service in auth.SCOPES.keys() - {"photos"}:
            self.assertTrue(sync.items("one", service))
            self.assertFalse(sync.items("two", service))
        self.assertEqual(len(sync.events(date(2096, 1, 1))), 2)
        self.assertTrue(sync.browse("one", "calendar")[0]["conflict"])
        self.assertEqual(sync.items("one", "gmail")[0]["to"], "user@example.com")
        self.assertEqual(sync.items("one", "tasks")[0]["due"], "2096-01-01")
        with patch.object(sync, "call", side_effect=auth.HTTPException(502, "offline")):
            self.assertIn("offline", sync.sync("one")["error"])
        self.assertEqual(len(sync.items("one", "calendar")), 2)

    def test_denied_actions_and_cache_removal(self):
        self.seed("gmail")
        self.assertEqual(
            self.client.post(self.path + "/publish/gmail", json={}).status_code, 409
        )
        self.client.put(
            self.path + "/preferences", json={"permissions": {"gmail": {"read": True}}}
        )
        self.assertEqual(self.publish("gmail").status_code, 403)
        for route in ["assist", "remember"]:
            self.assertEqual(
                self.client.post(
                    self.path + "/" + route + "/gmail", json={"key": "abc"}
                ).status_code,
                403,
            )
        self.assertEqual(
            self.client.put(
                self.path + "/preferences", json={"permissions": self.flags}
            ).status_code,
            403,
        )
        self.client.put(self.path + "/preferences", json={"permissions": {}})
        with auth.store() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM items").fetchone()[0], 0)

    def test_send_and_meet(self):
        self.seed("gmail", thread="thread", message="<id@example.com>")
        with patch.object(actions, "call", return_value={"id": "test"}) as api:
            self.assertEqual(
                self.publish(
                    "gmail", key="abc", to="you@example.com", text="Reply"
                ).status_code,
                200,
            )
            msg = api.call_args.kwargs["json"]
            self.assertIn(b"Reply", base64.urlsafe_b64decode(msg["raw"]))
            self.assertEqual(msg["threadId"], "thread")
            self.assertEqual(
                self.publish(
                    "calendar",
                    meet=True,
                    to="you@example.com",
                    start="2096-02-01T09:00",
                    end="2096-02-01T10:00",
                ).status_code,
                200,
            )
            self.assertIn("conferenceData", api.call_args.kwargs["json"])
            self.assertEqual(self.publish("calendar", start="bad").status_code, 422)
            self.assertEqual(api.call_count, 2)

    def test_google_tasks_and_version_conflict(self):
        self.seed("tasks", etag="first")
        with patch.object(actions, "call", return_value={"id": "abc"}) as api:
            self.assertEqual(
                self.publish("tasks", key="abc", etag="stale").status_code, 409
            )
            api.assert_not_called()
            self.assertEqual(
                self.publish(
                    "tasks", key="abc", etag="first", done=True, due="2096-01-01"
                ).status_code,
                200,
            )
            self.assertEqual(api.call_args.kwargs["headers"], {"If-Match": "first"})
            self.assertEqual(api.call_args.kwargs["json"]["status"], "completed")

    def test_google_files(self):
        for service, field in [
            ("docs", "documentId"),
            ("sheets", "spreadsheetId"),
            ("slides", "presentationId"),
        ]:
            with patch.object(
                actions, "call", side_effect=[{field: "created"}, {}]
            ) as api:
                self.assertTrue(self.publish(service, text="a,b").is_success)
                self.assertIn("created", api.call_args.args[1])
                if service == "sheets":
                    self.assertEqual(
                        api.call_args.kwargs["json"]["values"], [["a", "b"]]
                    )
        with patch.object(actions, "call", return_value={"id": "drive"}) as api:
            self.assertTrue(self.publish("drive", text="File").is_success)
            self.assertIn(b"File", api.call_args.kwargs["content"])

    def test_picker_and_links(self):
        fake = dict(
            id="abc",
            type="PHOTO",
            mediaFile=dict(baseUrl="https://lh3.googleusercontent.com/image"),
        )
        with patch.object(
            sync,
            "call",
            side_effect=[
                dict(id="session", pickerUri="https://photos.google.com/picker"),
                dict(mediaItemsSet=True),
                dict(mediaItems=[fake]),
                b"\xff\xd8test",
            ],
        ):
            self.assertTrue(sync.pick("one"))
            self.assertEqual(sync.import_photos("one")["count"], 1)
        self.assertEqual(sync.photo("one", "abc").body, b"\xff\xd8test")
        self.assertEqual(self.client.get("/api/google/two/photo/abc").status_code, 404)
        self.client.post(
            self.path + "/attach/photos",
            json=dict(key="abc", attachment="Project demo"),
        )
        self.assertEqual(sync.items("one", "photos")[0]["attachment"], "Project demo")

    def test_auto_sync(self):
        self.client.put(
            self.path + "/preferences", json=dict(permissions=self.flags, auto=True)
        )
        with patch.object(sync, "sync") as job:
            sync.due_sync()
            job.assert_called_once_with("one")

    def test_chat_search_requires_per_account_opt_in(self):
        from syfu.tools.google import search_google_workspace

        self.seed("gmail")
        args = dict(service="gmail", query="Example", prompt_id="demo")
        self.assertTrue(search_google_workspace.invoke(args).startswith("Error"))
        self.flags["gmail"]["chat"] = True
        self.client.put(self.path + "/preferences", json=dict(permissions=self.flags))
        rows = json.loads(search_google_workspace.invoke(args))
        self.assertEqual([r["account"] for r in rows], ["one@example.com"])
        self.flags["gmail"]["ai"] = False
        self.client.put(self.path + "/preferences", json=dict(permissions=self.flags))
        self.assertTrue(search_google_workspace.invoke(args).startswith("Error"))

    def test_workspace_previews(self):
        docs = {
            "body": {
                "content": [
                    {"paragraph": {"elements": [{"textRun": {"content": "report"}}]}}
                ]
            }
        }
        slides = {
            "slides": [
                {
                    "pageElements": [
                        {
                            "shape": {
                                "text": {
                                    "textElements": [{"textRun": {"content": "deck"}}]
                                }
                            }
                        }
                    ]
                }
            ]
        }
        with patch.object(
            sync, "call", side_effect=[docs, slides, {"values": [["one", "two"]]}]
        ):
            for service, expected in [
                ("docs", "report"),
                ("slides", "deck"),
                ("sheets", "one\ttwo"),
            ]:
                self.assertEqual(sync.content("one", service, dict(id="f")), expected)
