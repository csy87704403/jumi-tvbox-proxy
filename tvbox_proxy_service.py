#!/usr/bin/env python3
import os
import signal
import subprocess
import sys
import time
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent
SERVICES = [
    {
        "name": "jumi",
        "script": "jumi_tvbox_proxy.py",
        "port_env": "JUMI_PORT",
        "default_port": "8787",
        "public_base_env": "JUMI_PUBLIC_BASE_URL",
    },
    {
        "name": "shandian",
        "script": "shandian_tvbox_proxy.py",
        "port_env": "SHANDIAN_PORT",
        "default_port": "8788",
        "public_base_env": "SHANDIAN_PUBLIC_BASE_URL",
    },
]

children = []
stopping = False


def child_env(service):
    env = os.environ.copy()
    env["PYTHONUNBUFFERED"] = "1"
    env["PORT"] = os.getenv(service["port_env"], service["default_port"])
    env.pop("PUBLIC_BASE_URL", None)
    public_base = os.getenv(service["public_base_env"], "").rstrip("/")
    if public_base:
        env["PUBLIC_BASE_URL"] = public_base
    return env


def start_service(service):
    script = BASE_DIR / service["script"]
    if not script.exists():
        raise FileNotFoundError(str(script))
    proc = subprocess.Popen([sys.executable, str(script)], cwd=str(BASE_DIR), env=child_env(service))
    children.append((service["name"], proc))
    print("%s started pid=%s" % (service["name"], proc.pid), flush=True)


def stop_all():
    global stopping
    stopping = True
    for name, proc in children:
        if proc.poll() is None:
            print("%s stopping pid=%s" % (name, proc.pid), flush=True)
            proc.terminate()
    deadline = time.time() + 8
    for name, proc in children:
        while proc.poll() is None and time.time() < deadline:
            time.sleep(0.2)
        if proc.poll() is None:
            print("%s killing pid=%s" % (name, proc.pid), flush=True)
            proc.kill()


def handle_signal(signum, _frame):
    print("received signal %s" % signum, flush=True)
    stop_all()
    sys.exit(0)


def main():
    signal.signal(signal.SIGTERM, handle_signal)
    signal.signal(signal.SIGINT, handle_signal)

    for service in SERVICES:
        start_service(service)

    while True:
        for name, proc in children:
            code = proc.poll()
            if code is not None and not stopping:
                print("%s exited code=%s, stopping all" % (name, code), flush=True)
                stop_all()
                return code or 1
        time.sleep(1)


if __name__ == "__main__":
    raise SystemExit(main())
