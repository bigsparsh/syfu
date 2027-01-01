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

    def test_chat_previews_and_account_boundaries(self):
        from syfu.tools.google import list_google_access, read_google_item, search_google_workspace

        self.seed("docs")
        args = dict(service="docs", account="one@example.com", prompt_id="demo")
        self.flags["docs"]["chat"] = True
        self.client.put(self.path + "/preferences", json=dict(permissions=self.flags))
        access = json.loads(list_google_access.invoke({"prompt_id": "demo"}))
        self.assertEqual(access, [{"account": args["account"], "services": {"docs": {"content": False, "write": True, "memory": True}}}])
        rows = json.loads(search_google_workspace.invoke(dict(args, query="Example")))
        args["item_id"] = rows[0]["item_id"]
        with patch.object(sync, "content", return_value="a" * 4001) as preview:
            self.assertTrue(read_google_item.invoke(args).startswith("Error"))
            self.flags["docs"]["content"] = True
            self.client.put(self.path + "/preferences", json=dict(permissions=self.flags))
            for invalid in [dict(account="two@example.com"), dict(item_id="unknown"), dict(offset=-1)]:
                self.assertTrue(read_google_item.invoke({**args, **invalid}).startswith("Error"))
            preview.assert_not_called()
            first = json.loads(read_google_item.invoke(args))
            self.assertEqual(first["next_offset"], 4000)
            self.assertEqual(json.loads(read_google_item.invoke(dict(args, offset=4000)))["text"], "a")
            self.flags["docs"]["chat"] = False
            self.client.put(self.path + "/preferences", json=dict(permissions=self.flags))
            self.assertTrue(read_google_item.invoke(args).startswith("Error"))

    def test_chat_refresh_and_read_all_services(self):
        from syfu.tools.google import refresh_google_service, read_google_item, search_google_workspace

        for flags in self.flags.values():
            flags.update(chat=True, content=True)
        self.client.put(self.path + "/preferences", json=dict(permissions=self.flags))
        for service in auth.SCOPES:
            args = dict(account="one@example.com", service=service, prompt_id="t")
            with self.subTest(service=service), patch.object(sync, "fetch", return_value=[
                dict(id="abc", title="Example", text="Test", mime="text/plain")
            ]) as fetch:
                self.assertTrue(refresh_google_service.invoke(dict(args, account="two@example.com")).startswith("Error"))
                result = refresh_google_service.invoke(args)
                if service == "photos":
                    self.assertTrue(result.startswith("Error"))
                    fetch.assert_not_called()
                    self.seed(service, analysis={"summary": "Example photo"})
                else:
                    self.assertEqual(json.loads(result)["synced_items"], 1)
                    fetch.assert_called_once_with("one", service)
                row = json.loads(search_google_workspace.invoke(dict(args, query="Example")))[0]
                with patch.object(sync, "content", return_value="Preview"):
                    preview = json.loads(read_google_item.invoke(dict(args, item_id=row["item_id"])))
                    self.assertEqual(preview["text"], "Preview")
        with patch.object(auth, "active", False):
            self.assertTrue(search_google_workspace.invoke(dict(args, query="")).startswith("Error"))

    def test_mail_image_ocr(self):
        from syfu.tools import attachments as files
        self.app.include_router(files.router, prefix="/api")
        self.seed("gmail")
        self.flags["gmail"].update(chat=True, content=True)
        self.client.put(self.path + "/preferences", json=dict(permissions=self.flags))
        html = b'<img src="https://example.com/pixel"><img src="data:image/png;base64,Yw==">'
        payload = dict(parts=[
            dict(mimeType="image/png", body=dict(attachmentId="inline")),
            dict(mimeType="image/jpeg", filename="test.jpg", body=dict(data="Yg==")),
            dict(mimeType="text/html", body=dict(data=base64.urlsafe_b64encode(html).decode())),
        ])
        def fetch(uid, url, **kw):
            if url.endswith("/attachments/inline"):
                return dict(data="YQ==")
            self.assertEqual(url, sync.MAIL+"messages/abc")
            return dict(payload=payload)
        args = dict(account="one@example.com", item_id="abc")
        with patch.object(sync, "call", side_effect=fetch), patch.object(
                files.mail_ocr, "image_text", side_effect=lambda data: data.decode()) as ocr:
            result = self.client.post("/api/chat/attachments/images", json=args).json()
            self.assertEqual(result, dict(text="a\nb\nc", images=3, skipped=0, remote=1))
            self.assertEqual(ocr.call_count, 3)
            tool = files.read_gmail_attachment
            self.assertEqual(json.loads(tool.invoke(dict(**args, prompt_id="demo", index=1)))["text"], "b")
            self.assertEqual(json.loads(tool.invoke(dict(**args, prompt_id="demo", index=-2)))["remote_skipped"], 1)
            self.flags["gmail"]["content"] = False
            self.client.put(self.path + "/preferences", json=dict(permissions=self.flags))
            self.assertEqual(self.client.post("/api/chat/attachments/images", json=args).status_code, 403)

    def test_attachment_privacy_and_unlock(self):
        import io
        from pypdf import PdfWriter
        from syfu.tools import attachments as files
        self.app.include_router(files.router, prefix="/api")
        self.seed("gmail")
        tool = files.read_gmail_attachment
        args = dict(account="one@example.com", item_id="abc", prompt_id="test")
        self.assertTrue(tool.invoke(args).startswith("Error"))
        self.flags["gmail"].update(chat=True, content=True)
        self.client.put(self.path + "/preferences", json=dict(permissions=self.flags))
        pdf = PdfWriter()
        pdf.add_blank_page(width=100, height=100)
        pdf.encrypt("test-only")
        buffer = io.BytesIO()
        pdf.write(buffer)
        def encode(data):
            return base64.urlsafe_b64encode(data).decode()
        def response(uid, url, **kwargs):
            if url.endswith("/attachments/locked"):
                return dict(data=encode(buffer.getvalue()))
            return dict(payload=dict(parts=[
                dict(filename="file.pdf", body=dict(attachmentId="locked")),
                dict(mimeType="text/plain", body=dict(data=encode(b"PDF password format: your reference number."))),
                dict(filename="hello.txt", body=dict(data=encode(b"hello world"))),
            ]))
        path = "/api/chat/attachments/"
        with patch.object(sync, "call", side_effect=response):
            self.assertEqual(json.loads(tool.invoke(args))["count"], 2)
            self.assertEqual(json.loads(tool.invoke(dict(args, index=1)))["text"], "hello world")
            self.assertTrue(json.loads(tool.invoke(dict(args, index=0)))["locked"])
            request = self.client.get(path+"pending").json()[0]
            self.assertIn("your reference number", request["hint"])
            key = request["id"]
            def unlock(password):
                return self.client.post(path+"unlock", json=dict(id=key, password=password))
            self.assertEqual(unlock("wrong").status_code, 403)
            self.flags["gmail"]["content"] = False
            self.client.put(self.path + "/preferences", json=dict(permissions=self.flags))
            self.assertEqual(unlock("test-only").status_code, 403)
            self.flags["gmail"]["content"] = True
            self.client.put(self.path + "/preferences", json=dict(permissions=self.flags))
            self.assertEqual(unlock("test-only").json(), {"text": ""})
            self.assertEqual(unlock("test-only").status_code, 410)
            self.assertNotIn("password", tool.args)

    def test_sender_hint_checks_both_parts_without_reading_attachments(self):
        from syfu.tools.attachments import sender_hint
        def part(text, mime="text/plain", filename=""):
            return dict(mimeType=mime, filename=filename, body=dict(
                data=base64.urlsafe_b64encode(text.encode()).decode()))
        payload = dict(mimeType="multipart/alternative", parts=[
            part("Password is not an instruction", filename="ignore.txt"),
            part("Read our full email online."),
            part("<p>PDF password format</p><p>Use the supplied reference</p>", "text/html")])
        self.assertEqual(sender_hint(payload), "PDF password format\nUse the supplied reference")
        self.assertEqual(sender_hint(part("Email without instructions")), "")

    def test_mail_html_and_alternatives(self):
        def part(mime, text):
            encoded = base64.urlsafe_b64encode(text.encode()).decode().rstrip("=")
            return dict(mimeType=mime, body=dict(data=encoded))
        html = part("text/html", "<head><style>hidden</style></head><script>skip()</script>"
                    "<p>Old &amp; archived</p><table><tr><td>Reference</td><td>123</td></tr></table>")
        self.assertEqual(sync.body(html), "Old & archived\nReference\n123")
        alt = dict(mimeType="multipart/alternative", parts=[html, part("text/plain", "Plain")])
        self.assertEqual(sync.body(alt), "Plain")
        alt["parts"][1] = part("text/plain", " ")
        self.assertEqual(sync.body(alt), sync.body(html))
        mixed = dict(mimeType="multipart/mixed", parts=[alt, dict(html, filename="ignore.html")])
        self.assertEqual(sync.body(mixed), sync.body(html))

    def test_mail_search_pages_and_permissions(self):
        from syfu.tools.google import search_gmail
        args = dict(account="one@example.com", query="before:2024/01/01", prompt_id="test")
        self.assertTrue(search_gmail.invoke(args).startswith("Error"))
        self.flags["gmail"]["chat"] = True
        self.client.put(self.path + "/preferences", json=dict(permissions=self.flags))
        with patch.object(sync, "call", side_effect=[
            dict(messages=[dict(id="old")], nextPageToken="more"),
            dict(id="old", threadId="t", snippet="Archived", payload={"headers":[]}), {},
        ]) as get:
            result = json.loads(search_gmail.invoke(args))
            self.assertEqual(result["messages"][0]["item_id"], "old")
            self.assertFalse(result["can_open"])
            self.assertEqual(get.call_args_list[0].kwargs["params"], {"q":args["query"],"maxResults":10})
            response = self.client.post(self.path + "/gmail/search", json=dict(
                query=args["query"], page_token=result["next_page"]))
            self.assertEqual(response.json()["messages"], [])
            self.assertEqual(get.call_args.kwargs["params"]["pageToken"], "more")
        self.assertEqual(sync.item("one", "gmail", "old")["text"], "Archived")
        self.assertFalse(sync.items("one", "gmail"))
        self.assertEqual(self.client.get("/api/google/two/content/gmail/old").status_code, 404)
        self.client.put(self.path + "/preferences", json=dict(permissions={}))
        self.assertEqual(self.client.post(self.path + "/gmail/search", json={}).status_code, 403)
        with auth.store() as con:
            self.assertEqual(con.execute("SELECT COUNT(*) FROM mail_results").fetchone()[0], 0)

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
