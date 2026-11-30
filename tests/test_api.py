from __future__ import annotations

import uuid
from pathlib import Path

import httpx
import respx
from fastapi.testclient import TestClient


def test_health(client: TestClient) -> None:
    response = client.get("/api/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["database"] is True
    assert Path(body["data_dir"]).is_dir()


def test_empty_config_is_not_an_error(client: TestClient) -> None:
    response = client.get("/api/models")
    assert response.status_code == 200
    body = response.json()
    assert body["endpoints"] == []
    assert body["defaults"]["llm"] is None
    assert body["secret_backend"] in {"keyring", "local_file"}


def test_models_crud_keeps_keys_out_of_settings(client: TestClient, data_dir: Path) -> None:
    # Generated at runtime so no credential literal exists in the repository.
    fake_key = f"test-{uuid.uuid4().hex}"
    payload = {
        "endpoints": [
            {
                "id": "llm1",
                "name": "测试 LLM",
                "kind": "llm",
                "provider": "openai_compat",
                "base_url": "https://api.example.com/v1",
                "model": "example-model",
                "api_key": fake_key,
            }
        ],
        "defaults": {"llm": "llm1"},
    }
    response = client.put("/api/models", json=payload)
    assert response.status_code == 200, response.text
    body = response.json()
    endpoint = body["endpoints"][0]
    assert endpoint["has_api_key"] is True
    assert "api_key" not in endpoint
    assert body["defaults"]["llm"] == "llm1"

    settings_text = (data_dir / "config" / "settings.json").read_text(encoding="utf-8")
    assert fake_key not in settings_text

    # Updating without a key must preserve the stored secret.
    payload["endpoints"][0].pop("api_key")
    response = client.put("/api/models", json=payload)
    assert response.status_code == 200
    assert response.json()["endpoints"][0]["has_api_key"] is True

    # Explicit clear removes it.
    payload["endpoints"][0]["clear_api_key"] = True
    response = client.put("/api/models", json=payload)
    assert response.json()["endpoints"][0]["has_api_key"] is False


def test_default_must_match_kind(client: TestClient) -> None:
    payload = {
        "endpoints": [
            {
                "id": "emb1",
                "kind": "embedding",
                "provider": "openai_compat",
                "base_url": "https://api.example.com/v1",
                "model": "embedding-model",
            }
        ],
        "defaults": {"llm": "emb1"},
    }
    response = client.put("/api/models", json=payload)
    assert response.status_code == 400


def test_connection_test_reports_failure_without_faking_success(client: TestClient) -> None:
    payload = {
        "endpoints": [
            {
                "id": "offline",
                "kind": "llm",
                "provider": "openai_compat",
                "base_url": "http://127.0.0.1:1/v1",
                "model": "no-such-model",
                "timeout_s": 0.5,
            }
        ]
    }
    assert client.put("/api/models", json=payload).status_code == 200

    response = client.post("/api/models/test", json={"endpoint_id": "offline"})
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is False
    assert "model_unavailable" in body["detail"] or "超时" in body["detail"]


def test_settings_roundtrip(client: TestClient) -> None:
    response = client.put(
        "/api/settings",
        json={"theme": "dark", "retrieval": {"final_top": 12}, "max_task_steps": 42},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["theme"] == "dark"
    assert body["retrieval"]["final_top"] == 12
    assert body["max_task_steps"] == 42

    assert client.get("/api/settings").json()["theme"] == "dark"


def test_cross_origin_write_is_rejected(client: TestClient) -> None:
    response = client.post(
        "/api/models/test",
        json={"endpoint_id": "x"},
        headers={"Origin": "https://evil.example"},
    )
    assert response.status_code == 403


def test_usage_endpoint(client: TestClient) -> None:
    response = client.get("/api/system/usage")
    assert response.status_code == 200
    assert response.json()["items"] == []


def test_inline_test_reuses_stored_key(client: TestClient) -> None:
    fake_key = f"test-{uuid.uuid4().hex}"
    saved = {
        "id": "stored-llm",
        "kind": "llm",
        "provider": "openai_compat",
        "base_url": "https://models.test/v1",
        "model": "fake-chat",
        "api_key": fake_key,
        "timeout_s": 10,
    }
    assert client.put("/api/models", json={"endpoints": [saved]}).status_code == 200

    inline = {
        "id": "unsaved-probe",
        "kind": "llm",
        "provider": "openai_compat",
        "base_url": "https://models.test/v1",
        "model": "fake-chat",
        "timeout_s": 10,
    }
    payload = {
        "choices": [
            {
                "message": {
                    "content": "",
                    "tool_calls": [
                        {
                            "id": "call_1",
                            "type": "function",
                            "function": {"name": "ping", "arguments": '{"reason": "connectivity test"}'},
                        }
                    ],
                },
                "finish_reason": "tool_calls",
            }
        ],
        "usage": {"prompt_tokens": 10, "completion_tokens": 5},
    }
    with respx.mock(assert_all_called=True) as mock:
        mock.post("https://models.test/v1/chat/completions").mock(
            return_value=httpx.Response(200, json=payload)
        )
        response = client.post(
            "/api/models/test",
            json={"endpoint": inline, "key_endpoint_id": "stored-llm"},
        )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["ok"] is True
    assert body["tool_calling"] is True


def test_task_retry_action_has_running_event_loop(client: TestClient) -> None:
    runtime = client.app.state.runtime  # type: ignore[attr-defined]
    task = runtime.tasks_repo.create(
        mode="precise", instruction="重试动作测试", scope={"inputs": []}
    )
    runtime.tasks_repo.set_status(task["id"], "failed", stage="failed", error="synthetic")

    response = client.post(f"/api/tasks/{task['id']}/action", json={"action": "retry"})

    assert response.status_code == 200, response.text
    body = response.json()["task"]
    assert body["id"] == task["id"]
    assert body["status"] == "queued"
    assert body["error"] is None, "重试必须清掉上一次失败的错误信息"