"""Check two synthetic device credentials against the running frozen app."""

import json
from urllib.error import HTTPError
from urllib.request import Request


def _expect_unauthorized(operation):
    try:
        with operation():
            pass
    except HTTPError as error:
        assert error.code == 401
    else:
        raise AssertionError("Cross-device or revoked credential was accepted")


def check_devices(post, opener, base, csrf, canaries):
    devices = []
    for _ in range(2):
        with post("/api/v1/devices/pairing-codes", {"scopes": "heartbeat,config"}, csrf) as response:
            code = json.load(response)["code"]
            canaries.append(code)
        with post("/api/v1/devices/enroll", {"code": code}) as response:
            devices.append(json.load(response))
            canaries.append(devices[-1]["token"])
    first, second = devices
    heartbeat = "/api/v1/device/heartbeat"
    with post(heartbeat, {"device_id": first["device_id"]}, bearer=first["token"]) as response:
        assert response.status == 204
    _expect_unauthorized(lambda: post(heartbeat, {"device_id": second["device_id"]}, bearer=first["token"]))
    with post(heartbeat, {"device_id": second["device_id"]}, bearer=second["token"]) as response:
        assert response.status == 204
    def config(device, device_id):
        headers = {"Authorization": "Bearer " + device["token"], "X-Device-Id": device_id}
        return opener.open(Request(base + "/api/v1/device/config", headers=headers), timeout=5)
    _expect_unauthorized(lambda: config(first, second["device_id"]))
    with config(second, second["device_id"]) as response:
        assert json.load(response)["collection_enabled"] is False
    with post("/api/v1/devices/" + first["device_id"] + "/revoke", {}, csrf) as response:
        assert response.status == 204
    _expect_unauthorized(lambda: post(heartbeat, {"device_id": first["device_id"]}, bearer=first["token"]))
    with post(heartbeat, {"device_id": second["device_id"]}, bearer=second["token"]) as response:
        assert response.status == 204
    return first
