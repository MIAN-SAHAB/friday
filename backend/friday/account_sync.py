"""Keep the PC's environments in step with the Friday account.

Synced: environment names (create / rename / delete in the app or on the website). Not synced:
trusted folders and chats, which stay on each PC. The built-in default environment ("General")
is local only.

At start-up the account wins (it may have changed on the website); changes made in the app are
pushed right away.
"""

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from friday.account import AccountService
    from friday.memory.store import MemoryStore
    from friday.workspace import WorkspaceService

log = logging.getLogger(__name__)


async def sync_environments(ws: WorkspaceService, account: AccountService,
                            memory: MemoryStore) -> dict[str, int]:
    cloud = {e["id"]: e["name"] for e in account.state.environments}
    stats = {"pulled": 0, "pushed": 0, "renamed": 0, "removed": 0, "linked": 0}
    local = [e for e in ws.rows() if e.id != ws.default_id]
    linked = {e.cloud_id for e in local if e.cloud_id}

    for env in local:
        if env.cloud_id and env.cloud_id in cloud:
            if cloud[env.cloud_id] != env.name:       # renamed on the website
                try:
                    ws.rename(env.id, cloud[env.cloud_id])
                    stats["renamed"] += 1
                except Exception as exc:  # noqa: BLE001 - e.g. a local name clash
                    log.warning("Environment rename from account skipped: %s", exc)
        elif env.cloud_id:                            # deleted on the website
            await memory.move_chats(env.id, ws.default_id)
            ws.delete(env.id)
            stats["removed"] += 1
        else:                                         # local only so far
            match = next((cid for cid, n in cloud.items()
                          if n.lower() == env.name.lower() and cid not in linked), None)
            if match:
                ws.link(env.id, match)
                linked.add(match)
                stats["linked"] += 1
            elif cid := await asyncio.to_thread(account.push_create, env.name):
                ws.link(env.id, cid)
                linked.add(cid)
                stats["pushed"] += 1

    for cid, name in cloud.items():                   # created on the website / another PC
        if cid not in linked:
            ws.add_synced(name, cid)
            stats["pulled"] += 1
    if any(stats.values()):
        log.info("Environments synced with the account: %s", stats)
    return stats
