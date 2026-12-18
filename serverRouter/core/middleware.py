"""ASGI middleware shared by the OmniLLM app."""


class EventStreamPassthroughMiddleware:
    """Mark Server-Sent Events responses as uncompressed so edge proxies stream them.

    Some hosts' proxies (e.g. Fly.io) compress responses that lack a Content-Encoding header and
    buffer the whole body to do it, which turns a live stream into one burst at the end. They pass
    a response through untouched when it already carries a Content-Encoding.
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def send_with_encoding(message):
            if message["type"] == "http.response.start":
                headers = message.get("headers", [])
                is_event_stream = any(
                    name.lower() == b"content-type" and value.lower().startswith(b"text/event-stream")
                    for name, value in headers
                )
                has_encoding = any(name.lower() == b"content-encoding" for name, _ in headers)
                if is_event_stream and not has_encoding:
                    message = {**message, "headers": [*headers, (b"content-encoding", b"none")]}
            await send(message)

        await self.app(scope, receive, send_with_encoding)
