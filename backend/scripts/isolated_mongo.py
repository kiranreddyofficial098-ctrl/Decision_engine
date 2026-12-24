"""Launch a private, empty loopback MongoDB instance for local integration checks."""
from contextlib import contextmanager
import os
import socket
import subprocess
import tempfile

from pymongo import MongoClient


@contextmanager
def isolated_mongo():
    with tempfile.TemporaryDirectory() as directory:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        process = subprocess.Popen([os.environ.get("NEXORA_TEST_MONGOD", "mongod"), "--dbpath", directory,
            "--bind_ip", "127.0.0.1", "--port", str(port), "--logpath", os.path.join(directory, "test.log")],
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        try:
            with MongoClient("127.0.0.1", port, serverSelectionTimeoutMS=15000) as client:
                if client.admin.command("serverStatus")["pid"] != process.pid:
                    raise RuntimeError("Cannot verify isolated MongoDB process")
                yield client
        finally:
            process.terminate()
            try:
                process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
