import threading

import pytest

from rollout.server import start


@pytest.fixture(scope="session")
def link():
    server = start()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/"
    server.shutdown()
    server.server_close()
