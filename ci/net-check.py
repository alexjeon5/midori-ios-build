#!/usr/bin/env python3
"""Can this runner reach the servers the simulator tests use?

For each server: DNS lookup, TCP connect and an HTTP(S) request. Prints only the server's alias, ok/fail, the
time taken, the address family counts, the exception type and the HTTP status. Never an address, host name,
account, header or answer body.

Servers (from the environment): legacy = MIDORI_SERVER_URL (+ MIDORI_SERVER_USER/PASSWORD for Basic auth),
midori = midori.dhl-server.jp, tj-http = MIDORI_TJ_HTTP_HOST, tj-tcp = MIDORI_TJ_TCP_HOST (port 7788),
control = github.com (to show the runner's network works at all).
"""
import base64
import os
import re
import socket
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request

TIMEOUT = 10


def clock(fn):
    start = time.monotonic()
    try:
        result = fn()
        return True, result, time.monotonic() - start
    except Exception as error:  # report the type only: messages can carry the address
        return False, type(error).__name__, time.monotonic() - start


def dns(alias, host):
    ok, result, took = clock(lambda: socket.getaddrinfo(host, None, proto=socket.IPPROTO_TCP))
    if ok:
        v4 = len({r[4][0] for r in result if r[0] == socket.AF_INET})
        v6 = len({r[4][0] for r in result if r[0] == socket.AF_INET6})
        print(f"{alias:10} dns   ok   {took:5.2f}s  ipv4={v4} ipv6={v6}")
    else:
        print(f"{alias:10} dns   FAIL {took:5.2f}s  {result}  labels={len(host.split('.'))}")
        public_dns(alias, host)
    return ok


def public_dns(alias, host):
    """When the system resolver fails, ask public resolvers: the answer's status and record count only."""
    for resolver in ("8.8.8.8", "1.1.1.1"):
        for kind in ("A", "AAAA", "NS"):
            try:
                out = subprocess.run(["dig", "+time=5", "+tries=1", f"@{resolver}", host, kind],
                                     capture_output=True, text=True, timeout=15).stdout
            except Exception as error:
                print(f"{alias:10} dig   {resolver} {kind:4} {type(error).__name__}")
                continue
            status = re.search(r"status: ([A-Z]+)", out)
            answers = re.search(r"ANSWER: (\d+)", out)
            print(f"{alias:10} dig   {resolver} {kind:4} {status.group(1) if status else 'no answer'}"
                  f" answers={answers.group(1) if answers else '?'}")
    # Each parent domain (named only by how many labels it has), to see where the name stops existing.
    labels = host.split(".")
    for count in range(len(labels) - 1, 1, -1):
        parent = ".".join(labels[-count:])
        try:
            out = subprocess.run(["dig", "+time=5", "+tries=1", "@8.8.8.8", parent, "NS"],
                                 capture_output=True, text=True, timeout=15).stdout
        except Exception as error:
            print(f"{alias:10} dig   parent({count} labels) NS {type(error).__name__}")
            continue
        status = re.search(r"status: ([A-Z]+)", out)
        answers = re.search(r"ANSWER: (\d+)", out)
        print(f"{alias:10} dig   parent({count} labels) NS {status.group(1) if status else 'no answer'}"
              f" answers={answers.group(1) if answers else '?'}")


def tcp(alias, host, port):
    def connect():
        with socket.create_connection((host, port), timeout=TIMEOUT):
            return None
    ok, result, took = clock(connect)
    print(f"{alias:10} tcp:{port:<5} {'ok  ' if ok else 'FAIL'} {took:5.2f}s{'' if ok else '  ' + result}")
    return ok


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def http(alias, label, url, auth=None):
    headers = {"User-Agent": "Midori-iOS-CI", "Accept-Encoding": "identity"}
    if auth:
        headers["Authorization"] = "Basic " + base64.b64encode(f"{auth[0]}:{auth[1]}".encode()).decode()
    opener = urllib.request.build_opener(NoRedirect())

    def fetch():
        try:
            with opener.open(urllib.request.Request(url, headers=headers), timeout=TIMEOUT) as answer:
                return answer.status
        except urllib.error.HTTPError as error:
            error.close()
            return error.code
    ok, result, took = clock(fetch)
    if ok:
        print(f"{alias:10} {label:8} ok   {took:5.2f}s  HTTP {result}")
    else:
        print(f"{alias:10} {label:8} FAIL {took:5.2f}s  {result}")


def host_of(value):
    value = (value or "").strip()
    if not value:
        return None
    if "://" not in value:
        value = "https://" + value
    return urllib.parse.urlsplit(value).hostname


def main():
    print("runner:", os.environ.get("RUNNER_OS", "?"), os.environ.get("RUNNER_ARCH", "?"))

    control = "github.com"
    if dns("control", control):
        tcp("control", control, 443)
        http("control", "https", "https://github.com/")

    legacy_url = (os.environ.get("MIDORI_SERVER_URL") or "").strip()
    legacy_host = host_of(legacy_url)
    if legacy_host:
        parts = urllib.parse.urlsplit(legacy_url if "://" in legacy_url else "https://" + legacy_url)
        port = parts.port or (443 if parts.scheme == "https" else 80)
        print("legacy     scheme", parts.scheme)
        if dns("legacy", legacy_host):
            tcp("legacy", legacy_host, port)
            base = legacy_url.rstrip("/") + "/"
            user, password = os.environ.get("MIDORI_SERVER_USER"), os.environ.get("MIDORI_SERVER_PASSWORD")
            auth = (user, password) if user and password else None
            http("legacy", "base", base, auth)
            http("legacy", "roms", base + "Roms/index.json", auth)
            http("legacy", "noauth", base + "Roms/index.json")
    else:
        print("legacy     not set")

    midori = "midori.dhl-server.jp"
    if dns("midori", midori):
        tcp("midori", midori, 443)
        http("midori", "https", f"https://{midori}/")

    tj_http = host_of(os.environ.get("MIDORI_TJ_HTTP_HOST"))
    if tj_http:
        if dns("tj-http", tj_http):
            tcp("tj-http", tj_http, 80)
            tcp("tj-http", tj_http, 443)
            http("tj-http", "http", f"http://{tj_http}/")
            http("tj-http", "https", f"https://{tj_http}/")
    else:
        print("tj-http    not set")

    tj_tcp = host_of(os.environ.get("MIDORI_TJ_TCP_HOST"))
    if tj_tcp:
        if dns("tj-tcp", tj_tcp):
            tcp("tj-tcp", tj_tcp, 7788)
    else:
        print("tj-tcp     not set")


if __name__ == "__main__":
    main()
