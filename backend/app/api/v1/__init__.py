from re import compile

from fastapi import Request

LOOPBACK_CLIENTS = {"127.0.0.1", "::1"}
LOOPBACK_HOST = compile(r"(?:127\.0\.0\.1|localhost|\[::1\])(?::[0-9]{1,5})?")


def local_demo(request: Request) -> bool:
    hosts = request.headers.getlist("host")
    return (
        bool(getattr(request.app.state, "demo_mode", False))
        and request.client is not None
        and request.client.host in LOOPBACK_CLIENTS
        and len(hosts) == 1
        and LOOPBACK_HOST.fullmatch(hosts[0].lower()) is not None
        and not any(
            header in request.headers
            for header in (
                "forwarded",
                "x-forwarded-for",
                "x-forwarded-host",
                "x-forwarded-proto",
            )
        )
    )
