"""What the routes of agent.sock share."""

import dataclasses
import datetime
from collections.abc import Callable

from angel_service.agent.health import Probe
from angel_service.agent.preparation import Preparations
from angel_service.config import Config
from angel_service.run.execute import Runs
from angel_service.storage.requests import RequestStore
from angel_service.storage.worker import Worker

DEPOSIT_WAIT = 45.0
POLL_INTERVAL = 0.5


@dataclasses.dataclass(frozen=True)
class AgentSide:
    """The configuration, the database and the background work."""

    config: Config
    worker: Worker
    store: RequestStore
    preparations: Preparations
    runs: Runs
    probes: dict[str, Probe]
    clock: Callable[[], datetime.datetime]
    deposit_wait: float = DEPOSIT_WAIT
    poll_interval: float = POLL_INTERVAL
