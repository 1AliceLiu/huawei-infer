"""Serve an isolated annotation store for manual/browser smoke tests."""

import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from calibration_stage1.server import DATA, Session, make_server


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--frame", required=True)
    parser.add_argument("--metadata", required=True)
    parser.add_argument("--port", required=True, type=int)
    args = parser.parse_args()
    session = Session(args.frame, args.metadata, destination=DATA / "browser-smoke")
    with make_server(session, args.port) as server:
        print(f"http://127.0.0.1:{server.server_port}/", flush=True)
        server.serve_forever()
