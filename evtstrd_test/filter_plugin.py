import asyncio
import sys
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock, call, patch
from urllib.parse import urlparse

from evtstrd.config import Config
from evtstrd.dispatcher import Dispatcher
from evtstrd.events import JSONEvent
from evtstrd.exc import PluginError
from evtstrd.http_server import HTTPHandler
from evtstrd.plugins import load_plugin
from evtstrd.stats import ServerStats


class FilterPluginTest(IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        config = Config()
        stats = ServerStats()
        self.dispatcher = Dispatcher(config, stats)
        self.handler = HTTPHandler(config, self.dispatcher, stats)
        self.auth = AsyncMock()
        self.filter = Mock(return_value=True)
        self.enterContext(
            patch.dict(
                sys.modules,
                {
                    "evtstrd.plugins.auth": Mock(check_auth=self.auth),
                    "evtstrd.plugins.filter": Mock(filter_event=self.filter),
                },
            )
        )

    async def subscribe(self, auth_data: object, query: str = "") -> Mock:
        self.auth.return_value = {"status": "ok", "data": auth_data}
        writer = Mock(spec=asyncio.StreamWriter)
        url = urlparse("/events?subsystem=news" + query)
        with patch.object(self.dispatcher, "_run_listener"):
            await self.handler._handle_get_events(
                asyncio.StreamReader(), writer, url, {}
            )
        writer.reset_mock()  # Ignore the response headers.
        return writer

    async def test_filter_receives_each_listeners_auth_data(self) -> None:
        first, second = object(), object()
        self.filter.side_effect = [False, True]
        denied = await self.subscribe(first)
        allowed = await self.subscribe(second)
        data = {"topic": "weather"}
        self.dispatcher.notify("news", "update", data, "42")
        self.assertEqual(
            self.filter.call_args_list,
            [
                call(first, "news", "update", data, "42"),
                call(second, "news", "update", data, "42"),
            ],
        )
        denied.write.assert_not_called()
        allowed.write.assert_any_call(bytes(JSONEvent("update", data, "42")))

    async def test_query_filters_still_apply(self) -> None:
        writer = await self.subscribe(None, "&filter=level>3")
        self.dispatcher.notify("news", "update", {"level": 2}, "1")
        writer.write.assert_not_called()
        self.filter.assert_not_called()

    async def test_filter_without_auth_requires_explicit_true(self) -> None:
        self.filter.return_value = "yes"
        with patch.dict(sys.modules, {"evtstrd.plugins.auth": None}):
            writer = await self.subscribe(None)
        self.dispatcher.notify("news", "update", {}, "1")
        self.filter.assert_called_once_with(None, "news", "update", {}, "1")
        writer.write.assert_not_called()

    async def test_no_plugins(self) -> None:
        with patch.dict(
            sys.modules,
            {"evtstrd.plugins.auth": None, "evtstrd.plugins.filter": None},
        ):
            writer = await self.subscribe(None)
            self.dispatcher.notify("news", "update", {}, "1")
            writer.write.assert_any_call(bytes(JSONEvent("update", {}, "1")))

    async def test_plugin_error_only_skips_affected_listener(self) -> None:
        self.filter.side_effect = [ValueError(), True]
        first = await self.subscribe(None)
        second = await self.subscribe(None)
        with self.assertLogs(level="ERROR"):
            self.dispatcher.notify("news", "update", {}, "1")
        first.write.assert_not_called()
        second.write.assert_called()

    async def test_reject_async_filter(self) -> None:
        with patch("evtstrd.plugins.filter.filter_event", AsyncMock()):
            with self.assertRaises(PluginError):
                await self.subscribe(None)

    def test_missing_dependency_is_not_a_missing_plugin(self) -> None:
        with patch(
            "evtstrd.plugins.import_module",
            side_effect=ModuleNotFoundError(name="dependency"),
        ):
            with self.assertRaises(ModuleNotFoundError):
                load_plugin("filter", "filter_event")
