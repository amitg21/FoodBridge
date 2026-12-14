from fastapi import Request


def local_demo(request: Request) -> bool:
    local_request = request.client is not None and request.client.host in {
        "127.0.0.1",
        "::1",
    }
    return local_request and getattr(request.app.state, "demo_mode", False)
