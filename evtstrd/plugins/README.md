# Plugin directory

Plugins can be dropped into this directory to extends the functionality
of eventstreamd. Each plugin must have a fixed name, depending on
its functionality. Multiple plugins with the same functionality
are not supported.

For each plugin type there is an example plugin named `example_<type>.py`.

The following plugin types are supported:

## `auth.py` - Authorization Handling

`auth.py` must contain an async function with the following signature:

```python
async def check_auth(route, headers, **kwargs): ...
```

* `route` is either `"events"` or `"stats"`.
* `headers` is a mapping between header names (in lower-case) and
  their respective values. Treat this mapping as immutable.
* `**kwargs` are additional arguments, depending on the route.
  For future compatibility, `check_auth()` is expected to accept
  any argument, even if it is not listed here. Currently the following
  extra argument is supplied for the `"events"` route:
    * `subsystem`
* The return value must be mapping with the following fields:
    * `status` (required) - Either of `"ok"`, `"unauthorized"`, or `"forbidden"`.
    * `authenticate` (required if status is `"unauthorized"`) - content
      of the `WWW-Authenticate` header returned to the client
    * `expire` (optional) - If status is `"ok"` and this is not `None`,
      will send a `logout` event when this time is reached. Must be
      a `datetime` object without timezone or timezone set to UTC.
    * `data` (optional) - Any object to pass to the filter plugin for this
      listener. The server does not interpret it.

  Unknown fields are ignored.

## `filter.py` - Per-listener event filtering

To decide which events a listener receives, define a synchronous function:

```python
def filter_event(auth_data, subsystem, event_type, data, event_id) -> bool: ...
```

* `auth_data` is the `data` returned by `check_auth` for this subscription,
  or `None` if no auth plugin or data was provided.
* `subsystem` is the subscribed subsystem.
* `event_type`, `data` and `event_id` are the event name, JSON payload and
  optional ID. Treat the payload as read-only: it is shared among listeners.

The server calls the plugin after the listener's query filters match.
Return `True` to deliver the event. Any other result or an exception skips
this delivery without affecting other listeners. Do not block the event loop.
Without `filter.py`, only the query filters apply. Server-generated `ping`
and `logout` events are not filtered.

For example, `example_auth.py` returns a set of allowed event types and
`example_filter.py` checks membership in that set.
