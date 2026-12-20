"""Validated configuration of angel-service (specification-service.md §4)."""

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class ServerConfig:
    """Section [server]: sockets and state directory."""

    agent_socket: Path
    agent_socket_group: str
    human_socket: Path
    human_socket_group: str
    state_dir: Path


@dataclass(frozen=True)
class ApprovalConfig:
    """Section [approval]: WebAuthn relying party and durations."""

    origin: str
    rp_id: str
    rp_name: str
    request_ttl_seconds: int
    challenge_ttl_seconds: int
    session_ttl_seconds: int
    max_pending_per_agent: int
    prepare_timeout_seconds: int
    enrollment_enabled: bool


@dataclass(frozen=True)
class Credential:
    """One FIDO2 public key of a user, from [[users.credentials]] (R-CFG-4)."""

    label: str
    credential_id: bytes
    public_key: bytes


@dataclass(frozen=True)
class User:
    """One human who can sign, from [[users]]."""

    name: str
    user_handle: bytes
    credentials: tuple[Credential, ...]


@dataclass(frozen=True)
class Agent:
    """One AI agent, from [[agents]]."""

    name: str
    branch_prefix: str


@dataclass(frozen=True)
class SemaphoreConfig:
    """Section [semaphore].

    The token stays in its file, never in memory here.
    """

    url: str
    project_id: int
    token_file: Path
    timeout_seconds: int
    poll_interval_seconds: int
    max_follow_seconds: int
    code_repository: str
    code_repository_id: int
    denied_templates: tuple[str, ...]


@dataclass(frozen=True)
class SvnConfig:
    """Section [svn]."""

    binary: Path
    ssh_command: str
    timeout_seconds: int
    max_diff_bytes: int
    max_changed_files: int


@dataclass(frozen=True)
class Repository:
    """One Subversion repository, from [[repositories]]."""

    name: str
    url: str
    trunk: str


@dataclass(frozen=True)
class Config:
    """Whole configuration, valid once built by load_config()."""

    server: ServerConfig
    approval: ApprovalConfig
    users: tuple[User, ...]
    agents: tuple[Agent, ...]
    semaphore: SemaphoreConfig
    svn: SvnConfig
    repositories: tuple[Repository, ...]
