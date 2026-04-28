"""
Unit tests for the Wati API wrapper and MCP tools.

Uses unittest.mock to patch HTTP calls — no live network required.
"""

import json
import os
import sys
from typing import Any, Dict
from unittest.mock import MagicMock, patch

import pytest

# Ensure the src tree is importable when running tests from the repo root
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

os.environ.setdefault("WATI_API_BASE_URL", "https://test.wati.io")
os.environ.setdefault("WATI_AUTH_TOKEN", "test-token")

from whatsapp_mcp.wati_api import WatiAPI  # noqa: E402


# ─── Fixtures ──────────────────────────────────────────────────────


@pytest.fixture()
def api() -> WatiAPI:
    return WatiAPI(base_url="https://test.wati.io", tenant_id="", auth_token="tok")


def _ok(body: Dict[str, Any]) -> MagicMock:
    """Build a mock requests.Response that returns body as JSON."""
    resp = MagicMock()
    resp.status_code = 200
    resp.json.return_value = body
    resp.text = json.dumps(body)
    resp.raise_for_status.return_value = None
    return resp


def _err(status: int = 401) -> MagicMock:
    import requests

    resp = MagicMock()
    resp.status_code = status
    resp.raise_for_status.side_effect = requests.HTTPError(response=resp)
    resp.text = "Unauthorized"
    return resp


# ─── Contacts ──────────────────────────────────────────────────────


class TestGetContacts:
    def test_returns_contacts(self, api: WatiAPI) -> None:
        payload = {
            "contact_list": [
                {"phone": "111", "name": "Alice", "id": "a1", "wa_id": "111"},
                {"phone": "222", "name": "Bob", "id": "b2", "wa_id": "222"},
            ]
        }
        with patch("requests.get", return_value=_ok(payload)):
            result = api.get_contacts(page_size=10, page_number=1)

        assert len(result) == 2
        assert result[0].name == "Alice"
        assert result[1].phone == "222"

    def test_returns_empty_on_bad_response(self, api: WatiAPI) -> None:
        with patch("requests.get", return_value=_ok({})):
            result = api.get_contacts()
        assert result == []

    def test_http_error_returns_empty(self, api: WatiAPI) -> None:
        with patch("requests.get", return_value=_err()):
            result = api.get_contacts()
        assert result == []


class TestSearchContacts:
    def test_paginates_until_exhausted(self, api: WatiAPI) -> None:
        """search_contacts must paginate when a full page (100) is returned."""
        page1 = {
            "contact_list": [
                {"phone": str(i), "name": f"User{i}", "id": str(i), "wa_id": str(i)}
                for i in range(100)
            ]
        }
        page2 = {
            "contact_list": [
                {"phone": "500", "name": "FindMe", "id": "500", "wa_id": "500"}
            ]
        }

        with patch("requests.get", side_effect=[_ok(page1), _ok(page2)]):
            result = api.search_contacts("findme")

        assert len(result) == 1
        assert result[0].name == "FindMe"

    def test_stops_on_partial_page(self, api: WatiAPI) -> None:
        page1 = {
            "contact_list": [
                {"phone": "1", "name": "Alice", "id": "1", "wa_id": "1"}
            ]
        }
        with patch("requests.get", return_value=_ok(page1)) as mock_get:
            api.search_contacts("alice")
        assert mock_get.call_count == 1

    def test_filters_by_phone(self, api: WatiAPI) -> None:
        page1 = {
            "contact_list": [
                {"phone": "123456", "name": "Carol", "id": "c", "wa_id": "123456"},
                {"phone": "999999", "name": "Dave", "id": "d", "wa_id": "999999"},
            ]
        }
        with patch("requests.get", return_value=_ok(page1)):
            result = api.search_contacts("123")

        assert len(result) == 1
        assert result[0].name == "Carol"


class TestGetContact:
    def test_returns_contact(self, api: WatiAPI) -> None:
        payload = {"phone": "111", "name": "Alice", "id": "a1", "wa_id": "111"}
        with patch("requests.get", return_value=_ok(payload)):
            contact = api.get_contact("111")

        assert contact is not None
        assert contact.name == "Alice"

    def test_returns_none_on_error_key(self, api: WatiAPI) -> None:
        with patch("requests.get", return_value=_ok({"error": "not found"})):
            contact = api.get_contact("999")
        assert contact is None


class TestAddContact:
    def test_adds_contact(self, api: WatiAPI) -> None:
        payload = {"phone": "555", "name": "Eve", "id": "e5", "wa_id": "555"}
        with patch("requests.post", return_value=_ok(payload)):
            contact = api.add_contact("555", "Eve")

        assert contact is not None
        assert contact.phone == "555"

    def test_returns_none_on_failure(self, api: WatiAPI) -> None:
        with patch("requests.post", return_value=_ok({"error": "duplicate"})):
            result = api.add_contact("555", "Eve")
        assert result is None


class TestGetContactCount:
    def test_returns_count(self, api: WatiAPI) -> None:
        with patch("requests.get", return_value=_ok({"count": 42})):
            assert api.get_contact_count() == 42

    def test_returns_zero_on_empty_response(self, api: WatiAPI) -> None:
        with patch("requests.get", return_value=_ok({})):
            assert api.get_contact_count() == 0


# ─── Messages ──────────────────────────────────────────────────────


class TestGetMessages:
    def test_returns_messages(self, api: WatiAPI) -> None:
        payload = {
            "message_list": [
                {"id": "m1", "text": "hello", "created": "2024-01-01T10:00:00", "owner": False},
                {"id": "m2", "text": "world", "created": "2024-01-01T10:01:00", "owner": True},
            ]
        }
        with patch("requests.get", return_value=_ok(payload)):
            msgs = api.get_messages("111")

        assert len(msgs) == 2
        assert msgs[0].id == "m1"
        assert msgs[1].owner is True

    def test_empty_on_missing_key(self, api: WatiAPI) -> None:
        with patch("requests.get", return_value=_ok({"data": []})):
            msgs = api.get_messages("111")
        assert msgs == []


class TestGetMessagesInDateRange:
    def test_filters_messages_within_range(self, api: WatiAPI) -> None:
        contacts_payload = {
            "contact_list": [
                {"phone": "111", "name": "Alice", "id": "a1", "wa_id": "111"}
            ]
        }
        messages_payload = {
            "message_list": [
                {"id": "m1", "text": "in range",  "created": "2025-05-01T10:00:00", "owner": False},
                {"id": "m2", "text": "too early", "created": "2025-04-01T10:00:00", "owner": True},
                {"id": "m3", "text": "too late",  "created": "2026-05-01T10:00:00", "owner": False},
            ]
        }
        from datetime import datetime
        start = datetime(2025, 4, 25)
        end   = datetime(2026, 4, 27, 23, 59, 59)

        with patch("requests.get", side_effect=[_ok(contacts_payload), _ok(messages_payload)]):
            results = api.get_messages_in_date_range(start, end)

        assert len(results) == 1
        assert results[0]["text"] == "in range"
        assert results[0]["contact_name"] == "Alice"

    def test_returns_total_count_via_whatsapp_module(self) -> None:
        from whatsapp_mcp.whatsapp import get_messages_in_date_range

        contacts_payload = {
            "contact_list": [
                {"phone": "222", "name": "Bob", "id": "b2", "wa_id": "222"}
            ]
        }
        messages_payload = {
            "message_list": [
                {"id": "x1", "text": "hello", "created": "2025-06-15T09:00:00", "owner": False},
                {"id": "x2", "text": "hi",    "created": "2025-07-20T12:00:00", "owner": True},
            ]
        }
        with patch("requests.get", side_effect=[_ok(contacts_payload), _ok(messages_payload)]):
            result = get_messages_in_date_range("2025-04-25", "2026-04-27")

        assert result["total_count"] == 2
        assert len(result["messages"]) == 2

    def test_empty_when_no_contacts(self, api: WatiAPI) -> None:
        from datetime import datetime
        with patch("requests.get", return_value=_ok({"contact_list": []})):
            results = api.get_messages_in_date_range(datetime(2025, 4, 25), datetime(2026, 4, 27))
        assert results == []


class TestSendMessage:
    def test_success_response(self, api: WatiAPI) -> None:
        payload = {"message": {"id": "abc123"}}
        with patch("requests.post", return_value=_ok(payload)):
            success, msg = api.send_message("111", "hi")

        assert success is True
        assert "abc123" in msg

    def test_error_in_response(self, api: WatiAPI) -> None:
        with patch("requests.post", return_value=_ok({"error": "rate limit"})):
            success, msg = api.send_message("111", "hi")

        assert success is False
        assert "rate limit" in msg


class TestSendAudio:
    def test_converts_and_sends(self, api: WatiAPI) -> None:
        fake_ogg = "/tmp/fake_test.ogg"
        with (
            patch("whatsapp_mcp.wati_api.WatiAPI.send_file", return_value=(True, "Message sent (id: x)")),
            patch("whatsapp_mcp.audio.convert_to_opus_ogg_temp", return_value=fake_ogg),
            patch("os.path.exists", return_value=False),
        ):
            success, msg = api.send_audio("111", "/some/audio.mp3")

        assert success is True

    def test_returns_error_on_conversion_failure(self, api: WatiAPI) -> None:
        with patch("whatsapp_mcp.audio.convert_to_opus_ogg_temp", side_effect=RuntimeError("no ffmpeg")):
            success, msg = api.send_audio("111", "/some/audio.mp3")

        assert success is False
        assert "no ffmpeg" in msg


# ─── Templates ─────────────────────────────────────────────────────


class TestListTemplates:
    def test_returns_templates(self, api: WatiAPI) -> None:
        payload = {"message_templates": [{"id": "t1", "name": "hello_world"}]}
        with patch("requests.get", return_value=_ok(payload)):
            templates = api.list_templates()

        assert len(templates) == 1
        assert templates[0]["name"] == "hello_world"

    def test_falls_back_to_templates_key(self, api: WatiAPI) -> None:
        payload = {"templates": [{"id": "t2", "name": "promo"}]}
        with patch("requests.get", return_value=_ok(payload)):
            templates = api.list_templates()
        assert templates[0]["name"] == "promo"


class TestSendTemplate:
    def test_success(self, api: WatiAPI) -> None:
        payload = {"success": True, "broadcast_id": "bc42"}
        with patch("requests.post", return_value=_ok(payload)):
            success, msg = api.send_template("hello", "batch1", [{"phone_number": "111"}])

        assert success is True
        assert "bc42" in msg

    def test_failure(self, api: WatiAPI) -> None:
        payload = {"success": False, "error": "template not approved"}
        with patch("requests.post", return_value=_ok(payload)):
            success, msg = api.send_template("bad_tmpl", "batch1", [{"phone_number": "111"}])

        assert success is False


# ─── Campaigns ─────────────────────────────────────────────────────


class TestListCampaigns:
    def test_returns_campaigns(self, api: WatiAPI) -> None:
        payload = {"broadcasts": [{"id": "bc1", "name": "promo"}]}
        with patch("requests.get", return_value=_ok(payload)):
            campaigns = api.list_campaigns()

        assert len(campaigns) == 1
        assert campaigns[0]["id"] == "bc1"

    def test_empty_list(self, api: WatiAPI) -> None:
        with patch("requests.get", return_value=_ok({"broadcasts": []})):
            campaigns = api.list_campaigns()
        assert campaigns == []


# ─── Channels ──────────────────────────────────────────────────────


class TestListChannels:
    def test_returns_channels(self, api: WatiAPI) -> None:
        payload = {"channels": [{"name": "Main", "channel": "+1234"}]}
        with patch("requests.get", return_value=_ok(payload)):
            channels = api.list_channels()

        assert len(channels) == 1
        assert channels[0]["name"] == "Main"


# ─── Conversation management ───────────────────────────────────────


class TestAssignOperator:
    def test_success(self, api: WatiAPI) -> None:
        with patch("requests.put", return_value=_ok({"result": True})):
            assert api.assign_operator("111", "agent@co.com") is True

    def test_failure(self, api: WatiAPI) -> None:
        with patch("requests.put", return_value=_ok({"result": False})):
            assert api.assign_operator("111") is False


class TestUpdateConversationStatus:
    @pytest.mark.parametrize("status", ["open", "solved", "pending", "block"])
    def test_valid_statuses(self, api: WatiAPI, status: str) -> None:
        with patch("requests.put", return_value=_ok({"result": True})):
            assert api.update_conversation_status("111", status) is True


# ─── Webhook ───────────────────────────────────────────────────────


class TestWebhook:
    def setup_method(self) -> None:
        from whatsapp_mcp.webhook import _events, _lock
        with _lock:
            _events.clear()

    def test_stores_and_retrieves_event(self) -> None:
        from whatsapp_mcp.webhook import _events, _lock, get_events

        event = {"type": "message", "phone": "111", "text": "hello"}
        with _lock:
            _events.append(event)

        result = get_events(10)
        assert len(result) == 1
        assert result[0]["text"] == "hello"

    def test_get_events_returns_newest_first(self) -> None:
        from whatsapp_mcp.webhook import _events, _lock, get_events

        with _lock:
            _events.extend([{"seq": 1}, {"seq": 2}, {"seq": 3}])

        result = get_events(10)
        assert result[0]["seq"] == 3
        assert result[-1]["seq"] == 1

    def test_clear_events(self) -> None:
        from whatsapp_mcp.webhook import _events, _lock, clear_events, get_events

        with _lock:
            _events.extend([{"a": 1}, {"b": 2}])

        count = clear_events()
        assert count >= 2
        assert get_events() == []

    def test_http_post_stores_event(self) -> None:
        import urllib.request
        from whatsapp_mcp.webhook import start_webhook_server, clear_events, get_events

        server = start_webhook_server(port=18765)
        try:
            body = json.dumps({"type": "incoming", "text": "hi"}).encode()
            req = urllib.request.Request(
                "http://localhost:18765/webhook",
                data=body,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req) as resp:
                assert resp.status == 200

            events = get_events(5)
            assert any(e.get("text") == "hi" for e in events)
        finally:
            server.shutdown()

    def test_http_get_health(self) -> None:
        import urllib.request
        from whatsapp_mcp.webhook import start_webhook_server

        server = start_webhook_server(port=18766)
        try:
            with urllib.request.urlopen("http://localhost:18766/health") as resp:
                data = json.loads(resp.read())
            assert data["status"] == "ok"
        finally:
            server.shutdown()

    def test_http_post_bad_json_returns_400(self) -> None:
        import urllib.error
        import urllib.request
        from whatsapp_mcp.webhook import start_webhook_server

        server = start_webhook_server(port=18767)
        try:
            req = urllib.request.Request(
                "http://localhost:18767/webhook",
                data=b"not json",
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with pytest.raises(urllib.error.HTTPError) as exc_info:
                urllib.request.urlopen(req)
            assert exc_info.value.code == 400
        finally:
            server.shutdown()
