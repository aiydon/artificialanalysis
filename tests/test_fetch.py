import httpx

from evalcrawler.fetch import Fetcher


def test_get_and_optional_404():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/missing":
            return httpx.Response(404, request=request)
        return httpx.Response(200, content=b"ok", request=request)

    transport = httpx.MockTransport(handler)
    with Fetcher(None, timeout=5, retries=0, transport=transport) as fetcher:
        assert fetcher.get("https://example.com/data") == b"ok"
        assert fetcher.get_text("https://example.com/data") == "ok"
        assert fetcher.get_optional("https://example.com/missing") is None
