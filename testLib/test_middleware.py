"""
Tests for EventStreamPassthroughMiddleware (serverRouter.core.middleware).

Runs offline on a small app; no credentials needed.
Run: python -m pytest testLib/test_middleware.py -v
"""
from fastapi import FastAPI
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.testclient import TestClient
from sse_starlette.sse import EventSourceResponse

from serverRouter.core.middleware import EventStreamPassthroughMiddleware


def events():
    for i in range(3):
        yield f"data: {i}\n\n"


app = FastAPI()
app.add_middleware(EventStreamPassthroughMiddleware)


@app.get("/sse")
async def sse():
    return StreamingResponse(events(), media_type="text/event-stream")


@app.get("/sse-starlette")
async def sse_starlette():
    async def gen():
        yield {"event": "content", "data": "hello"}
    return EventSourceResponse(gen())


@app.get("/sse-already-encoded")
async def sse_already_encoded():
    return StreamingResponse(events(), media_type="text/event-stream", headers={"content-encoding": "identity"})


@app.get("/json")
async def json_response():
    return JSONResponse({"ok": True})


class TestEventStreamPassthrough:
    def setup_method(self):
        self.client = TestClient(app)

    def test_streaming_response_marked_uncompressed(self):
        with self.client.stream("GET", "/sse", headers={"accept-encoding": "gzip, br"}) as response:
            body = b"".join(response.iter_bytes())
        assert response.headers["content-encoding"] == "none"
        assert body == b"data: 0\n\ndata: 1\n\ndata: 2\n\n"

    def test_sse_starlette_response_marked_uncompressed(self):
        with self.client.stream("GET", "/sse-starlette") as response:
            body = b"".join(response.iter_bytes())
        assert response.headers["content-encoding"] == "none"
        assert b"data: hello" in body

    def test_existing_encoding_left_alone(self):
        response = self.client.get("/sse-already-encoded")
        assert response.headers.get_list("content-encoding") == ["identity"]

    def test_non_stream_responses_untouched(self):
        response = self.client.get("/json")
        assert "content-encoding" not in response.headers
        assert response.json() == {"ok": True}
