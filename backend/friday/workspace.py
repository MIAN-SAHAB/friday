"""Environments: named workspaces, each with its own trusted folders/files and its own chats.

File tools only touch paths trusted in the *active* environment (plus `tools.files.roots`, empty by
default). A path is trusted when you add it in the HUD (+ → Add folder / Add files) or approve
Friday's "Trust Friday to work in …?" request. Some places can never be trusted: drive roots,
Windows and Program Files, credential stores (AppData, .ssh, ...) and Friday's own data.
"""

from __future__ import annotations

import logging
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import Engine
from sqlmodel import Field, Session, SQLModel, col, select

from friday.config import HOME_ROOT
from friday.events import EventBus

log = logging.getLogger(__name__)

DEFAULT_NAME = "General"
# Path segments that hold credentials/browser data; never trustable, even explicitly.
NEVER_PARTS = {"appdata", ".ssh", ".gnupg", ".aws", ".azure", ".kube", ".docker", "$recycle.bin",
               "system volume information"}


def _now() -> datetime:
    return datetime.now(UTC)


class Environment(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    name: str = Field(index=True)
    created_at: datetime = Field(default_factory=_now)
    last_used_at: datetime = Field(default_factory=_now)
    cloud_id: str | None = None   # the same environment on the user's Friday account


class TrustedPath(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    environment_id: int = Field(index=True)
    path: str
    kind: str = "folder"  # folder | file
    created_at: datetime = Field(default_factory=_now)


class TrustError(ValueError):
    pass


def _system_dirs() -> list[Path]:
    out = []
    for var in ("SystemRoot", "ProgramFiles", "ProgramFiles(x86)", "ProgramData", "ProgramW6432"):
        if v := os.environ.get(var):
            out.append(Path(v).resolve())
    return out


def trust_problem(p: Path) -> str | None:
    """Why this path can't be trusted, or None."""
    if p.parent == p:
        return f"{p} is a whole drive; pick a folder inside it."
    if p == Path.home().resolve():
        return "That's your whole user folder; pick a specific folder inside it (e.g. Documents\\Work)."
    if any(part.lower() in NEVER_PARTS for part in p.parts):
        return f"{p} can hold passwords or keys, so Friday never works there."
    for d in _system_dirs():
        if p == d or p.is_relative_to(d):
            return f"{p} is a Windows system folder."
    for d in (HOME_ROOT / "secrets", HOME_ROOT / "data", HOME_ROOT / ".env"):
        d = d.resolve()
        if p == d or p.is_relative_to(d):
            return "That's Friday's private data."
    return None


class WorkspaceService:
    def __init__(self, engine: Engine, bus: EventBus | None = None,
                 extra_roots: list[str] | None = None) -> None:
        self.engine = engine
        self.bus = bus
        self.extra_roots = [Path(os.path.expanduser(r)).resolve() for r in (extra_roots or [])]
        SQLModel.metadata.create_all(engine, tables=[Environment.__table__, TrustedPath.__table__])
        from sqlalchemy import text
        with engine.begin() as conn:  # additive migration (create_all never alters tables)
            cols = {r[1] for r in conn.execute(text("PRAGMA table_info(environment)"))}
            if "cloud_id" not in cols:
                conn.execute(text("ALTER TABLE environment ADD COLUMN cloud_id VARCHAR"))
        with self._s() as s:
            if s.exec(select(Environment)).first() is None:
                s.add(Environment(name=DEFAULT_NAME))
                s.commit()
            self.default_id = s.exec(select(Environment.id).order_by(col(Environment.id))).first()
            self.active_id = s.exec(select(Environment.id)
                                    .order_by(col(Environment.last_used_at).desc())).first()
        self._paths: list[TrustedPath] = []
        self._reload()

    def _s(self) -> Session:
        return Session(self.engine, expire_on_commit=False)

    def _reload(self) -> None:
        with self._s() as s:
            self._paths = list(s.exec(select(TrustedPath)
                                      .where(TrustedPath.environment_id == self.active_id)
                                      .order_by(col(TrustedPath.id))))

    def _changed(self) -> None:
        self._reload()
        if self.bus:
            self.bus.publish("workspace", active=self.active_summary())

    # ------------------------------------------------------------------ queries
    def roots(self) -> list[Path]:
        """Trusted folders and files of the active environment (+ config roots)."""
        return self.extra_roots + [Path(p.path) for p in self._paths]

    def get(self, env_id: int) -> Environment | None:
        with self._s() as s:
            return s.get(Environment, env_id)

    def rows(self) -> list[Environment]:
        with self._s() as s:
            return list(s.exec(select(Environment).order_by(col(Environment.id))))

    def link(self, env_id: int, cloud_id: str | None) -> None:
        """Remember which account environment this local one is."""
        with self._s() as s:
            env = s.get(Environment, env_id)
            if env is not None:
                env.cloud_id = cloud_id
                s.add(env)
                s.commit()

    def add_synced(self, name: str, cloud_id: str) -> Environment:
        """An environment that exists on the account but not yet on this PC."""
        with self._s() as s:
            taken = {e.name.lower() for e in s.exec(select(Environment))}
            final = name if name.lower() not in taken else f"{name} ({cloud_id[:4]})"
            env = Environment(name=final, cloud_id=cloud_id)
            s.add(env)
            s.commit()
            s.refresh(env)
        if self.bus:
            self.bus.publish("workspace", active=self.active_summary())
        return env

    def active(self) -> Environment:
        env = self.get(self.active_id)
        assert env is not None
        return env

    def _paths_of(self, s: Session, env_id: int) -> list[TrustedPath]:
        return list(s.exec(select(TrustedPath).where(TrustedPath.environment_id == env_id)
                           .order_by(col(TrustedPath.id))))

    def _env_json(self, s: Session, e: Environment) -> dict[str, Any]:
        return {"id": e.id, "name": e.name, "default": e.id == self.default_id,
                "paths": [{"id": p.id, "path": p.path, "kind": p.kind,
                           "exists": Path(p.path).exists()} for p in self._paths_of(s, e.id)]}

    def list(self) -> list[dict[str, Any]]:
        with self._s() as s:
            envs = s.exec(select(Environment).order_by(col(Environment.id))).all()
            return [self._env_json(s, e) for e in envs]

    def active_summary(self) -> dict[str, Any]:
        with self._s() as s:
            return self._env_json(s, self.active())

    def prompt_note(self) -> str:
        """One line for the model's per-turn context."""
        env = self.active()
        folders = [p.path for p in self._paths if p.kind == "folder"]
        files = [p.path for p in self._paths if p.kind == "file"]
        if not folders and not files:
            return (f"Environment \"{env.name}\": no folders trusted yet. File tools will ask the "
                    "user to trust a folder the first time you use one.")
        parts = [f"Environment \"{env.name}\"."]
        parts.append("Questions about what is in these folders (what an app does, its tech stack, "
                     "its code) must be answered from the files: call file_overview on the folder "
                     "first, then file_read specific files. Never guess or answer from memory.")
        if folders:
            parts.append("Trusted folders (use these full paths): " + "; ".join(folders[:8]))
        if files:
            parts.append("Trusted files: " + "; ".join(files[:8]))
        return " ".join(parts)

    def terms(self) -> list[str]:
        """Lower-case names that refer to this environment's project(s)."""
        out = [self.active().name]
        out += [Path(p.path).stem if p.kind == "file" else Path(p.path).name for p in self._paths]
        return [" ".join(t.lower().replace("-", " ").replace("_", " ").split()) for t in out
                if t and t.lower() != DEFAULT_NAME.lower()]

    # ------------------------------------------------------------------ environments
    def _unique_name(self, s: Session, name: str, exclude: int | None = None) -> str:
        name = " ".join(name.split())[:60]
        if not name:
            raise TrustError("Give the environment a name.")
        taken = {e.name.lower() for e in s.exec(select(Environment)) if e.id != exclude}
        if name.lower() in taken:
            raise TrustError(f"An environment called \"{name}\" already exists.")
        return name

    def create(self, name: str) -> Environment:
        with self._s() as s:
            env = Environment(name=self._unique_name(s, name))
            s.add(env)
            s.commit()
            s.refresh(env)
        return env

    def rename(self, env_id: int, name: str) -> Environment:
        with self._s() as s:
            env = s.get(Environment, env_id)
            if env is None:
                raise KeyError(env_id)
            env.name = self._unique_name(s, name, exclude=env_id)
            s.add(env)
            s.commit()
        self._changed()
        return env

    def activate(self, env_id: int) -> Environment:
        with self._s() as s:
            env = s.get(Environment, env_id)
            if env is None:
                raise KeyError(env_id)
            env.last_used_at = _now()
            s.add(env)
            s.commit()
        self.active_id = env_id
        self._changed()
        return env

    def delete(self, env_id: int) -> None:
        """Removes the environment and its trust list (files themselves are untouched)."""
        if env_id == self.default_id:
            raise TrustError(f"\"{DEFAULT_NAME}\" can't be deleted (rename it instead).")
        with self._s() as s:
            env = s.get(Environment, env_id)
            if env is None:
                raise KeyError(env_id)
            for p in self._paths_of(s, env_id):
                s.delete(p)
            s.delete(env)
            s.commit()
        if self.active_id == env_id:
            self.activate(self.default_id)
        else:
            self._changed()

    # ------------------------------------------------------------------ trust
    def trust(self, path: str | Path, env_id: int | None = None) -> TrustedPath:
        env_id = env_id or self.active_id
        p = Path(os.path.expanduser(str(path).strip().strip('"'))).resolve()
        if problem := trust_problem(p):
            raise TrustError(problem)
        kind = "file" if p.is_file() else "folder"
        with self._s() as s:
            if s.get(Environment, env_id) is None:
                raise KeyError(env_id)
            existing = self._paths_of(s, env_id)
            for t in existing:  # already covered by a trusted folder (or the same file)
                tp = Path(t.path)
                if tp == p or (t.kind == "folder" and p.is_relative_to(tp)):
                    return t
            if kind == "folder":  # a new parent folder replaces the entries it now covers
                for t in existing:
                    if Path(t.path).is_relative_to(p):
                        s.delete(t)
            row = TrustedPath(environment_id=env_id, path=str(p), kind=kind)
            s.add(row)
            s.commit()
            s.refresh(row)
        log.info("Trusted %s %s in environment %s", kind, p, env_id)
        if env_id == self.active_id:
            self._changed()
        return row

    def untrust(self, path_id: int) -> bool:
        with self._s() as s:
            row = s.get(TrustedPath, path_id)
            if row is None:
                return False
            env_id = row.environment_id
            s.delete(row)
            s.commit()
        if env_id == self.active_id:
            self._changed()
        return True
