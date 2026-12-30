"""Drive two already isolated fixture subprocesses, one over a private pipe/SSH.

No remote command or filesystem location is inferred. Use binary unbuffered
stdin/stdout. Only disposable endpoints from maintenance_cut_endpoint.py.
"""

import secrets
import select


def check(endpoint, expected):
    if not select.select([endpoint.stdout], [], [], 12)[0]:
        raise TimeoutError("Missing endpoint response")
    if endpoint.stdout.readline() != (expected + "\n").encode():
        raise RuntimeError("Missing or mismatched phase receipt")


def rehearse(mac, debian):
    for endpoint in (mac, debian):
        check(endpoint, "ready")
    for failure in (False, True):
        ticket = secrets.token_hex(16)

        def barrier(command, expected):
            for endpoint in (mac, debian):
                endpoint.stdin.write((command + ticket + "\n").encode())
                endpoint.stdin.flush()
            for endpoint in (mac, debian):
                check(endpoint, expected + " " + ticket)

        barrier("", "held")
        barrier("stage ", "staged")
        if failure:
            debian.stdin.close()
            check(debian, "discard " + ticket)
            check(mac, "discard " + ticket)
        else:
            barrier("finish ", "released")
            barrier("verify ", "verified")
        print(ticket, "discarded" if failure else "verified", flush=True)
    for endpoint in (mac, debian):
        check(endpoint, "clean")
        if endpoint.wait(timeout=10) != 0:
            raise RuntimeError("Fixture cleanup unconfirmed")
