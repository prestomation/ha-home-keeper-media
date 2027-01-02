"""The scans in a full Home Assistant with no AI: the photo and the item."""

from __future__ import annotations

import base64

import requests
from ha_client import HA_URL, MEDIA_ENTRY, Client

SCAN, PHOTO = "5" * 32, "6" * 32
ADDRESS = f"{HA_URL}/api/home_keeper_media/scan_photos/{PHOTO}.jpg"
#: 1 grey pixel.
JPEG = base64.b64decode(
    "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0aHBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/wAALCAABAAEBAREA/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/9oACAEBAAA/AMOv/9k="
)


def test_scan_a_cover(ha: Client) -> None:
    assert ha.media("list_scans")["reader"]["ai"] is False
    reply = ha.http.post(f"{ADDRESS}?side=cover", data=JPEG, timeout=30)
    assert reply.json() == {"file": f"{PHOTO}.jpg"}
    data = {"file": f"{PHOTO}.jpg", "text": "DUSK", "titles": ["DUSK"]}
    scan = ha.media("add_scan", scan_id=SCAN, **data)["scan"]
    assert (scan["state"], scan["fields"]["title"]) == ("ready", "Dusk")

    # The scan and its photo are still there after a reload.
    ha.post(f"/api/config/config_entries/entry/{MEDIA_ENTRY}/reload", {})
    item = ha.media("confirm_scan", scan_id=SCAN)["item"]
    assert (item["title"], item["read"]["by"]) == ("Dusk", "phone")
    photo = ha.http.get(ADDRESS, timeout=30)
    assert (photo.status_code, photo.headers["Content-Type"]) == (200, "image/jpeg")
    assert requests.get(ADDRESS, timeout=30).status_code == 401

    # Delete the item, and its photo goes too.
    ha.media("delete_item", item_id=item["id"])
    ha.wait_for(lambda: ha.http.get(ADDRESS, timeout=30).status_code == 404)
