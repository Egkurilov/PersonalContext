"""Create an unpaused synthetic policy without any source grants."""


def allow_empty_policy(test):
    policy = {"version": 1, "paused": False, "ttl": 600, "allowed": [], "denied": [], "grants": []}
    response = test.client.patch("/api/v1/privacy/policy", json=policy, headers=test.owner_headers)
    test.assertEqual(response.status_code, 200)
