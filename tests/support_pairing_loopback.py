"""Synthetic loopback HTTP helpers; never emit response credentials."""

import http.client
import json

HOST = "127.0.0.1:17890"
ORIGIN = "http://" + HOST


def post(port, path, data, headers=None):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=15)
    try:
        request_headers = {"Host": HOST, "Content-Type": "application/json", **(headers or {})}
        connection.request("POST", path, body=json.dumps(data), headers=request_headers)
        response = connection.getresponse()
        body = response.read()
        return response.status, response.getheader("Set-Cookie"), json.loads(body) if body else None
    finally:
        connection.close()


def config(port, device, device_id):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=15)
    try:
        connection.request("GET", "/api/v1/device/config", headers={"Host": HOST,
            "Authorization": "Bearer " + device["token"], "X-Device-Id": device_id})
        response = connection.getresponse()
        return response.status, json.loads(response.read())
    finally:
        connection.close()
