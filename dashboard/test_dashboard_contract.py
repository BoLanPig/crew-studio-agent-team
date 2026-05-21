from __future__ import annotations

# ruff: noqa: S104, S310
from http.server import ThreadingHTTPServer
import importlib.util
import json
from pathlib import Path
import tempfile
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen


SERVER_PATH = Path(__file__).with_name("server.py")
spec = importlib.util.spec_from_file_location("dashboard_server", SERVER_PATH)
if spec is None or spec.loader is None:
    raise RuntimeError("Unable to load dashboard server module")
server = importlib.util.module_from_spec(spec)
spec.loader.exec_module(server)


class DashboardContractTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.state_dir = tempfile.TemporaryDirectory()
        server.STATE_PATH = Path(cls.state_dir.name) / "crew_studio_state.json"
        server.UPLOAD_DIR = Path(cls.state_dir.name) / "uploads"
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.DashboardHandler)
        cls.base_url = f"http://127.0.0.1:{cls.httpd.server_port}"
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls.thread.join(timeout=5)
        cls.state_dir.cleanup()

    def get_json(self, path: str) -> dict[str, object]:
        with urlopen(f"{self.base_url}{path}", timeout=20) as response:
            self.assertEqual(response.status, 200)
            return json.loads(response.read().decode("utf-8"))

    def get_response(self, path: str):
        return urlopen(f"{self.base_url}{path}", timeout=20)

    def post_json(
        self,
        path: str,
        payload: dict[str, object],
        *,
        token: str | None = None,
        content_type: str = "application/json",
        origin: str | None = None,
    ) -> dict[str, object]:
        headers = {"Content-Type": content_type}
        if token is not None:
            headers["X-Crew-Studio-Token"] = token
        if origin is not None:
            headers["Origin"] = origin
        request = Request(
            f"{self.base_url}{path}",
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        with urlopen(request, timeout=20) as response:
            return json.loads(response.read().decode("utf-8"))

    def delete_json(
        self, path: str, *, token: str | None = None, origin: str | None = None
    ) -> dict[str, object]:
        headers = {}
        if token is not None:
            headers["X-Crew-Studio-Token"] = token
        if origin is not None:
            headers["Origin"] = origin
        request = Request(f"{self.base_url}{path}", headers=headers, method="DELETE")
        with urlopen(request, timeout=20) as response:
            return json.loads(response.read().decode("utf-8"))

    def post_multipart(
        self,
        path: str,
        *,
        fields: dict[str, str],
        files: list[tuple[str, str, str, bytes]],
        token: str,
        origin: str | None = None,
    ) -> dict[str, object]:
        boundary = "----CrewStudioTestBoundary"
        chunks: list[bytes] = []
        for name, value in fields.items():
            chunks.extend(
                [
                    f"--{boundary}\r\n".encode("utf-8"),
                    f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode(
                        "utf-8"
                    ),
                    value.encode("utf-8"),
                    b"\r\n",
                ]
            )
        for field, filename, content_type, content in files:
            chunks.extend(
                [
                    f"--{boundary}\r\n".encode("utf-8"),
                    (
                        f'Content-Disposition: form-data; name="{field}"; '
                        f'filename="{filename}"\r\n'
                    ).encode("utf-8"),
                    f"Content-Type: {content_type}\r\n\r\n".encode("utf-8"),
                    content,
                    b"\r\n",
                ]
            )
        chunks.append(f"--{boundary}--\r\n".encode("utf-8"))
        headers = {
            "Content-Type": f"multipart/form-data; boundary={boundary}",
            "X-Crew-Studio-Token": token,
        }
        if origin is not None:
            headers["Origin"] = origin
        request = Request(
            f"{self.base_url}{path}",
            data=b"".join(chunks),
            headers=headers,
            method="POST",
        )
        with urlopen(request, timeout=20) as response:
            return json.loads(response.read().decode("utf-8"))

    def csrf_token(self) -> str:
        payload = self.get_json("/api/app")
        token = payload.get("csrfToken")
        self.assertIsInstance(token, str)
        self.assertGreater(len(token), 20)
        return str(token)

    def test_status_endpoint_reports_workspace(self) -> None:
        payload = self.get_json("/api/status")

        self.assertIn("root", payload)
        self.assertIn("checks", payload)
        self.assertIn("actions", payload)
        self.assertIn("crewai", payload)
        self.assertIn("capabilities", payload["crewai"])
        self.assertTrue(
            any(item["id"] == "planning" for item in payload["crewai"]["capabilities"])
        )
        self.assertEqual(
            payload["checks"]["crewai"]["command"], "internal:crewai-version"
        )

    def test_diagnostics_endpoint_runs_explicit_cli_checks(self) -> None:
        original_run_command = server.run_command

        def fake_run_command(args: list[str], timeout: int = 20) -> dict[str, object]:
            return {
                "ok": True,
                "command": " ".join(args),
                "stdout": "ok",
                "stderr": "",
                "output": "ok",
                "returnCode": 0,
                "durationMs": 1,
                "timeout": timeout,
            }

        server.run_command = fake_run_command
        try:
            payload = self.get_json("/api/diagnostics")
        finally:
            server.run_command = original_run_command

        self.assertIn("checks", payload)
        self.assertIn("crewai", payload["checks"])
        self.assertEqual(payload["checks"]["crewai"]["returnCode"], 0)

    def test_config_endpoint_hides_api_key(self) -> None:
        payload = self.get_json("/api/config")

        self.assertIn("model", payload)
        self.assertIn("apiKeyConfigured", payload)
        self.assertNotIn("apiKey", payload)

    def test_homepage_serves_static_shell(self) -> None:
        with urlopen(f"{self.base_url}/", timeout=20) as response:
            body = response.read().decode("utf-8")

        self.assertEqual(response.status, 200)
        self.assertIn("<!doctype html>", body.lower())
        self.assertIn('id="runStatusStrip"', body)
        self.assertIn('id="conversationDropZone"', body)
        self.assertIn('id="chatExecutionStatus"', body)
        self.assertIn('id="newConversationButton"', body)
        self.assertIn('id="copyOutputButton"', body)

    def test_app_endpoint_exposes_agent_team_contract(self) -> None:
        payload = self.get_json("/api/app")

        self.assertEqual(payload["contract"]["version"], server.API_CONTRACT_VERSION)
        self.assertEqual(
            payload["contract"]["stateSchemaVersion"], server.STATE_SCHEMA_VERSION
        )
        self.assertIn("statusCatalog", payload["contract"])
        self.assertEqual(
            payload["contract"]["statusCatalog"]["labels"]["thinking"], "思考中"
        )
        self.assertIn(
            "agent_working", payload["contract"]["statusCatalog"]["classes"]["running"]
        )
        self.assertIn(
            "tool_calling", payload["contract"]["statusCatalog"]["classes"]["running"]
        )
        self.assertIn("saving", payload["contract"]["statusCatalog"]["classes"]["running"])
        self.assertIn("waiting", payload["contract"]["taskStatusSequence"])
        self.assertIn("tool_calling", payload["contract"]["taskStatusSequence"])
        self.assertIn("streaming", payload["contract"]["taskStatusSequence"])
        self.assertIn("saving", payload["contract"]["taskStatusSequence"])
        self.assertEqual(
            payload["contract"]["taskStatusSequence"],
            [phase["id"] for phase in payload["executionPhases"]],
        )
        self.assertTrue(
            {
                "chat-message",
                "suggested-command",
                "run-report",
                "workspace-log",
                "command-row",
                "output-card",
                "conversation-copy",
            }.issubset(set(payload["contract"]["copySurfaces"]))
        )
        self.assertTrue(
            {"tool", "progress", "time"}.issubset(
                set(payload["contract"]["statusDetailFields"])
            )
        )
        self.assertEqual(payload["contract"]["endpoints"]["chat"], "/api/chat")
        self.assertEqual(payload["contract"]["endpoints"]["uploads"], "/api/uploads")
        self.assertEqual(payload["contract"]["localExecution"]["routing"]["code"], "claude")
        self.assertIn("uploadBodyBytes", payload["contract"]["limits"])
        self.assertIn("localExecution", payload)
        self.assertIn("csrfToken", payload)
        self.assertGreaterEqual(len(payload["agents"]), 10)
        self.assertGreaterEqual(len(payload["skills"]), 10)
        self.assertIn("conversations", payload)
        self.assertTrue(payload["coverage"]["passes"])
        self.assertIn("agentActivity", payload)
        self.assertGreaterEqual(len(payload["agentActivity"]), 10)

    def test_static_assets_are_not_cached(self) -> None:
        with self.get_response("/styles.css") as response:
            self.assertEqual(response.status, 200)
            self.assertEqual(response.headers["Cache-Control"], "no-store")

    def test_status_endpoint_exposes_crewai_optimization_contract(self) -> None:
        payload = self.get_json("/api/status")
        crewai = payload["crewai"]
        capability_ids = {item["id"] for item in crewai["capabilities"]}

        self.assertTrue(
            {
                "planning",
                "memory",
                "events",
                "async-kickoff",
                "streaming",
                "flow-persistence",
                "llm-hooks",
                "local-control-plane",
            }.issubset(capability_ids)
        )
        self.assertIn("optimization", crewai)
        self.assertGreaterEqual(len(crewai["optimization"]["lanes"]), 10)
        self.assertTrue(
            all(
                {"id", "status", "action", "impact", "evidence"}.issubset(lane)
                for lane in crewai["optimization"]["lanes"]
            )
        )
        lane_ids = {lane["id"] for lane in crewai["optimization"]["lanes"]}
        self.assertTrue(
            {
                "planning",
                "async-kickoff",
                "streaming",
                "flow-persistence",
                "structured-output",
                "mcp-security",
            }.issubset(lane_ids)
        )
        self.assertGreaterEqual(len(crewai["optimization"]["scorecard"]), 6)
        for item in crewai["optimization"]["scorecard"]:
            self.assertTrue({"id", "label", "score", "detail"}.issubset(item))
            self.assertGreaterEqual(item["score"], 0)
            self.assertLessEqual(item["score"], 100)
        self.assertEqual(
            [phase["id"] for phase in crewai["optimization"]["executionPhases"]],
            self.get_json("/api/app")["contract"]["taskStatusSequence"],
        )
        self.assertIn("OTEL_SDK_DISABLED", crewai["telemetryHint"])
        self.assertIn("uv run crewai --help", crewai["recommendedCommands"])
        self.assertIn(
            "uv run crewai create crew crew_studio_team",
            crewai["recommendedCommands"],
        )
        self.assertIn(
            "uv run crewai create flow crew_studio_flow",
            crewai["recommendedCommands"],
        )
        self.assertIn("uv run crewai flow --help", payload["quickCommands"])
        self.assertIn(
            "uv run python -m unittest dashboard\\test_dashboard_contract.py",
            crewai["recommendedCommands"],
        )

    def test_run_status_visibility_contract_contains_labels_classes_and_current_status(
        self,
    ) -> None:
        app_payload = self.get_json("/api/app")
        labels = app_payload["contract"]["statusCatalog"]["labels"]
        classes = app_payload["contract"]["statusCatalog"]["classes"]

        for state in (
            "waiting",
            "queued",
            "thinking",
            "assigning",
            "agent_working",
            "tool_calling",
            "streaming",
            "synthesizing",
            "reviewing",
            "saving",
            "completed",
            "failed",
            "blocked",
            "waiting_input",
        ):
            self.assertIn(state, labels)
        for state in (
            "thinking",
            "assigning",
            "working",
            "agent_working",
            "tool_calling",
            "streaming",
            "synthesizing",
            "reviewing",
            "saving",
        ):
            self.assertIn(state, classes["running"])

        payload = self.post_json(
            "/api/runs",
            {
                "goal": "visible status contract",
                "agentId": "crew-lead",
                "workflowId": "goal-to-plan",
            },
            token=self.csrf_token(),
            origin=self.base_url,
        )
        current_status = payload["run"]["currentStatus"]
        self.assertTrue(
            {
                "state",
                "label",
                "agent",
                "task",
                "detail",
                "tool",
                "progress",
                "time",
            }.issubset(current_status)
        )
        detail = self.get_json(f"/api/runs/{payload['run']['id']}")
        self.assertEqual(detail["run"]["currentStatus"], current_status)
        self.assertTrue(all(event.get("state") for event in detail["events"]))
        self.assertTrue(all(event.get("task") for event in detail["events"]))
        self.assertTrue(all(event.get("label") for event in detail["events"]))
        self.assertTrue(all(event.get("agentId") for event in detail["events"]))
        self.assertTrue(all(event.get("tool") for event in detail["events"]))
        self.assertTrue(all(event.get("progress") is not None for event in detail["events"]))
        self.assertTrue(
            any(
                activity["state"] in {"working", "agent_working", "tool_calling", "completed"}
                for activity in self.get_json("/api/app")["agentActivity"]
            )
        )

    def test_model_output_cleanup_handles_responses_and_chat_completion_payloads(
        self,
    ) -> None:
        response_text = server.extract_response_text(
            {
                "output": [
                    {
                        "content": [
                            {
                                "type": "output_text",
                                "text": "\x1b[31m结论\x1b[0m\n\n\n****\n- 保留任务内容",
                            }
                        ]
                    }
                ]
            }
        )
        output_text = server.extract_response_text(
            {
                "output_text": "\x00结论\r\n```text\r\n====\r\n- 可读内容\r\n```",
            }
        )
        chat_text = server.extract_response_text(
            {
                "choices": [
                    {
                        "message": {
                            "content": "###\n建议\n\n\n----\n- 运行合约测试"
                        }
                    }
                ]
            }
        )

        self.assertNotIn("\x1b", response_text)
        self.assertNotIn("****", response_text)
        self.assertNotIn("\n\n\n", response_text)
        self.assertIn("- 保留任务内容", response_text)
        self.assertNotIn("----", chat_text)
        self.assertIn("- 运行合约测试", chat_text)
        self.assertNotIn("\x00", output_text)
        self.assertNotIn("```", output_text)
        self.assertNotIn("====", output_text)
        self.assertIn("- 可读内容", output_text)

    def test_get_with_non_loopback_host_is_rejected(self) -> None:
        request = Request(
            f"{self.base_url}/api/app", headers={"Host": "attacker.example"}
        )

        with self.assertRaises(HTTPError) as raised:
            urlopen(request, timeout=20)

        self.assertEqual(raised.exception.code, 403)

    def test_post_without_csrf_token_is_rejected(self) -> None:
        request = Request(
            f"{self.base_url}/api/runs",
            data=json.dumps({"goal": "blocked"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )

        with self.assertRaises(HTTPError) as raised:
            urlopen(request, timeout=20)

        self.assertEqual(raised.exception.code, 403)

    def test_post_with_bad_content_type_is_rejected(self) -> None:
        request = Request(
            f"{self.base_url}/api/runs",
            data=json.dumps({"goal": "blocked"}).encode("utf-8"),
            headers={
                "Content-Type": "text/plain",
                "X-Crew-Studio-Token": self.csrf_token(),
            },
            method="POST",
        )

        with self.assertRaises(HTTPError) as raised:
            urlopen(request, timeout=20)

        self.assertEqual(raised.exception.code, 415)

    def test_post_with_cross_site_origin_is_rejected(self) -> None:
        request = Request(
            f"{self.base_url}/api/runs",
            data=json.dumps({"goal": "blocked"}).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "X-Crew-Studio-Token": self.csrf_token(),
                "Origin": "https://attacker.example",
            },
            method="POST",
        )

        with self.assertRaises(HTTPError) as raised:
            urlopen(request, timeout=20)

        self.assertEqual(raised.exception.code, 403)

    def test_upload_without_csrf_token_is_rejected(self) -> None:
        boundary = "----CrewStudioMissingToken"
        body = f"--{boundary}--\r\n".encode("utf-8")
        request = Request(
            f"{self.base_url}/api/uploads",
            data=body,
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
            method="POST",
        )

        with self.assertRaises(HTTPError) as raised:
            urlopen(request, timeout=20)

        self.assertEqual(raised.exception.code, 403)

    def test_upload_with_bad_content_type_is_rejected(self) -> None:
        request = Request(
            f"{self.base_url}/api/uploads",
            data=b"not multipart",
            headers={
                "Content-Type": "text/plain",
                "X-Crew-Studio-Token": self.csrf_token(),
            },
            method="POST",
        )

        with self.assertRaises(HTTPError) as raised:
            urlopen(request, timeout=20)

        self.assertEqual(raised.exception.code, 415)

    def test_upload_with_cross_site_origin_is_rejected(self) -> None:
        with self.assertRaises(HTTPError) as raised:
            self.post_multipart(
                "/api/uploads",
                fields={},
                files=[("files", "blocked.txt", "text/plain", b"blocked")],
                token=self.csrf_token(),
                origin="https://attacker.example",
            )

        self.assertEqual(raised.exception.code, 403)

    def test_oversized_upload_payload_is_rejected(self) -> None:
        original_limit = server.MAX_UPLOAD_BODY_BYTES
        server.MAX_UPLOAD_BODY_BYTES = 8
        try:
            with self.assertRaises(HTTPError) as raised:
                self.post_multipart(
                    "/api/uploads",
                    fields={},
                    files=[("files", "large.bin", "application/octet-stream", b"0123456789")],
                    token=self.csrf_token(),
                    origin=self.base_url,
                )
        finally:
            server.MAX_UPLOAD_BODY_BYTES = original_limit

        self.assertEqual(raised.exception.code, 413)

    def test_local_execution_bind_and_request_host_must_be_loopback(self) -> None:
        self.assertTrue(server.local_execution_bind_allowed("127.0.0.1"))
        self.assertTrue(server.local_execution_bind_allowed("localhost"))
        self.assertTrue(server.local_execution_bind_allowed("::1"))
        self.assertTrue(server.is_loopback_address("[::1]:8765"))
        self.assertFalse(server.local_execution_bind_allowed("0.0.0.0"))
        self.assertFalse(server.local_execution_bind_allowed("192.168.1.10"))

    def test_oversized_json_payload_is_rejected(self) -> None:
        request = Request(
            f"{self.base_url}/api/runs",
            data=json.dumps({"goal": "x" * (server.MAX_JSON_BODY_BYTES + 1)}).encode(
                "utf-8"
            ),
            headers={
                "Content-Type": "application/json",
                "X-Crew-Studio-Token": self.csrf_token(),
            },
            method="POST",
        )

        with self.assertRaises(HTTPError) as raised:
            urlopen(request, timeout=20)

        self.assertEqual(raised.exception.code, 413)

    def test_run_with_unknown_attachment_id_is_rejected(self) -> None:
        with self.assertRaises(HTTPError) as raised:
            self.post_json(
                "/api/runs",
                {
                    "goal": "blocked missing attachment",
                    "agentId": "crew-lead",
                    "workflowId": "goal-to-plan",
                    "attachmentIds": ["missing-file-id"],
                    "localExecution": True,
                },
                token=self.csrf_token(),
                origin=self.base_url,
            )

        self.assertEqual(raised.exception.code, 400)

    def test_run_creation_persists_events_and_artifact(self) -> None:
        payload = self.post_json(
            "/api/runs",
            {
                "goal": "contract test run",
                "agentId": "crew-lead",
                "workflowId": "goal-to-plan",
            },
            token=self.csrf_token(),
            origin=self.base_url,
        )

        run_id = payload["run"]["id"]
        detail = self.get_json(f"/api/runs/{run_id}")

        self.assertEqual(payload["run"]["status"], "completed")
        self.assertGreaterEqual(len(detail["events"]), 5)
        self.assertEqual(len(detail["artifacts"]), 1)
        self.assertIn("currentStatus", payload["run"])
        self.assertEqual(payload["run"]["currentStatus"]["state"], "completed")
        event_types = [event["type"] for event in detail["events"]]
        self.assertIn("thinking", event_types)
        self.assertIn("assigning", event_types)
        self.assertIn("agent_working", event_types)
        self.assertIn("tool_calling", event_types)
        self.assertIn("streaming", event_types)
        self.assertIn("reviewing", event_types)
        self.assertIn("saving", event_types)
        self.assertIn("completed", event_types)
        self.assertNotIn("crew_kickoff_completed", event_types)
        self.assertEqual(payload["run"]["currentStatus"]["label"], "已完成")

    def test_legacy_run_state_is_normalized_for_status_display(self) -> None:
        server.write_state(
            {
                "schemaVersion": 1,
                "runs": [
                    {
                        "id": "legacy-run",
                        "name": "Legacy run",
                        "goal": "legacy state",
                        "status": "completed",
                        "createdAt": "2026-05-20 01:00:00",
                        "owner": "crew-lead",
                        "progress": 100,
                        "artifactIds": [],
                    }
                ],
                "events": {
                    "legacy-run": [
                        {
                            "time": "01:00:01",
                            "type": "crew_kickoff_started",
                            "agent": "团队教练",
                            "message": "接收目标。",
                        },
                        {
                            "time": "01:00:02",
                            "type": "crew_kickoff_completed",
                            "agent": "审查官",
                            "message": "运行完成。",
                        },
                    ]
                },
                "artifacts": [],
                "conversations": [],
                "messages": {},
            }
        )
        try:
            payload = self.get_json("/api/app")
            detail = self.get_json("/api/runs/legacy-run")
        finally:
            server.write_state(server.initial_state())

        self.assertEqual(payload["runs"][0]["currentStatus"]["state"], "completed")
        self.assertEqual(payload["runs"][0]["currentStatus"]["label"], "已完成")
        self.assertEqual(
            server.read_state()["schemaVersion"], server.STATE_SCHEMA_VERSION
        )
        event_types = [event["type"] for event in detail["events"]]
        self.assertIn("thinking", event_types)
        self.assertIn("completed", event_types)
        self.assertNotIn("crew_kickoff_completed", event_types)

    def test_state_normalization_repairs_conversation_shape(self) -> None:
        server.write_state(
            {
                "schemaVersion": 1,
                "runs": [],
                "events": {},
                "artifacts": [],
                "conversations": [
                    {
                        "id": "broken-conversation",
                        "title": "\x1b[31mLegacy\x1b[0m",
                        "agentId": "missing-agent",
                    }
                ],
                "messages": {
                    "broken-conversation": [
                        {
                            "role": "assistant",
                            "text": "ok\n****",
                            "meta": "invalid",
                        }
                    ]
                },
            }
        )
        try:
            detail = self.get_json("/api/conversations/broken-conversation")
        finally:
            server.write_state(server.initial_state())

        self.assertEqual(detail["conversation"]["agentId"], "crew-lead")
        self.assertEqual(detail["conversation"]["messageCount"], 1)
        self.assertEqual(detail["messages"][0]["agentId"], "crew-lead")
        self.assertIsInstance(detail["messages"][0]["meta"], dict)
        self.assertNotIn("\x1b", detail["messages"][0]["text"])

    def test_run_goal_html_is_stored_as_data(self) -> None:
        malicious_goal = "<img src=x onerror=alert(1)>"
        payload = self.post_json(
            "/api/runs",
            {
                "goal": malicious_goal,
                "agentId": "crew-lead",
                "workflowId": "goal-to-plan",
            },
            token=self.csrf_token(),
            origin=self.base_url,
        )

        run_id = payload["run"]["id"]
        detail = self.get_json(f"/api/runs/{run_id}")
        event_messages = [event["message"] for event in detail["events"]]

        self.assertIn(malicious_goal, payload["run"]["goal"])
        self.assertTrue(any(malicious_goal in message for message in event_messages))
        app_js = Path(server.DASHBOARD_DIR, "app.js").read_text(encoding="utf-8")
        render_events = app_js[
            app_js.index("const renderEvents") : app_js.index("const renderArtifact")
        ]
        self.assertIn("textContent", render_events)
        self.assertNotIn("innerHTML", render_events)

    def test_upload_endpoint_persists_arbitrary_file_metadata(self) -> None:
        token = self.csrf_token()
        upload = self.post_multipart(
            "/api/uploads",
            fields={"conversationId": "conversation-welcome"},
            files=[
                (
                    "files",
                    "notes.bin",
                    "application/octet-stream",
                    b"\x00\x01Crew Studio upload",
                )
            ],
            token=token,
            origin=self.base_url,
        )

        attachments = upload["attachments"]
        self.assertEqual(len(attachments), 1)
        attachment = attachments[0]
        self.assertEqual(attachment["originalName"], "notes.bin")
        self.assertEqual(attachment["contentType"], "application/octet-stream")
        self.assertEqual(attachment["size"], len(b"\x00\x01Crew Studio upload"))
        self.assertTrue(Path(attachment["path"]).exists())
        self.assertEqual(
            Path(attachment["path"]).read_bytes(), b"\x00\x01Crew Studio upload"
        )
        app_payload = self.get_json("/api/app")
        self.assertTrue(
            any(item["id"] == attachment["id"] for item in app_payload["attachments"])
        )

    def test_upload_sanitizes_traversal_filenames(self) -> None:
        upload = self.post_multipart(
            "/api/uploads",
            fields={},
            files=[("files", "../evil.py", "text/x-python", b"print('safe')")],
            token=self.csrf_token(),
            origin=self.base_url,
        )

        attachment = upload["attachments"][0]
        stored_path = Path(attachment["path"]).resolve()
        self.assertEqual(attachment["originalName"], "evil.py")
        self.assertTrue(server.UPLOAD_DIR.resolve() in stored_path.parents)
        self.assertEqual(stored_path.read_bytes(), b"print('safe')")

    def test_chat_includes_uploaded_attachments_and_routes_local_cli(self) -> None:
        token = self.csrf_token()
        upload = self.post_multipart(
            "/api/uploads",
            fields={"conversationId": "conversation-welcome"},
            files=[("files", "app.py", "text/x-python", b"print('hi')")],
            token=token,
            origin=self.base_url,
        )
        attachment_id = upload["attachments"][0]["id"]

        original_call_codex_model = server.call_codex_model

        def fake_call_codex_model(
            message: str,
            agent_id: str | None = None,
            attachments: list[dict[str, object]] | None = None,
        ) -> dict[str, object]:
            self.assertEqual(message, "fix this code")
            self.assertEqual(agent_id, "frontend-dev")
            self.assertEqual(len(attachments or []), 1)
            return {
                "ok": True,
                "reply": "已读取附件并路由到 Claude Code。",
                "suggestedCommand": "claude --print <prompt>",
                "source": "local-cli",
                "model": "claude",
                "provider": "Claude Code",
                "route": server.select_local_cli(message, agent_id, attachments or []),
                "attachments": [
                    server.public_attachment_metadata(item)
                    for item in (attachments or [])
                ],
                "agent": server.agent_by_id(agent_id),
            }

        server.call_codex_model = fake_call_codex_model
        try:
            chat = self.post_json(
                "/api/chat",
                {
                    "conversationId": "conversation-welcome",
                    "agentId": "frontend-dev",
                    "message": "fix this code",
                    "attachmentIds": [attachment_id],
                },
                token=token,
                origin=self.base_url,
            )
        finally:
            server.call_codex_model = original_call_codex_model

        self.assertEqual(chat["provider"], "Claude Code")
        self.assertEqual(chat["route"]["id"], "claude")
        self.assertFalse(chat["delivery"]["verified"])
        self.assertEqual(
            chat["conversation"]["messages"][-1]["meta"]["delivery"]["state"],
            "unverified",
        )
        self.assertEqual(
            chat["conversation"]["messages"][0]["meta"]["source"], "system"
        )
        self.assertEqual(
            chat["conversation"]["messages"][-2]["meta"]["attachments"][0]["id"],
            attachment_id,
        )
        self.assertEqual(
            chat["conversation"]["messages"][-1]["meta"]["route"]["id"], "claude"
        )

    def test_chat_with_upload_bound_to_missing_conversation_creates_new_thread(
        self,
    ) -> None:
        token = self.csrf_token()
        upload = self.post_multipart(
            "/api/uploads",
            fields={"conversationId": "missing-conversation"},
            files=[("files", "brief.txt", "text/plain", b"hello")],
            token=token,
            origin=self.base_url,
        )
        attachment_id = upload["attachments"][0]["id"]
        original_call_codex_model = server.call_codex_model

        def fake_call_codex_model(
            message: str,
            agent_id: str | None = None,
            attachments: list[dict[str, object]] | None = None,
        ) -> dict[str, object]:
            return {
                "ok": True,
                "reply": "created with upload",
                "suggestedCommand": "codex exec <stdin-prompt>",
                "source": "test-double",
                "model": "fake-model",
                "provider": "fake-provider",
                "attachments": [
                    server.public_attachment_metadata(item)
                    for item in (attachments or [])
                ],
                "agent": server.agent_by_id(agent_id),
            }

        server.call_codex_model = fake_call_codex_model
        try:
            chat = self.post_json(
                "/api/chat",
                {
                    "conversationId": "missing-conversation",
                    "agentId": "crew-lead",
                    "message": "use the upload",
                    "attachmentIds": [attachment_id],
                },
                token=token,
                origin=self.base_url,
            )
        finally:
            server.call_codex_model = original_call_codex_model

        self.assertNotEqual(chat["conversation"]["id"], "missing-conversation")
        self.assertEqual(chat["attachments"][0]["id"], attachment_id)
        self.assertEqual(
            chat["conversation"]["messages"][-2]["meta"]["attachments"][0]["id"],
            attachment_id,
        )

    def test_local_cli_routing_and_command_construction_contract(self) -> None:
        code_route = server.select_local_cli("修复 Python 报错", "crew-lead", [])
        design_route = server.select_local_cli("优化界面配色和排版", "crew-lead", [])
        default_route = server.select_local_cli("整理今天的项目计划", "crew-lead", [])
        startup_route = server.select_local_cli(
            "复刻一个可运行、可验证、可交付的本地 CrewAI Agent Team 控制台。",
            "crew-lead",
            [],
        )
        automation_route = server.select_local_cli(
            "Set up an automation workflow for scheduled report jobs.",
            "crew-lead",
            [],
        )
        attached_code_route = server.select_local_cli(
            "看一下附件",
            "crew-lead",
            [{"originalName": "dashboard/app.js"}],
        )

        self.assertEqual(code_route["id"], "claude")
        self.assertEqual(design_route["id"], "gemini")
        self.assertEqual(default_route["id"], "codex")
        self.assertEqual(startup_route["id"], "codex")
        self.assertEqual(automation_route["id"], "openclaw")
        self.assertEqual(attached_code_route["id"], "claude")
        self.assertEqual(
            server.select_local_cli(
                "Improve the UI palette and visual style in dashboard/styles.css",
                "crew-lead",
                [{"originalName": "dashboard/styles.css"}],
            )["id"],
            "gemini",
        )
        self.assertEqual(
            server.select_local_cli(
                "Fix the CSS regression in dashboard/styles.css",
                "frontend-dev",
                [{"originalName": "dashboard/styles.css"}],
            )["id"],
            "claude",
        )
        self.assertEqual(
            server.select_local_cli(
                "General planning task, no code or visual design needed.",
                "crew-lead",
                [],
            )["id"],
            "codex",
        )

        prompt = server.build_local_cli_prompt(
            "Reply exactly: OK",
            server.agent_by_id("crew-lead"),
            code_route,
            [],
        )
        self.assertIn("Complete the user task in this invocation now.", prompt)
        self.assertIn("Do not ask for more instructions", prompt)

        self.assertIn(
            "--permission-mode",
            server.local_cli_invocation("claude", "prompt")["displayArgs"],
        )
        self.assertIn(
            "--approval-mode",
            server.local_cli_invocation("gemini", "prompt")["displayArgs"],
        )
        self.assertIn(
            "--allowed-mcp-server-names",
            server.local_cli_invocation("gemini", "prompt")["displayArgs"],
        )
        self.assertIn(
            "--allowed-tools",
            server.local_cli_invocation("gemini", "prompt")["displayArgs"],
        )
        self.assertIn(
            "json",
            server.local_cli_invocation("gemini", "prompt")["displayArgs"],
        )
        self.assertNotIn(
            "--yolo",
            server.local_cli_invocation("gemini", "prompt")["displayArgs"],
        )
        self.assertNotIn(
            "--prompt",
            server.local_cli_invocation("gemini", "prompt")["displayArgs"],
        )
        self.assertIn(
            "<stdin-prompt>",
            server.local_cli_invocation("gemini", "prompt")["displayArgs"],
        )
        self.assertIn(
            "--dangerously-bypass-approvals-and-sandbox",
            server.local_cli_invocation("codex", "prompt")["displayArgs"],
        )
        self.assertIn(
            "--output-last-message",
            server.local_cli_invocation("codex", "prompt")["displayArgs"],
        )
        self.assertNotIn(
            "--ask-for-approval",
            server.local_cli_invocation("codex", "prompt")["displayArgs"],
        )
        openclaw_invocation = server.local_cli_invocation("openclaw", "prompt")
        self.assertEqual(
            openclaw_invocation["args"][:4],
            ["openclaw", "agent", "--local", "--json"],
        )
        self.assertIn("--message", openclaw_invocation["args"])
        self.assertNotIn("--add-dir", openclaw_invocation["args"])
        self.assertNotIn("--print", openclaw_invocation["args"])
        self.assertIn("<stdin-prompt>", openclaw_invocation["displayArgs"])
        self.assertEqual(openclaw_invocation["stdin"], "")

    def test_local_cli_failure_returns_non_ok_fallback(self) -> None:
        original_run_local_cli = server.run_local_cli

        def fake_run_local_cli(provider_id: str, prompt: str) -> dict[str, object]:
            return {
                "ok": False,
                "command": f"{provider_id} <stdin-prompt>",
                "stdout": "",
                "stderr": "boom",
                "output": "boom",
                "returnCode": 1,
                "durationMs": 1,
            }

        server.run_local_cli = fake_run_local_cli
        try:
            result = server.call_codex_model("整理今天的项目计划", "crew-lead", [])
        finally:
            server.run_local_cli = original_run_local_cli

        self.assertFalse(result["ok"])
        self.assertEqual(result["source"], "local-fallback")
        self.assertEqual(result["error"], "boom")
        self.assertIn("<stdin-prompt>", result["suggestedCommand"])
        self.assertEqual(result["delivery"]["state"], "failed")

    def test_gemini_design_reply_is_not_marked_as_verified_delivery(self) -> None:
        original_run_local_cli = server.run_local_cli

        def fake_run_local_cli(provider_id: str, prompt: str) -> dict[str, object]:
            self.assertEqual(provider_id, "gemini")
            return {
                "ok": True,
                "command": f"{provider_id} <stdin-prompt>",
                "stdout": "我已完成全面优化。",
                "stderr": "",
                "output": "我已完成全面优化。",
                "returnCode": 0,
                "durationMs": 1,
            }

        server.run_local_cli = fake_run_local_cli
        try:
            result = server.call_codex_model(
                "优化当前 Crew Studio 的网页设计",
                "prototype-designer",
                [],
            )
        finally:
            server.run_local_cli = original_run_local_cli

        self.assertTrue(result["ok"])
        self.assertEqual(result["provider"], "Gemini CLI")
        self.assertEqual(result["delivery"]["state"], "response_only")
        self.assertFalse(result["delivery"]["verified"])
        self.assertIn("不能据此确认文件已修改", result["delivery"]["message"])

    def test_run_local_cli_failure_marks_run_failed(self) -> None:
        original_call_codex_model = server.call_codex_model

        def fake_call_codex_model(
            message: str,
            agent_id: str | None = None,
            attachments: list[dict[str, object]] | None = None,
        ) -> dict[str, object]:
            route = server.select_local_cli(message, agent_id, attachments or [])
            return {
                "ok": False,
                "reply": "fallback reply",
                "error": "local cli failed",
                "suggestedCommand": "codex exec <stdin-prompt>",
                "source": "local-fallback",
                "model": route["command"],
                "provider": route["name"],
                "route": route,
                "attachments": [],
                "agent": server.agent_by_id(agent_id),
            }

        server.call_codex_model = fake_call_codex_model
        try:
            payload = self.post_json(
                "/api/runs",
                {
                    "goal": "整理今天的项目计划",
                    "agentId": "crew-lead",
                    "workflowId": "goal-to-plan",
                    "localExecution": True,
                },
                token=self.csrf_token(),
                origin=self.base_url,
            )
        finally:
            server.call_codex_model = original_call_codex_model

        self.assertFalse(payload["ok"])
        self.assertEqual(payload["run"]["status"], "failed")
        self.assertEqual(payload["run"]["currentStatus"]["state"], "failed")
        self.assertTrue(
            any(event["state"] == "failed" for event in payload["events"])
        )
        self.assertIn("local cli failed", payload["artifact"]["content"])

    def test_local_cli_uses_resolved_windows_executable_path(self) -> None:
        original_which = server.shutil.which
        original_run = server.subprocess.run
        calls: list[list[str]] = []

        class FakeResult:
            stdout = "ok"
            stderr = ""
            returncode = 0

        def fake_which(command: str) -> str:
            return f"C:\\Tools\\{command}.CMD"

        def fake_run(args: list[str], **_: object) -> FakeResult:
            calls.append(args)
            return FakeResult()

        server.shutil.which = fake_which
        server.subprocess.run = fake_run
        try:
            result = server.run_local_cli("claude", "prompt")
        finally:
            server.shutil.which = original_which
            server.subprocess.run = original_run

        self.assertTrue(result["ok"])
        self.assertEqual(calls[0][0], "C:\\Tools\\claude.CMD")

    def test_successful_local_cli_prefers_stdout_over_stderr_logs(self) -> None:
        original_which = server.shutil.which
        original_run = server.subprocess.run

        class FakeResult:
            stdout = "clean answer"
            stderr = "[log_123] noisy transport log"
            returncode = 0

        def fake_which(command: str) -> str:
            return f"C:\\Tools\\{command}.CMD"

        def fake_run(args: list[str], **_: object) -> FakeResult:
            return FakeResult()

        server.shutil.which = fake_which
        server.subprocess.run = fake_run
        try:
            result = server.run_local_cli("claude", "prompt")
        finally:
            server.shutil.which = original_which
            server.subprocess.run = original_run

        self.assertEqual(result["output"], "clean answer")

    def test_local_cli_extracts_structured_claude_json_result(self) -> None:
        original_which = server.shutil.which
        original_run = server.subprocess.run

        class FakeResult:
            stdout = "\n".join(
                [
                    "[log_123abc] sending request {",
                    '  method: "post",',
                    "}",
                    '{"type":"result","result":"clean answer","subtype":"success"}',
                ]
            )
            stderr = ""
            returncode = 0

        def fake_which(command: str) -> str:
            return f"C:\\Tools\\{command}.CMD"

        def fake_run(args: list[str], **_: object) -> FakeResult:
            return FakeResult()

        server.shutil.which = fake_which
        server.subprocess.run = fake_run
        try:
            result = server.run_local_cli("claude", "prompt")
        finally:
            server.shutil.which = original_which
            server.subprocess.run = original_run

        self.assertEqual(result["output"], "clean answer")
        self.assertNotIn("[log_", result["output"])

    def test_local_cli_extracts_structured_gemini_json_response(self) -> None:
        raw = "\n".join(
            [
                "{",
                '  "session_id": "test-session",',
                '  "response": "clean design answer"',
                "}",
                "Warning: 256-color support not detected.",
                "YOLO mode is enabled.",
            ]
        )

        self.assertEqual(
            server.extract_cli_result_text(raw),
            "clean design answer",
        )

    def test_empty_structured_cli_response_does_not_render_raw_json(self) -> None:
        raw = '{ "session_id": "test-session", "response": "" }'

        self.assertEqual(server.extract_cli_result_text(raw), "")

    def test_gemini_windows_async_assertion_keeps_clean_stdout(self) -> None:
        original_which = server.shutil.which
        original_run = server.subprocess.run

        class FakeResult:
            stdout = "clean gemini answer"
            stderr = "Assertion failed: !(handle->flags & UV_HANDLE_CLOSING)"
            returncode = 3221226505

        def fake_which(command: str) -> str:
            return f"C:\\Tools\\{command}.CMD"

        def fake_run(args: list[str], **_: object) -> FakeResult:
            return FakeResult()

        server.shutil.which = fake_which
        server.subprocess.run = fake_run
        try:
            result = server.run_local_cli("gemini", "prompt")
        finally:
            server.shutil.which = original_which
            server.subprocess.run = original_run

        self.assertTrue(result["ok"])
        self.assertEqual(result["output"], "clean gemini answer")

    def test_local_cli_extracts_openclaw_json_reply(self) -> None:
        self.assertEqual(
            server.extract_cli_result_text('{"reply":"clean openclaw answer"}'),
            "clean openclaw answer",
        )

    def test_codex_local_cli_prefers_output_last_message_file(self) -> None:
        original_which = server.shutil.which
        original_run = server.subprocess.run
        captured_args: list[str] = []

        class FakeResult:
            stdout = "noisy codex event log"
            stderr = ""
            returncode = 0

        def fake_which(command: str) -> str:
            return f"C:\\Tools\\{command}.CMD"

        def fake_run(args: list[str], **_: object) -> FakeResult:
            captured_args.extend(args)
            output_path = args[args.index("--output-last-message") + 1]
            Path(output_path).write_text("clean codex answer", encoding="utf-8")
            return FakeResult()

        server.shutil.which = fake_which
        server.subprocess.run = fake_run
        try:
            result = server.run_local_cli("codex", "prompt")
        finally:
            server.shutil.which = original_which
            server.subprocess.run = original_run

        self.assertTrue(result["ok"])
        self.assertEqual(result["output"], "clean codex answer")
        self.assertIn("--output-last-message", captured_args)
        self.assertFalse(Path(captured_args[captured_args.index("--output-last-message") + 1]).exists())

    def test_clean_model_output_removes_cli_transport_logs(self) -> None:
        raw = "\n".join(
            [
                "[log_abcdef] response start {",
                'url: "https://example.test/v1/messages",',
                "headers: {",
                '  "report-to": "{\\"group\\":\\"cf-nel\\"}",',
                "},",
                "durationMs: 120,",
                "}",
                "response 200 https://example.test/v1/messages Headers {",
                '  "content-type": "text/event-stream",',
                "} ReadableStream {",
                "  text: [Function: text],",
                "}",
                "Ready. Waiting for instructions.",
                "clean answer",
            ]
        )

        self.assertEqual(server.clean_model_output(raw), "clean answer")

    def test_conversation_create_chat_and_delete(self) -> None:
        token = self.csrf_token()
        created = self.post_json(
            "/api/conversations",
            {"title": "Contract conversation", "agentId": "crew-lead"},
            token=token,
            origin=self.base_url,
        )
        conversation_id = created["conversation"]["id"]
        detail = self.get_json(f"/api/conversations/{conversation_id}")

        self.assertEqual(detail["conversation"]["title"], "Contract conversation")
        self.assertEqual(detail["conversation"]["messageCount"], 0)

        original_call_codex_model = server.call_codex_model

        def fake_call_codex_model(
            message: str,
            agent_id: str | None = None,
            attachments: list[dict[str, object]] | None = None,
        ) -> dict[str, object]:
            return {
                "ok": True,
                "reply": "\x1b[31m结论: 可以执行。\x1b[0m\n\n********\n- 下一步: 运行测试。",
                "suggestedCommand": "uv run python -m unittest dashboard\\test_dashboard_contract.py",
                "source": "test-double",
                "model": "fake-model",
                "provider": "fake-provider",
                "agent": server.agent_by_id(agent_id),
            }

        server.call_codex_model = fake_call_codex_model
        try:
            chat = self.post_json(
                "/api/chat",
                {
                    "conversationId": conversation_id,
                    "agentId": "crew-lead",
                    "message": "请给出计划",
                },
                token=token,
                origin=self.base_url,
            )
        finally:
            server.call_codex_model = original_call_codex_model

        self.assertNotIn("\x1b", chat["reply"])
        self.assertNotIn("********", chat["reply"])
        self.assertEqual(chat["suggestedCommand"], "uv run python -m unittest dashboard\\test_dashboard_contract.py")
        self.assertEqual(chat["conversation"]["messageCount"], 2)
        self.assertEqual(chat["conversation"]["messages"][0]["role"], "user")
        self.assertEqual(chat["conversation"]["messages"][1]["role"], "assistant")
        self.assertNotIn("\x1b", chat["conversation"]["messages"][1]["text"])
        self.assertNotIn("********", chat["conversation"]["messages"][1]["text"])
        self.assertEqual(
            chat["conversation"]["messages"][1]["meta"]["suggestedCommand"],
            "uv run python -m unittest dashboard\\test_dashboard_contract.py",
        )
        self.assertEqual(chat["conversation"]["messages"][1]["meta"]["source"], "test-double")
        self.assertEqual(chat["conversation"]["messages"][1]["meta"]["model"], "fake-model")
        self.assertEqual(chat["conversation"]["messages"][1]["meta"]["provider"], "fake-provider")
        conversations_after_chat = self.get_json("/api/conversations")
        self.assertTrue(
            any(
                item["id"] == conversation_id and item["messageCount"] == 2
                for item in conversations_after_chat["conversations"]
            )
        )
        app_js = Path(server.DASHBOARD_DIR, "app.js").read_text(encoding="utf-8")
        self.assertIn("const upsertConversation", app_js)
        self.assertIn("upsertConversation(result.conversation)", app_js)
        self.assertIn("const statusContract", app_js)
        self.assertIn("const statusPhaseId", app_js)
        self.assertIn("const copyButton", app_js)
        self.assertIn("const chatLifecycleEvents", app_js)
        self.assertIn("const clearPendingAttachments", app_js)
        self.assertIn("clearPendingAttachments();", app_js)
        self.assertIn(
            "const uploadFiles = async (files, conversationId = activeConversationId)",
            app_js,
        )
        self.assertIn("const conversationIdAtUploadStart = conversationId", app_js)
        self.assertIn("conversationIdAtUploadStart !== activeConversationId", app_js)
        self.assertIn("const updateChatExecutionStatus", app_js)
        self.assertIn("const hideChatExecutionStatus", app_js)
        self.assertIn("const initChatDragAndDrop", app_js)
        self.assertIn('"dragover"', app_js)
        self.assertIn('"drop"', app_js)
        self.assertIn('dropZone.addEventListener("drop"', app_js)
        self.assertIn("uploadFiles(event.dataTransfer.files)", app_js)
        self.assertIn("const renderOptimization", app_js)
        self.assertIn("optimization.scorecard", app_js)
        self.assertIn("navigator.clipboard?.writeText", app_js)
        self.assertIn('document.execCommand("copy")', app_js)
        self.assertIn('container.querySelector(".empty-state")?.remove()', app_js)
        self.assertIn(
            "const completed = result.ok !== false && Boolean(replyText.trim())",
            app_js,
        )
        self.assertIn("const delivery = result.delivery || {}", app_js)
        self.assertIn("const verifiedDelivery = completed && delivery.verified === true", app_js)
        self.assertIn('completed ? (delivery.label || "已回复，需验证") : "失败"', app_js)
        self.assertIn("工程完成仍需文件变化、测试或截图证据", app_js)
        chat_playback_block = app_js.split("const startChatStatusPlayback", 1)[1].split(
            "const sendChatMessage", 1
        )[0]
        self.assertNotIn("updateRunStatus(", chat_playback_block)
        self.assertNotIn("renderAgentActivity(", chat_playback_block)
        chat_send_block = app_js.split("const sendChatMessage", 1)[1].split(
            "const runAction", 1
        )[0]
        self.assertNotIn("updateRunStatus(", chat_send_block)
        self.assertNotIn("renderAgentActivity(", chat_send_block)
        self.assertIn("pendingDeleteConversationId", app_js)
        self.assertIn("确认删除", app_js)
        self.assertIn('typeof conversationId !== "string"', app_js)
        self.assertNotIn("window.confirm", app_js)
        self.assertIn("markdownLite(text)", app_js)
        self.assertIn("#newConversationButton", app_js)
        self.assertIn("#deleteConversationButton", app_js)
        self.assertIn("#copyOutputButton", app_js)
        self.assertIn("#chatForm", app_js)
        self.assertIn("#chatInput", app_js)
        self.assertIn("#delegateIdeaButton", app_js)
        self.assertIn("#startRunButton", app_js)
        self.assertIn("const renderAgentActivity", app_js)
        self.assertIn("const playRunEvents", app_js)
        self.assertNotIn('let activeRunId = "seed-video-replica"', app_js)

        deleted = self.delete_json(
            f"/api/conversations/{conversation_id}",
            token=token,
            origin=self.base_url,
        )
        self.assertEqual(deleted["deletedId"], conversation_id)
        self.assertEqual(deleted["deletedAttachmentIds"], [])
        self.assertEqual(deleted["attachmentDeleteErrors"], [])
        conversations = self.get_json("/api/conversations")
        self.assertFalse(
            any(
                item["id"] == conversation_id for item in conversations["conversations"]
            )
        )

    def test_delete_conversation_removes_owned_upload_files_and_metadata(self) -> None:
        token = self.csrf_token()
        created = self.post_json(
            "/api/conversations",
            {"title": "Upload cleanup", "agentId": "crew-lead"},
            token=token,
            origin=self.base_url,
        )
        conversation_id = created["conversation"]["id"]
        upload = self.post_multipart(
            "/api/uploads",
            fields={"conversationId": conversation_id},
            files=[("files", "cleanup.txt", "text/plain", b"remove me")],
            token=token,
            origin=self.base_url,
        )
        attachment = upload["attachments"][0]
        attachment_path = Path(attachment["path"])
        self.assertTrue(attachment_path.exists())

        deleted = self.delete_json(
            f"/api/conversations/{conversation_id}",
            token=token,
            origin=self.base_url,
        )

        self.assertEqual(deleted["deletedAttachmentIds"], [attachment["id"]])
        self.assertEqual(deleted["attachmentDeleteErrors"], [])
        self.assertFalse(attachment_path.exists())
        app_payload = self.get_json("/api/app")
        self.assertFalse(
            any(item["id"] == attachment["id"] for item in app_payload["attachments"])
        )

    def test_delete_last_conversation_creates_fallback_conversation(self) -> None:
        token = self.csrf_token()
        server.write_state(
            {
                "schemaVersion": server.STATE_SCHEMA_VERSION,
                "runs": [],
                "events": {},
                "artifacts": [],
                "conversations": [
                    {
                        "id": "only-conversation",
                        "title": "Only conversation",
                        "agentId": "crew-lead",
                        "createdAt": "2026-05-20 02:00:00",
                        "updatedAt": "2026-05-20 02:00:00",
                        "messageCount": 1,
                    }
                ],
                "messages": {
                    "only-conversation": [
                        {
                            "id": "msg-only",
                            "role": "assistant",
                            "agentId": "crew-lead",
                            "agentName": "Crew Studio",
                            "text": "保留到删除前",
                            "createdAt": "2026-05-20 02:00:00",
                            "meta": {},
                        }
                    ]
                },
            }
        )
        try:
            deleted = self.delete_json(
                "/api/conversations/only-conversation",
                token=token,
                origin=self.base_url,
            )
            self.assertEqual(deleted["deletedId"], "only-conversation")
            self.assertEqual(len(deleted["conversations"]), 1)
            replacement = deleted["conversations"][0]
            self.assertNotEqual(replacement["id"], "only-conversation")
            self.assertEqual(replacement["agentId"], "crew-lead")
            self.assertEqual(replacement["messageCount"], 0)
            with self.assertRaises(HTTPError) as raised:
                urlopen(
                    f"{self.base_url}/api/conversations/only-conversation",
                    timeout=20,
                )
            self.assertEqual(raised.exception.code, 404)
            replacement_detail = self.get_json(
                f"/api/conversations/{replacement['id']}"
            )
            self.assertEqual(replacement_detail["messages"], [])
        finally:
            server.write_state(server.initial_state())

    def test_unknown_action_is_rejected(self) -> None:
        request = Request(
            f"{self.base_url}/api/run",
            data=json.dumps({"id": "missing"}).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "X-Crew-Studio-Token": self.csrf_token(),
            },
            method="POST",
        )

        with self.assertRaises(HTTPError) as raised:
            urlopen(request, timeout=20)

        self.assertEqual(raised.exception.code, 400)


if __name__ == "__main__":
    unittest.main()
