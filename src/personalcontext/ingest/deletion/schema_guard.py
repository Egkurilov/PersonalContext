"""Known tables whose deletion lifecycle is understood in revisions 0018 through 0020."""

import sqlite3

SUPPORTED_TABLES = frozenset({
    "alembic_version", "app_metadata", "auth_attempts", "auth_rate_clocks", "bootstrap_codes",
    "capture_policy", "capture_policy_grants", "capture_policy_sources", "devices", "events",
    "extension_devices", "extension_pairings", "jobs", "mcp_credentials", "owner_credentials",
    "owner_sessions", "pairing_codes", "privacy_filter_rules", "private_network_candidate",
    "security_audit", "sources",
})


def supported_tables(connection: sqlite3.Connection) -> bool:
    return {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")} == SUPPORTED_TABLES
