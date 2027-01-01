"""Run in a fresh process with python -m unittest discover -s tests."""
import asyncio
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import platformdirs
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event

import syfu.core.db as database


def setUpModule():
    global client, agent, worker, brain, log
    temp = tempfile.TemporaryDirectory()
    unittest.addModuleCleanup(temp.cleanup)
    root = Path(temp.name)
    if "syfu.agents.agent" in sys.modules or "syfu.memory" in sys.modules:
        raise RuntimeError("Load the test database before importing SYFU agent or memory modules")
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "background/src"))
    for name in ("user_cache_dir", "user_cache_path"):
        unittest.enterModuleContext(patch.object(platformdirs, name, return_value=root))
    engine = create_engine(f"sqlite:///{root / 'test.db'}")
    event.listen(engine, "connect", database._enable_sqlite_foreign_keys)
    unittest.enterModuleContext(patch.object(database, "db", engine))
    unittest.addModuleCleanup(engine.dispose)
    import background as worker
    from background.utils import log
    from background.tools import brain
    from syfu.agents import agent
    from syfu.main import app
    client = unittest.enterModuleContext(TestClient(app))


class PhaseOne(unittest.TestCase):
    def test_week_review_privacy(self):
        with patch("syfu.provider.read_key", return_value="mock"), patch("google.genai.Client") as ai, patch(
            "syfu.automation.week", return_value=dict(days=[dict(minutes=42, completed=1)],
                finished=["private"], due=[dict(title="private", completed=False)], projects={"private":1})
        ):
            generate = ai.return_value.__enter__.return_value.models.generate_content
            generate.return_value.text = "Plan a break."
            url = "/api/automation/week/review?day=2026-12-21"
            self.assertEqual(client.post(url).json(), {"review": "Plan a break."})
            prompt = generate.call_args.kwargs["contents"]
            self.assertNotIn("private", prompt)
            self.assertIn("42", prompt)
            generate.return_value.text = ""
            self.assertEqual(client.post(url).status_code, 502)

    def test_interest_beats_channel_even_on_refresh(self):
        from syfu.api.routers.discovery import mark_interest, rank, search_batch
        channels = ["A", "B", "C", "D"]
        for offset in range(8):
            batch = search_batch(["Art", "Jazz"], ["Study"], channels, offset)
            self.assertEqual(batch[0], ["Art", "Jazz"][offset % 2])
        self.assertEqual(search_batch([], [], channels, 1), ["B", "C", "D"])
        latest = dict(id="1", title="Starting up", channel="A", reason="A", latest=True, creator="A")
        topic = dict(id="2", title="Drawing", channel="Other", reason="Art")
        for item in [latest, topic]:
            mark_interest(item, ["Art"])
        self.assertNotIn("interest", latest)
        self.assertEqual(rank([latest, topic], channels, [], {"2"})[0], topic)
        latest["title"] = "ART lessons"
        mark_interest(latest, ["Art"])
        self.assertEqual(rank([latest, topic], channels, [], set())[0], latest)

    def test_upload_dates_and_order(self):
        from syfu.uploads import publication
        from syfu.api.routers.discovery import rank
        self.assertEqual(publication("unknown"), {})
        self.assertTrue(publication("2w ago")["approximate"])
        self.assertTrue(publication("1 month ago")["approximate"])
        older = dict(id="older", channel="A", reason="art", **publication("2018-01-01"))
        recent = dict(older, id="recent", **publication("2 days ago"))
        latest = dict(older, id="latest", latest=True)
        self.assertEqual(rank([older, recent, latest], [], [], {"latest"}), [latest, recent, older])

    def test_video_fallback(self):
        from syfu.api.routers import discovery
        video = {
            "videoId": "abcdefghijk",
            "title": {"runs": [{"text": "Vectors"}]},
            "ownerText": {"runs": [{"text": "Math"}]},
            "lengthText": {"simpleText": "9:52"},
        }
        section = {"itemSectionRenderer": {"contents": [{"videoRenderer": video}]}}
        primary = {"sectionListRenderer": {"contents": [section]}}
        payload = {"contents": {"twoColumnSearchResultsRenderer": {"primaryContents": primary}}}
        with patch.object(discovery, "DDGS", side_effect=TimeoutError), patch.object(
            discovery, "urlopen"
        ) as fetch:
            body = fetch.return_value.__enter__.return_value.read
            body.return_value = ("var ytInitialData = " + json.dumps(payload) + ";").encode()
            self.assertEqual(discovery.search("math & art"), [
                dict(id="abcdefghijk", title="Vectors", channel="Math", duration="9:52", reason="math & art")
            ])
            self.assertIn("math+%26+art", fetch.call_args.args[0])
            body.return_value = b"Consent required"
            self.assertEqual(discovery.search("math"), [])

    def test_video_discovery(self):
        path = "/api/discovery"
        prefs = dict(enabled=True, interests=[" Art ", "art"], channels=["Studio"])
        with patch("syfu.api.routers.discovery.DDGS") as provider, patch(
            "syfu.api.routers.discovery.uploads", return_value=[]
        ) as uploads:
            self.assertFalse(client.get(path).json()["enabled"])
            self.assertEqual(client.post(path + "/refresh").status_code, 403)
            self.assertEqual(client.put(path, json=dict(prefs, interests=["a"*31])).status_code, 422)
            self.assertEqual(client.put(path, json=prefs).json()["interests"], ["Art"])
            provider.assert_not_called()
            self.assertEqual(client.post(path + "/refresh?topic=Art&topic=unknown").status_code, 422)
            self.assertEqual(client.post(path + "/refresh?channel=unknown").status_code, 422)
            provider.assert_not_called()
            uploads.assert_not_called()
            videos = provider.return_value.videos
            videos.return_value = [
                {"content": "https://youtube.com.invalid/watch?v=12345678901", "title": "Bad"},
                {"content": "https://youtu.be/abcdefghijk", "title": "A &amp; B"},
                {"content": "https://www.youtube.com/watch?v=abcdefghijk", "title": "Duplicate"},
            ]
            picks = client.post(path + "/refresh").json()["picks"]
            self.assertEqual([v["title"] for v in picks], ["A & B"])
            with patch("syfu.provider.read_key", return_value=None), patch.dict("os.environ", {
                "GOOGLE_API_KEY": "", "GEMINI_API_KEY": ""
            }):
                self.assertEqual(client.post("/api/videos/abcdefghijk/summary").status_code, 503)
            self.assertEqual(client.post("/api/videos/12345678901/summary").status_code, 404)
            self.assertEqual({c.args[0] for c in videos.call_args_list}, {"Studio Art", "Art"})
            videos.reset_mock()
            self.assertEqual(client.post(path + "/refresh?topic=unknown").status_code, 422)
            videos.assert_not_called()
            self.assertEqual(client.post(path + "/refresh?topic=Art&topic=Art").status_code, 200)
            self.assertEqual([c.args[0] for c in videos.call_args_list], ["Art"])
            videos.side_effect = TimeoutError
            with patch("syfu.api.routers.discovery.youtube_rows", side_effect=TimeoutError):
                result = client.post(path + "/refresh").json()
            self.assertEqual(result["picks"], picks)
            self.assertTrue(result["notice"])
            videos.side_effect = None
            client.post(path + "/hide/abcdefghijk")
            self.assertFalse(client.post(path + "/refresh").json()["picks"])
            client.post(path + "/reset/hidden")
            self.assertTrue(client.post(path + "/refresh").json()["picks"])
            client.post(path + "/save/abcdefghijk")
            self.assertFalse(client.post(path + "/refresh").json()["picks"])
            client.post(path + "/remove/abcdefghijk")
            client.post(path + "/refresh")
            self.assertEqual(client.post(path + "/watch/abcdefghijk?weight=-1").json()["ratedCount"], 1)
            self.assertFalse(client.post(path + "/refresh").json()["picks"])
            history = client.get(path + "/history").json()
            self.assertEqual(history[0]["video"]["title"], "A & B")
            self.assertFalse(history[0]["useful"])
            self.assertEqual(client.post(path + "/reset/ratings").json()["ratedCount"], 0)
            self.assertEqual(client.get(path + "/history").json(), [])
            self.assertTrue(client.post(path + "/refresh").json()["picks"])
            client.put(path, json=dict(enabled=False, interests=[], channels=[]))

    def test_settings_change_during_search(self):
        from syfu.api.routers import discovery
        path = "/api/discovery"
        client.put(path, json=dict(enabled=True, interests=["Math"], channels=[]))

        def disable(query):
            discovery.configure(discovery.Settings(enabled=False, interests=[], channels=[]))
            return [{"id": "abcdefghijk"}]

        with patch.object(discovery, "search", disable):
            self.assertEqual(client.post(path + "/refresh").status_code, 409)
            self.assertFalse(client.get(path).json()["picks"])

    def test_health_and_chat(self):
        self.assertEqual(client.get("/api/health").json(), {"status": "ok"})
        with patch("syfu.api.routers.chat.get_llm", side_effect=ValueError):
            for path in ("chat", "chat/stream"):
                self.assertEqual(client.post("/api/" + path, json={"message": "hi"}).status_code, 503)

    def test_validation(self):
        for collection in ("tasks", "projects", "agendas", "time-slots", "timetables"):
            path = "/api/" + collection
            self.assertEqual(client.get(path).status_code, 200)
            self.assertEqual(client.get(path + "/bad").status_code, 422)
            self.assertEqual(client.get(path + "/" + str(uuid4())).status_code, 404)
        self.assertEqual(client.patch("/api/tasks", json=[{"title": "x"}]).status_code, 422)
        self.assertEqual(client.patch(f"/api/tasks/{uuid4()}/complete", json={}).status_code, 404)

    def test_task_edits(self):
        url = "/api/tasks"
        row = {"title": "Start", "description": "text", "deadline": "2026-12-30T12:00:00"}
        task = client.post(url, json={"tasks": [row]}).json()[0]
        uid = task["id"]
        self.assertEqual(client.patch(url, json=[dict(id=uid, deadline=None, description=None)]).status_code, 200)
        saved = client.get(url + "/" + uid).json()
        self.assertIsNone(saved["description"])
        self.assertIsNone(saved["deadline"])
        self.assertEqual(saved["title"], "Start")
        self.assertEqual(client.request("DELETE", url, json={"ids": [uid, str(uuid4())]}).status_code, 404)
        self.assertEqual(client.get(url + "/" + uid).status_code, 200)
        self.assertEqual(client.request("DELETE", url, json={"ids": [uid]}).status_code, 200)

    def test_batches(self):
        for field, tool, extra in [
            ("tasks", agent.create_tasks, {}),
            ("projects", agent.create_projects, {"sdlcModel": "spiral"}),
            ("agendas", agent.create_agendas, {"description": "goal", "timePeriod": "weekly"}),
            ("timeSlots", agent.create_time_slots, {"timeFrom": "12:00", "timeTo": "13:00"}),
        ]:
            with self.subTest(field=field):
                def create(*titles):
                    args = {field: [dict(title=t, **extra) for t in titles], "prompt_id": str(uuid4())}
                    return json.loads(asyncio.run(agent.create_unique(tool, args)))
                create("Review notes")
                result = create("Review", "Cooking", "review notes", "Cooking")
                self.assertEqual([r["title"] for r in result["created"]], ["Review", "Cooking"])
                self.assertEqual(len(result["skipped"]), 2)

    def test_brain(self):
        brain.create_brain_folder.invoke({"path": "Test"})
        self.assertIn("Test", brain.list_brain.invoke({}))
        for path in ("../outside", "index.md", "C:/outside", "a:stream"):
            with self.assertRaises(ValueError):
                brain.update_brain_file.invoke({"file_path": path, "data": "test"})

    def test_cursor(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(log, "LOG_FILE_PATH", Path(tmp)):
            path = Path(tmp) / "2026-01-01.jsonl"
            line = '{"tool_name":"get_tasks"}\n'
            path.write_text(line * 2)
            first, state = log.get_log_data()
            self.assertEqual(len(first), 2)
            self.assertEqual(log.get_log_data()[0], first)
            log.acknowledge(state)
            self.assertFalse(log.get_log_data()[0])
            (Path(tmp) / "2026-01-03.jsonl").write_text(line * 6)
            batch, state = log.get_log_data()
            self.assertEqual(len(batch), 5)
            log.acknowledge(state)
            self.assertEqual(len(log.get_log_data()[0]), 1)

    def test_point_ownership(self):
        tasks = client.post("/api/tasks", json={"tasks": [
            {"title": "Parent", "points": [{"title": "First", "description": "child"}]},
            {"title": "Other"},
        ]}).json()
        child = tasks[0]["points"][0]["id"]
        url = f"/api/tasks/{tasks[1]['id']}/points"
        self.assertEqual(client.patch(url, json=[{"id": child, "title": "oops"}]).status_code, 404)
        self.assertEqual(client.request("DELETE", url, json={"ids": [child]}).status_code, 404)
        url = f"/api/tasks/{tasks[0]['id']}/points"
        self.assertEqual(client.patch(url, json=[{"id": child, "title": "OK"}]).status_code, 200)
        self.assertEqual(client.get(url).json()[0]["title"], "OK")

    def test_worker_retry(self):
        from unittest.mock import AsyncMock
        from types import SimpleNamespace

        failed = AsyncMock(side_effect=RuntimeError("provider unavailable"))
        graph = SimpleNamespace(agent=SimpleNamespace(ainvoke=failed))
        with patch.dict(sys.modules, {"background.graph": graph}), (
            patch.object(worker, "get_log_data", return_value=([{"log_id": "1"}], {"last_offset": 1}))
        ), patch.object(worker, "acknowledge") as ack:
            with self.assertRaises(RuntimeError):
                asyncio.run(worker.process_batch())
            ack.assert_not_called()
            graph.agent.ainvoke = AsyncMock()
            asyncio.run(worker.process_batch())
            ack.assert_called_once_with({"last_offset": 1})

    def test_brain_files(self):
        brain.create_brain_folder.invoke({"path": "Notes"})
        path = "Notes/one.md"
        brain.create_brain_file.invoke({"path": path, "header": "Hello"})
        brain.update_brain_file.invoke({"file_path": path, "data": "Updated"})
        self.assertEqual(brain.get_brain_file.invoke({"file_path": path}), "Updated")
        dest = "Notes/two.md"
        brain.move_brain_file.invoke({"source": path, "destination": dest})
        self.assertIn("two.md", brain.list_brain.invoke({"folder": "Notes"}))
        brain.delete_brain_file.invoke({"file_path": dest})
        self.assertEqual(brain.list_brain.invoke({"folder": "Notes"}), "")


class MemoryTests(unittest.TestCase):
    def test_checkpoint_reopen_summary_and_delete(self):
        from langchain_core.messages import AIMessage
        from unittest.mock import Mock
        model = Mock()
        model.invoke.side_effect = lambda messages: AIMessage(content="noted")
        pid = str(uuid4())
        with patch.object(agent, "get_llm", return_value=model), patch(
            "syfu.api.routers.chat.get_llm", return_value=model
        ):
            for i in range(8):
                result = client.post("/api/chat", json={"prompt_id":pid,"message":f"turn {i}"})
                self.assertEqual(result.json()["reply"], "noted")
            prompt = model.invoke.call_args.args[0]
            self.assertIn("turn 0", prompt[0].content)
            self.assertLessEqual(len(prompt), 13)
            client.post("/api/chat", json={"message":"different thread"})
            self.assertEqual(len(model.invoke.call_args.args[0]), 2)
            self.assertEqual(client.delete("/api/chat/"+pid).status_code, 200)
            client.post("/api/chat", json={"prompt_id":pid,"message":"fresh"})
            self.assertEqual(len(model.invoke.call_args.args[0]), 2)

    def test_recall_and_markdown(self):
        from syfu import memory
        url = "/api/memory"
        data = {"title":"Violet", "body":"Violet project launch date"}
        self.assertEqual(client.post(url,json=data).status_code,200)
        self.assertEqual(client.post(url,json=data).status_code,409)
        self.assertIn(data["body"],memory.recall("Violet"))
        rows = client.get(url).json()["notes"]
        key = next(n["id"] for n in rows if n["title"]=="Violet")
        self.assertEqual(client.put(url+"/"+key,json=dict(data,body="Updated date")).status_code,200)
        self.assertIn("Updated date",memory.recall("Violet"))
        client.delete(url+"/"+key)
        self.assertNotIn("Updated date",memory.recall("Violet"))
        for n in rows:
            if n["title"].startswith("context/"):
                path=url+"/"+n["id"]
                client.put(path,json=dict(data,body="Remember this"))
                self.assertIn("Remember this",memory.recall("unrelated"))
                client.delete(path)
                self.assertNotIn("Remember this",memory.recall("unrelated"))

    def test_scheduler_replay(self):
        from syfu import memory
        from syfu.utils.file_handling import create_tool_log
        for _ in range(2):
            create_tool_log("conversation","Unique phrase","Example",str(uuid4()))
        url="/api/memory/sync?enabled=true"
        rows=client.post(url).json()["notes"]
        matches=[n for n in rows if n["title"]=="Unique phrase"]
        self.assertEqual(len(matches),1)
        client.delete("/api/memory/"+matches[0]["id"])
        create_tool_log("conversation","Unique phrase","Example",str(uuid4()))
        rows=client.post(url).json()["notes"]
        self.assertFalse(any(n["title"]=="Unique phrase" for n in rows))
        client.post("/api/memory/sync?enabled=false")


    def test_scheduled_retry_and_pause(self):
        from syfu import memory
        from unittest.mock import AsyncMock
        import sqlite3
        from contextlib import closing

        client.post("/api/memory/sync?enabled=true")
        with closing(sqlite3.connect(memory.STORE)) as con:
            before = con.execute("SELECT cursor FROM progress").fetchone()
            with patch.object(memory, "get_log_data", side_effect=OSError("retry")):
                with self.assertRaises(OSError):
                    memory.process()
            self.assertEqual(before, con.execute("SELECT cursor FROM progress").fetchone())
        with patch.object(memory, "process") as process, patch.object(
            memory.asyncio, "sleep", new=AsyncMock(side_effect=asyncio.CancelledError)
        ) as sleep:
            with self.assertRaises(asyncio.CancelledError):
                asyncio.run(memory.schedule())
            process.assert_called_once()
            sleep.assert_awaited_once_with(60)
        client.post("/api/memory/sync?enabled=false")
        with patch.object(memory, "get_log_data") as read:
            memory.process()
            read.assert_not_called()

    def test_markdown_passage_in_prompt(self):
        from langchain_core.messages import AIMessage
        from unittest.mock import Mock
        path = brain.BRAIN_DIR / "Launch.md"
        path.write_text("intro " * 250 + "Neptune release on Friday", encoding="utf-8")
        model = Mock()
        model.invoke.return_value = AIMessage(content="ok")
        with patch.object(agent, "get_llm", return_value=model):
            asyncio.run(agent.run_agent("When is Neptune due?", str(uuid4())))
        self.assertIn("release on Friday", model.invoke.call_args.args[0][0].content)
        note = next(n for n in client.get("/api/memory").json()["notes"]
                    if n["title"] == "brain/Launch.md")
        self.assertEqual(client.delete("/api/memory/" + note["id"]).status_code, 200)
        self.assertFalse(path.exists())


class AutomationTests(unittest.TestCase):
    def test_quarter_planning_and_rollover(self):
        from datetime import date, datetime
        from sqlalchemy.orm import Session
        from syfu import quarters as q
        from unittest.mock import Mock
        base = "/api/quarters"
        day = "?day=2096-02-03"
        task = self.create(dict(title="Quarter work", minutes=45))[0]
        cfg = client.get(base+day).json()["settings"]
        cfg["weekend"][0]["name"] = "Relax"
        wrong = json.loads(json.dumps(cfg))
        wrong["weekday"][1]["start"] = "10:00"
        self.assertEqual(client.put(base+"/settings", json=wrong).status_code, 422)
        self.assertTrue(client.put(base+"/settings", json=cfg).is_success)
        self.assertTrue(client.put(base+"/goals"+day, json={"goals":["Learn","","",""]}).is_success)
        with patch.object(agent, "_build_llm") as model:
            model.return_value.invoke.return_value = Mock(content=json.dumps([task["id"]]))
            preview = client.post(base+"/plan"+day+"&ai=true").json()
        self.assertEqual(preview["moves"][0]["q"], 0)
        self.assertFalse(client.get(base+day).json()["assigned"])
        self.assertTrue(client.put(base+"/tasks"+day+"&planned=true",json=preview["moves"]).is_success)
        state = client.get(base+day).json()
        self.assertEqual(state["blocks"][0]["remaining"],135)
        self.assertTrue(client.post(base+"/tick").json()["enabled"])
        self.assertTrue(client.post("/api/automation/plan",json={
            "day":"2096-02-03","start":"08:00","end":"20:00"
        }).is_success)
        self.assertEqual(client.post("/api/timetables",json={"timetables":[{
            "dayStartTime":"2096-02-03T08:00","dayEndTime":"2096-02-03T20:00",
            "slots":[{"title":"Conflict","timeFrom":"09:00","timeTo":"10:00","task_ids":[task["id"]]}]
        }]}).status_code,422)
        self.assertEqual(state["goals"][0],"Learn")
        self.assertTrue(client.put(base+"/tasks"+day,json=[dict(id=task["id"],q=2,estimate=15)]).is_success)
        self.assertEqual(client.get(base+day).json()["blocks"][2]["remaining"],165)
        with Session(database.db) as s, s.begin():
            q.advance(s, q.settings(s), datetime(2096,2,3,21))
            s.flush()
            item = s.get(q.Assignment, q.UUID(task["id"]))
            self.assertEqual((item.day,item.q), (date(2096,2,4),0))
            self.assertEqual(q.settings(s).blocks(date(2096,2,4))[0].name,"Relax")
            s.delete(s.get(q.Config,1))
            s.delete(s.get(q.Objectives,date(2096,2,3)))

    def test_video_time_preview_and_recheck(self):
        from datetime import datetime
        from sqlalchemy.orm import Session
        from syfu.api.routers import discovery, videos
        from syfu.models.timetable import TimeSlot, TimeTable

        self.create(dict(title="Pending", minutes=20))
        with Session(database.db) as session, session.begin():
            discovery.writable(session).picks = [
                dict(id="abcdefghijk", title="Study", duration="9:52", channel="Math", reason="Vectors")
            ]
        path = "/api/videos/abcdefghijk/schedule"
        hours = dict(start="09:00", end="17:00")
        with patch.object(videos, "datetime", wraps=datetime) as clock:
            clock.now.return_value = datetime(2096, 2, 1, 8)
            result = client.post(path, json=hours).json()
            self.assertEqual(result["start"], "2096-02-01T09:20:00")
            self.assertEqual(result["end"], "2096-02-01T09:30:00")
            self.assertFalse(client.get("/api/timetables").json())
            with Session(database.db) as session, session.begin():
                table = TimeTable(dayStartTime=datetime(2096, 2, 1, 9), dayEndTime=datetime(2096, 2, 1, 17))
                session.add(TimeSlot(table=table, title="Meeting",
                                     timeFrom=datetime(2096, 2, 1, 9, 20).time(),
                                     timeTo=datetime(2096, 2, 1, 10).time()))
            self.assertEqual(client.post(path, json=dict(hours, confirm=result["start"])).status_code, 409)
            revised = client.post(path, json=hours).json()
            self.assertEqual(revised["start"], "2096-02-01T10:00:00")
            self.assertTrue(client.post(path, json=dict(hours, confirm=revised["start"])).json()["booked"])
            self.assertEqual(client.post(path, json=hours).status_code, 409)
            self.assertEqual(len(client.get("/api/time-slots").json()), 2)
        with Session(database.db) as session, session.begin():
            discovery.writable(session).picks = []

    def test_personalized_ranking(self):
        from syfu.api.routers.discovery import rank
        videos = [dict(id=str(i), channel=name, reason="math") for i, name in enumerate(["A", "B", "C"])]
        self.assertEqual(rank(videos, ["@c"], [], set())[0]["channel"], "C")
        ratings = [dict(channel="b", weight=1, reason="math"), dict(channel="a", weight=-1, reason="math")]
        self.assertEqual([v["channel"] for v in rank(videos, [], ratings, set())], ["B", "C", "A"])
        self.assertEqual(rank(videos, [], ratings, {"1"})[0]["channel"], "C")

    def tearDown(self):
        from syfu.models.task import Task
        from syfu.models.timetable import TimeTable
        from sqlalchemy import delete
        with database.db.begin() as conn:
            conn.execute(delete(TimeTable))
            conn.execute(delete(Task))

    def test_migration(self):
        legacy = create_engine("sqlite://")
        with legacy.begin() as conn:
            conn.exec_driver_sql("CREATE TABLE task (id INTEGER PRIMARY KEY, title TEXT)")
            conn.exec_driver_sql("INSERT INTO task VALUES (1, 'Existing')")
        with patch.object(database, "db", legacy):
            database.init_db()
            database.init_db()
        with legacy.connect() as conn:
            row = conn.exec_driver_sql("SELECT title, minutes, recurrence FROM task").one()
            self.assertEqual(tuple(row), ("Existing", 30, "none"))
        legacy.dispose()

    def create(self, *tasks):
        result = client.post("/api/tasks", json={"tasks": list(tasks)})
        self.assertEqual(result.status_code, 201, result.text)
        return result.json()

    def test_plan_and_report(self):
        day = "2096-02-01"
        tasks = self.create(
            dict(title="Important", minutes=30, priority="important"),
            dict(title="Urgent", minutes=20, deadline=day+"T09:25"),
            dict(title="Impossible", minutes=60, deadline=day+"T09:10"),
            dict(title="Future", assocDate="2096-02-02T15:00"),
        )
        table = client.post("/api/timetables", json={"timetables":[{
            "dayStartTime":day+"T09:00", "dayEndTime":day+"T10:30",
            "slots":[{"title":"Busy","timeFrom":"09:25","timeTo":"10:00"}],
        }]}).json()[0]
        url = "/api/automation/plan"
        request = dict(day=day, start="08:00", end="17:00")
        result = client.post(url,json=request).json()
        blocks = result["planned"]
        self.assertEqual([(b["title"],b["start"]) for b in blocks],
                         [("Urgent","09:00:00"),("Important","10:00:00")])
        self.assertTrue(any("Impossible" in s for s in result["skipped"]))
        self.assertEqual(len(client.get("/api/timetables/"+table["id"]+"/slots").json()),1)
        request["accept"] = blocks
        self.assertEqual(client.post(url,json=request).status_code,200)
        self.assertEqual(client.post(url,json=request).status_code,409)
        report = client.get("/api/automation/week?day="+day).json()
        self.assertEqual(sum(d["minutes"] for d in report["days"]),85)
        self.assertEqual(len(report["due"]),2)

    def test_repeat_and_alerts(self):
        from datetime import date
        row = self.create(dict(title="Review cycle",deadline="2020-01-01T10:00",
                               reminder=15,recurrence="weekly",minutes=25,
                               points=[{"title":"Child","description":"Step"}]))[0]
        self.assertIn(row["id"],[a["id"] for a in client.get("/api/automation/alerts").json()])
        for status in [True, True, False, True]:
            result=client.patch("/api/tasks/"+row["id"]+"/complete",json={"completed":status})
            self.assertEqual(result.status_code,200)
        matches=[t for t in client.get("/api/tasks").json() if t["title"]=="Review cycle"]
        self.assertEqual(len(matches),2)
        successor=next(t for t in matches if not t["completed"])
        self.assertEqual(successor["minutes"],25)
        self.assertEqual(successor["points"][0]["title"],"Child")
        self.assertNotIn(row["id"],[a["id"] for a in client.get("/api/automation/alerts").json()])
        report=client.get("/api/automation/week?day="+date.today().isoformat()).json()
        self.assertIn("Review cycle",report["finished"])

    def test_monthly(self):
        row=self.create(dict(title="Monthly",deadline="2099-01-31T10:00",recurrence="monthly"))[0]
        for expected in ("2099-02-28","2099-03-31"):
            result=client.patch("/api/tasks",json=[{"id":row["id"],"completed":True}])
            self.assertEqual(result.status_code,200)
            row=next(t for t in client.get("/api/tasks").json()
                     if t["title"]=="Monthly" and not t["completed"])
            self.assertTrue(row["deadline"].startswith(expected))

    def test_research(self):
        project=client.post("/api/projects",json={"projects":[dict(title="Labs",sdlcModel="spiral")]}).json()[0]
        url="/api/automation/research"
        result=client.post(url,json=dict(project_id=project["id"],title="Topic",body="Source"))
        self.assertEqual(result.status_code,200)
        self.assertEqual(client.get(url+"/"+project["id"]).json()[0]["body"],"Source")
        client.request("DELETE","/api/projects",json={"ids":[project["id"]]})
        self.assertEqual(client.get(url+"/"+project["id"]).json(),[])

    def test_invalid_automation(self):
        for key,value in [("minutes",0),("recurrence","hourly"),("reminder",5)]:
            data={"title":"Invalid",key:value}
            self.assertEqual(client.post("/api/tasks",json={"tasks":[data]}).status_code,422)


    def test_priority_and_revalidation(self):
        self.create(dict(title="Low", priority="chill"),
                    dict(title="High", priority="important"))
        data = dict(day="2090-01-02", start="10:00", end="10:30")
        url = "/api/automation/plan"
        data["accept"] = client.post(url, json=data).json()["planned"]
        self.assertEqual([row["title"] for row in data["accept"]], ["High"])
        client.post("/api/timetables", json={"timetables":[{
            "dayStartTime":"2090-01-02T10:00", "dayEndTime":"2090-01-02T10:30",
            "slots":[{"title":"Meeting","timeFrom":"10:00","timeTo":"10:30"}],
        }]})
        self.assertEqual(client.post(url, json=data).status_code, 409)
        self.assertEqual([s["title"] for s in client.get("/api/time-slots").json()], ["Meeting"])

    def test_repeat_rollback(self):
        row = self.create(dict(title="Habit", recurrence="daily"))[0]
        result = client.patch("/api/tasks", json=[
            dict(id=row["id"], completed=True), dict(id=str(uuid4()), completed=True)
        ])
        self.assertEqual(result.status_code, 404)
        self.assertEqual(client.get("/api/tasks").json(), [row])


    def test_concurrent_logs(self):
        from concurrent.futures import ThreadPoolExecutor
        from syfu.utils import file_handling
        with tempfile.TemporaryDirectory() as tmp, patch.object(file_handling, "LOG_LOCATION", Path(tmp)):
            with ThreadPoolExecutor(8) as pool:
                list(pool.map(lambda n: file_handling.create_tool_log(
                    "update_tasks", n, "x" * 10000, "test"), range(50)))
            values = [json.loads(line)["input"] for path in Path(tmp).glob("*.jsonl")
                      for line in path.read_text().splitlines()]
            self.assertEqual(sorted(values), list(range(50)))


class DistributionTests(unittest.TestCase):
    def test_credentials(self):
        from syfu import provider
        from unittest.mock import Mock
        saved = {}
        vault = Mock()
        vault.set_password.side_effect = lambda app, user, key: saved.update({user:key})
        vault.get_password.side_effect = lambda app, user: saved.get(user)
        vault.delete_password.side_effect = lambda app, user: saved.pop(user)
        with tempfile.TemporaryDirectory() as temp, patch.dict(
            "os.environ", SYFU_HOME=temp
        ), patch.object(provider, "CONFIG", Path(temp)/"model.txt"), patch.object(
            provider, "vault", return_value=vault
        ):
            status = provider.configure(provider.Settings(key="synthetic-key",model="gemini-test"))
            self.assertTrue(status["saved"])
            self.assertNotIn("synthetic-key", str(status))
            self.assertEqual(provider.read_key(), "synthetic-key")
            self.assertEqual(provider.CONFIG.read_text(), "gemini-test")
            self.assertFalse(provider.clear()["saved"])
            vault.set_password.side_effect = RuntimeError("secret")
            with self.assertRaisesRegex(Exception, "credential store"):
                provider.configure(provider.Settings(key="secret"))

    def test_reject_bad_backup(self):
        from syfu.backup import restore
        from zipfile import ZipFile
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve() / "workspace"
            root.mkdir()
            marker = root / "untouched"
            marker.write_text("ok")
            archive = root.parent / "bad.zip"
            for bad in ["../invalid", "brain/../outside.md", "invalid.exe"]:
                with ZipFile(archive, "w") as out:
                    out.writestr("format.json",'{"version":1}')
                    out.writestr(bad, "test")
                with self.assertRaises(ValueError):
                    restore(root,archive)
                self.assertEqual(marker.read_text(), "ok")

    def test_version_guard_and_snapshot(self):
        from sqlalchemy import text
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/"old.db"
            engine=create_engine("sqlite:///"+str(path))
            try:
                with engine.begin() as conn:
                    conn.execute(text("CREATE TABLE task (id INTEGER, title TEXT)"))
                with patch.object(database,"db",engine):
                    database.init_db()
                    self.assertTrue((path.parent/"migration-backups/before-v1.db").is_file())
                    with engine.begin() as conn:
                        conn.exec_driver_sql("PRAGMA user_version=999")
                    with self.assertRaises(RuntimeError):
                        database.init_db()
            finally:
                engine.dispose()


class ToolActivityTests(unittest.TestCase):
    def test_google_ai_and_meeting_isolated(self):
        from syfu import google_auth as auth, google_sync as sync, google_actions as actions
        from unittest.mock import Mock
        with tempfile.TemporaryDirectory() as temp, patch.object(database,"DATA",Path(temp)), patch.object(auth,"active",True):
            flags=dict(read=True,ai=True,memory=True)
            with auth.store() as con:
                con.execute("INSERT INTO accounts(id,email,permissions) VALUES(?,?,?)",
                            ("test","a@example.com",json.dumps(dict(calendar=flags,gmail=flags,photos=flags))))
                sync.put(con,"test","calendar",dict(id="busy",title="Busy",start="2096-01-10T09:00",
                         end="2096-01-10T11:00",busy=True))
                sync.put(con,"test","gmail",dict(id="m",title="Invoice",text="Due tomorrow"))
                sync.put(con,"test","photos",dict(id="p",title="Schedule",text=""),b"photo","image/jpeg")
            from datetime import date
            suggestion=actions.meeting("test",date(2096,1,10))
            self.assertGreaterEqual(suggestion["start"].hour,11)
            from syfu import memory
            with patch.object(agent,"_build_llm") as model, patch.object(memory,"create") as save:
                model.return_value.invoke.return_value=Mock(content=json.dumps(
                    dict(summary="Meeting",transcript="Notes",actions=[dict(title="Call")])))
                self.assertEqual(actions.assist("test","gmail",actions.Action())["summary"],"Meeting")
                result=actions.assist("test","photos",actions.Action(key="p"))
                self.assertEqual(result["transcript"],"Notes")
                save.assert_not_called()
                actions.remember("test","photos",actions.Action(key="p",title="Example",text="Notes"))
                save.assert_called_once()

    def test_workspace_tools(self):
        info = agent.TOOLS_BY_NAME["workspace_info"]
        for section in ("actions", "picks", "saved", "ratings", "video_settings", "notes",
                        "memory_status", "alerts", "week", "quarter_board", "quarter_plan"):
            result = info.invoke(dict(prompt_id="test", section=section))
            self.assertIn("data", json.loads(result), section)
        propose = agent.TOOLS_BY_NAME["propose_action"]
        def draft(action, **params):
            return propose.invoke(dict(prompt_id="test", action=action, params_json=json.dumps(params)))
        self.assertTrue(draft("change_model", key="blocked").startswith("Error"))
        self.assertTrue(draft("google_publish", account="unknown", service="gmail").startswith("Error"))
        self.assertTrue(draft("unknown").startswith("Error"))
        with patch("syfu.memory.create") as create:
            command = json.loads(draft("create_note", title="Test", body="Body"))
            request = dict(token=command.pop("token"), command=command)
            create.assert_not_called()
            self.assertEqual(client.post("/api/chat/review", json=request).status_code, 200)
            self.assertEqual(client.post("/api/chat/review", json=request).status_code, 409)
            create.assert_called_once()
            command = json.loads(draft("create_note", title="Test", body="Body"))
            command["params"]["body"] = "altered"
            request = dict(token=command.pop("token"), command=command)
            self.assertEqual(client.post("/api/chat/review", json=request).status_code, 409)
            create.assert_called_once()

    def test_google_tool_registration(self):
        for name in ("list_google_access", "refresh_google_service", "search_google_workspace", "read_google_item"):
            self.assertIn(name, agent.TOOLS_BY_NAME)

    def test_interactive_questions_pause_and_resume(self):
        from langchain_core.messages import AIMessage
        from unittest.mock import Mock
        model = Mock()
        question = dict(question="Choose a day", kind="single", options=["Monday", "Tuesday"])
        args = dict(questions=[question])
        model.invoke.side_effect = [
            AIMessage(content="", tool_calls=[dict(name="ask_user", args=args, id="question")]),
            AIMessage(content="Tuesday selected"),
        ]
        thread = str(uuid4())
        async def run():
            events = [e async for e in agent.stream_agent("Ask me", thread)]
            self.assertEqual(model.invoke.call_count, 1)
            card = next(e for e in events if e.get("phase") == "done")
            self.assertEqual(json.loads(card["result"]), args)
            self.assertEqual(await agent.run_agent("Tuesday", thread), "Tuesday selected")
            self.assertIn("Choose a day", str(model.invoke.call_args))
        with patch.object(agent, "get_llm", return_value=model):
            asyncio.run(run())
        question["options"] = ["same", "Same"]
        self.assertTrue(agent.TOOLS_BY_NAME["ask_user"].invoke(dict(**args, prompt_id=thread)).startswith("Error"))

    def test_approval_stream(self):
        from langchain_core.messages import AIMessage
        from unittest.mock import Mock
        model = Mock()
        args = dict(action="create_note", params_json=json.dumps(dict(title="Test", body="Note")))
        model.invoke.side_effect = [
            AIMessage(content="", tool_calls=[dict(name="propose_action", args=args, id="note")]),
            AIMessage(content="Review"),
        ]
        async def run():
            return [e async for e in agent.stream_agent("Make a note", str(uuid4()))]
        with patch.object(agent, "get_llm", return_value=model), patch("syfu.memory.create") as save:
            events = asyncio.run(run())
            card = next(e for e in events if "reviewToken" in e)
            self.assertNotIn(card["reviewToken"], str(model.invoke.call_args))
            save.assert_not_called()
            response = client.post("/api/chat/review", json={"token": card["reviewToken"],
                                                            "command": json.loads(card["result"])})
            self.assertTrue(response.is_success)
            save.assert_called_once()

    def test_recheck_google_write(self):
        account = dict(id="local", email="one@example.com", permissions=dict(
            gmail=dict(read=True, ai=True, chat=True, write=True)))
        params = dict(account=account["email"], service="gmail", title="Test",
                      text="Example", to="two@example.com")
        with patch("syfu.tools.google._accounts", return_value=[account]), patch(
                "syfu.google_actions.publish") as send:
            command = json.loads(agent.TOOLS_BY_NAME["propose_action"].invoke(dict(
                action="google_publish", prompt_id="p", params_json=json.dumps(params))))
            account["permissions"]["gmail"]["chat"] = False
            request = dict(token=command.pop("token"), command=command)
            self.assertEqual(client.post("/api/chat/review", json=request).status_code, 422)
            send.assert_not_called()

    def test_live_graph_tool_events(self):
        from langchain_core.messages import AIMessage
        from unittest.mock import Mock
        model = Mock()
        model.invoke.side_effect = [
            AIMessage(content="", tool_calls=[dict(name="get_tasks",args={},id="tasks-1")]),
            AIMessage(content="Done"),
        ]
        async def run():
            return [item async for item in agent.stream_agent("List tasks", str(uuid4()))]
        with patch.object(agent,"get_llm",return_value=model):
            events=asyncio.run(run())
        calls=[event for event in events if event["type"]=="tool"]
        self.assertEqual([e["phase"] for e in calls],["running","done"])
        self.assertEqual(calls[0]["id"],calls[1]["id"])
        self.assertNotIn("prompt_id",calls[0]["input"])
        self.assertIsInstance(json.loads(calls[1]["result"]),list)
        self.assertEqual(events[-1]["type"],"done")
