"""Staff credentials for the local scripts (standard library only).

Order lists, status changes, menu edits and device management need a signed-in staff member. Scripts use, in
order: STAFF_TOKEN (an administrator bearer token configured on the server), or DINEFLOW_STAFF_USER /
DINEFLOW_STAFF_PASSWORD, or the local demo administrator that docker-compose.demo.yml creates. No password is
stored anywhere by this module.
"""
import json
import os
from urllib.request import Request, urlopen

_cache = {}


def headers(base):
    """Authorization headers for ``base`` (e.g. http://localhost:3000)."""
    if os.environ.get("STAFF_TOKEN"):
        return {"Authorization": "Bearer " + os.environ["STAFF_TOKEN"]}
    if base not in _cache:
        body = json.dumps({"username": os.environ.get("DINEFLOW_STAFF_USER", "demo-admin"),
                           "password": os.environ.get("DINEFLOW_STAFF_PASSWORD", "demo-admin-pass"),
                           "issue_token": True}).encode()
        request = Request(base.rstrip("/") + "/api/v1/staff/login", body, {"Content-Type": "application/json"})
        with urlopen(request, timeout=10) as response:
            _cache[base] = json.load(response)["token"]
    return {"Authorization": "Bearer " + _cache[base]}
