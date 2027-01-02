"""A client for a Home Assistant in a container: onboarding, REST and websocket."""

from __future__ import annotations

import json
import os
import time
from typing import Any

import requests
from websockets.sync.client import connect

HA_URL = f"http://localhost:{os.environ.get('HA_PORT', '8123')}"
MEDIA_ENTRY = "home_keeper_media_test_entry"
HOME_KEEPER_ENTRY = "home_keeper_test_entry"
DOMAIN = "home_keeper_media"


def _token() -> str:
    """Make the first user, or log in when there is one."""
    client = {"client_id": f"{HA_URL}/"}
    user = {"username": "test", "password": "testtest1"}
    reply = requests.post(
        f"{HA_URL}/api/onboarding/users",
        json={**client, **user, "name": "Test", "language": "en"},
        timeout=30,
    )
    if reply.status_code == 200:
        code = reply.json()["auth_code"]
    else:
        flow = requests.post(
            f"{HA_URL}/auth/login_flow",
            json={
                **client,
                "handler": ["homeassistant", None],
                "redirect_uri": f"{HA_URL}/",
            },
            timeout=30,
        ).json()["flow_id"]
        code = requests.post(
            f"{HA_URL}/auth/login_flow/{flow}", json={**client, **user}, timeout=30
        ).json()["result"]
    token = requests.post(
        f"{HA_URL}/auth/token",
        data={**client, "grant_type": "authorization_code", "code": code},
        timeout=30,
    )
    token.raise_for_status()
    return str(token.json()["access_token"])


class Client:
    """An admin user of the Home Assistant under test."""

    def __init__(self) -> None:
        self.token = _token()
        self.http = requests.Session()
        self.http.headers["Authorization"] = f"Bearer {self.token}"
        self.wait_for(
            lambda: self.get("/api/config").json()["state"] == "RUNNING", timeout=180
        )

    def get(self, path: str) -> requests.Response:
        return self.http.get(f"{HA_URL}{path}", timeout=30)

    def post(self, path: str, data: dict[str, Any]) -> requests.Response:
        return self.http.post(f"{HA_URL}{path}", json=data, timeout=60)

    def upload(self, path: str, data: bytes) -> requests.Response:
        """Send a file as the body of a request."""
        return self.http.post(f"{HA_URL}{path}", data=data, timeout=60)

    def configure(self, *steps: dict[str, Any]) -> dict[str, Any]:
        """Reconfigure this integration, with the input of each step."""
        path = "/api/config/config_entries/flow"
        flow = self.post(path, {"handler": DOMAIN, "entry_id": MEDIA_ENTRY}).json()
        for step in steps:
            flow = self.post(f"{path}/{flow['flow_id']}", step).json()
        return dict(flow)

    def ws(self, command: str, **data: Any) -> Any:
        """Send 1 websocket command and return its result."""
        url = f"{HA_URL.replace('http', 'ws', 1)}/api/websocket"
        with connect(url, open_timeout=30) as sock:
            sock.recv(timeout=30)
            sock.send(json.dumps({"type": "auth", "access_token": self.token}))
            sock.recv(timeout=30)
            sock.send(json.dumps({"id": 1, "type": command, **data}))
            while True:
                reply = json.loads(sock.recv(timeout=60))
                if reply.get("id") == 1 and reply.get("type") == "result":
                    assert reply["success"], reply
                    return reply["result"]

    def call(self, domain: str, service: str, **data: Any) -> Any:
        """Call a service and return its reply."""
        path = f"/api/services/{domain}/{service}?return_response"
        reply = self.post(path, data)
        if reply.status_code == 400 and "return_response" in reply.text:
            reply = self.post(path.partition("?")[0], data)
            reply.raise_for_status()
            return None
        assert reply.status_code == 200, f"{domain}.{service}: {reply.text}"
        return reply.json()["service_response"]

    def media(self, service: str, **data: Any) -> Any:
        """Call a service of this integration."""
        return self.call(DOMAIN, service, **data)

    def state(self, entity_id: str) -> dict[str, Any]:
        """The state of an entity."""
        reply = self.get(f"/api/states/{entity_id}")
        reply.raise_for_status()
        return dict(reply.json())

    def entity_id(self, unique_id: str) -> str:
        """The entity of this integration with a unique id that ends so."""
        (found,) = [
            row["entity_id"]
            for row in self.ws("config/entity_registry/list")
            if row["platform"] == DOMAIN and row["unique_id"].endswith(unique_id)
        ]
        return str(found)

    def entries(self) -> dict[str, dict[str, Any]]:
        """The config entries by id."""
        reply = self.get("/api/config/config_entries/entry")
        reply.raise_for_status()
        return {entry["entry_id"]: entry for entry in reply.json()}

    def issues(self) -> set[str]:
        """The repair issues of this integration."""
        found = self.ws("repairs/list_issues")["issues"]
        return {issue["issue_id"] for issue in found if issue["domain"] == DOMAIN}

    @staticmethod
    def wait_for(check: Any, timeout: float = 30) -> None:
        """Wait until *check* is true."""
        deadline = time.monotonic() + timeout
        while not check():
            assert time.monotonic() < deadline, f"not true after {timeout} s"
            time.sleep(0.5)
