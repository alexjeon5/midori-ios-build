#!/usr/bin/env python3
"""Fetch the ROMs the simulator tests need.

midori-server (the account in MIDORI_ACCOUNT_USER / MIDORI_ACCOUNT_PASSWORD) comes first; the legacy server
(MIDORI_SERVER_URL / MIDORI_SERVER_USER / MIDORI_SERVER_PASSWORD) is the fallback when the account is absent or its
download fails. The download itself is midori-ios's tools/roms/fetch_roms.py, read from the checkout; only the
sign-in differs (a session token instead of HTTP Basic). Prints the source and the result, never an account,
token, address or server answer.

Usage: fetch-roms.py --repo <midori-ios checkout> --dest <dir> --module <id> [--module <id>...]
Exit: 0 ROMs installed, 3 no source configured, 2 every configured source failed.
Writes root=<dest> (on success) or missing=true (no source) to $GITHUB_OUTPUT when it is set.
"""
import argparse
import importlib.util
import json
import os
from pathlib import Path
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

MIDORI_BASE = "https://midori.dhl-server.jp"


def output(key, value):
    path = os.environ.get("GITHUB_OUTPUT")
    if path:
        with open(path, "a", encoding="utf-8") as out:
            out.write(f"{key}={value}\n")


def load_fetcher(repo):
    path = Path(repo) / "tools" / "roms" / "fetch_roms.py"
    spec = importlib.util.spec_from_file_location("midori_fetch_roms", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def call(method, path, body=None, token=None):
    headers = {"Accept": "application/json"}
    if body is not None:
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = "Bearer " + token
    request = urllib.request.Request(MIDORI_BASE + path, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=30) as answer:
            return answer.status, answer.read()
    except urllib.error.HTTPError as error:
        error.close()
        return error.code, b""
    except Exception as error:  # never print the details: they can carry the address
        print("midori-server: network error " + type(error).__name__)
        return 0, b""


def login(user, password):
    status, data = call("POST", "/api/v1/login",
                        json.dumps({"username": user.strip(), "password": password}).encode())
    print("midori-server: login status", status)
    if status != 200:
        return None
    try:
        token = json.loads(data).get("token", "")
    except ValueError:
        token = ""
    if not re.fullmatch(r"[A-Za-z0-9_-]{16,256}", token or ""):
        print("midori-server: the login answer has no session token")
        return None
    return token


def fetch_midori(repo, dest, modules, user, password):
    token = login(user, password)
    if not token:
        return False
    fetcher = load_fetcher(repo)

    def bearer_open(self, path):
        url = self.url.rstrip("/") + "/" + urllib.parse.quote(path.lstrip("/"), safe="/")
        request = urllib.request.Request(url, headers={"Accept-Encoding": "identity",
                                                       "Authorization": "Bearer " + token})
        try:
            return self.opener.open(request, timeout=60)
        except urllib.error.HTTPError as exc:
            exc.close()
            raise fetcher.FetchError("Server returned HTTP " + str(exc.code)) from None
        except (urllib.error.URLError, OSError, ValueError):
            raise fetcher.FetchError("Unable to connect to the ROM server") from None

    fetcher.Server.open = bearer_open
    try:
        args = ["--dest", str(dest), "--url", MIDORI_BASE]
        for module in modules:
            args += ["--module", module]
        result = fetcher.main(args)
    finally:
        status, _ = call("POST", "/api/v1/logout", body=b"", token=token)
        print("midori-server: logout status", status)
    return result == 0


def fetch_legacy(repo, dest, modules):
    fetcher = load_fetcher(repo)  # a fresh copy: HTTP Basic from the environment, as in midori-ios
    args = ["--dest", str(dest)]
    for module in modules:
        args += ["--module", module]
    return fetcher.main(args) == 0


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", required=True)
    parser.add_argument("--dest", required=True, type=Path)
    parser.add_argument("--module", action="append", required=True)
    args = parser.parse_args()

    user = os.environ.get("MIDORI_ACCOUNT_USER", "")
    password = os.environ.get("MIDORI_ACCOUNT_PASSWORD", "")
    legacy = all(os.environ.get(k) for k in ("MIDORI_SERVER_URL", "MIDORI_SERVER_USER", "MIDORI_SERVER_PASSWORD"))
    tried = False

    if user and password:
        tried = True
        print("ROMs: trying midori-server")
        if fetch_midori(args.repo, args.dest, args.module, user, password):
            print("ROMs: installed from midori-server")
            output("root", args.dest)
            output("source", "midori")
            return 0
        print("ROMs: midori-server failed")
    else:
        print("ROMs: midori account secrets absent")

    if legacy:
        tried = True
        print("ROMs: trying the legacy server")
        if fetch_legacy(args.repo, args.dest, args.module):
            print("ROMs: installed from the legacy server")
            output("root", args.dest)
            output("source", "legacy")
            return 0
        print("ROMs: the legacy server failed")
    else:
        print("ROMs: legacy server secrets absent")

    if not tried:
        output("missing", "true")
        return 3
    return 2


if __name__ == "__main__":
    sys.exit(main())
