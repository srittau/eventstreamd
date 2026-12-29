import asyncio
import datetime
import logging
from asyncio import FIRST_COMPLETED, StreamReader, StreamWriter
from collections import defaultdict
from collections.abc import Iterable

from jsonget import JsonValue

from evtstrd.config import Config
from evtstrd.filters import EventFilter, Filter
from evtstrd.listener import Listener
from evtstrd.stats import ServerStats


class Dispatcher:
    def __init__(self, config: Config, stats: ServerStats) -> None:
        self._config = config
        self._stats = stats
        self._listeners: dict[str, list[Listener]] = defaultdict(list)

    @property
    def all_listeners(self) -> list[Listener]:
        all_listeners = []
        for key in self._listeners:
            all_listeners.extend(self._listeners[key])
        return all_listeners

    async def handle_listener(
        self,
        reader: StreamReader,
        writer: StreamWriter,
        referer: str | None,
        subsystem: str,
        filters: Iterable[Filter],
        *,
        expire: datetime.datetime | None = None,
        event_filter: EventFilter | None = None,
    ) -> None:
        listener = self._setup_listener(
            reader, writer, referer, subsystem, filters, event_filter
        )
        await self._run_listener(listener, expire)

    def _setup_listener(
        self,
        reader: StreamReader,
        writer: StreamWriter,
        referer: str | None,
        subsystem: str,
        filters: Iterable[Filter],
        event_filter: EventFilter | None,
    ) -> Listener:
        listener = Listener(self._config, reader, writer, subsystem, filters)
        listener.referer = referer
        listener.event_filter = event_filter
        listener.on_close = self._remove_listener
        self._listeners[subsystem].append(listener)
        self._stats.total_connections += 1
        self._log_listener_added(listener)
        return listener

    def _log_listener_added(self, listener: Listener) -> None:
        msg = (
            f"client {listener} subscribed to subsystem '{listener.subsystem}'"
        )
        if listener.filters:
            filter_str = ", ".join(str(f) for f in listener.filters)
            msg += f" with filters {filter_str}"
        logging.info(msg)

    def _remove_listener(self, listener: Listener) -> None:
        self._listeners[listener.subsystem].remove(listener)
        logging.info(
            f"client {listener} disconnected from subsystem "
            f"'{listener.subsystem}'"
        )

    async def _run_listener(
        self, listener: Listener, expire: datetime.datetime | None
    ) -> None:
        futures = [asyncio.ensure_future(listener.ping_loop())]
        if expire:
            futures.append(asyncio.ensure_future(listener.logout_at(expire)))
        await asyncio.wait(futures, return_when=FIRST_COMPLETED)
        for f in futures:
            f.cancel()

        listener.disconnect()

    def notify(
        self, subsystem: str, event_type: str, data: JsonValue, id: str
    ) -> None:
        # Copy the list of listeners, because it can be modified during the
        # iteration.
        listeners = self._listeners[subsystem][:]
        for listener in listeners:
            listener.notify(event_type, data, id)
        logging.info(
            f"notified {len(listeners)} listeners about '{event_type}' event "
            f"in subsystem '{subsystem}'"
        )

    def disconnect_all(self) -> None:
        for listener in self.all_listeners:
            listener.disconnect()
