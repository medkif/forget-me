"""Run the app:  python3 -m forgetme [--port 8765] [--data-dir ./data]"""

import argparse
import sys

from . import netguard
from .server import make_server


def main(argv=None):
    # First, before anything can open a socket: only this computer may be contacted.
    netguard.install()
    ap =argparse.ArgumentParser(prog="forgetme",
                                 description="Local app: which companies hold your data, from a Gmail Takeout .mbox.")
    ap.add_argument("--host", default="127.0.0.1", help="address to bind (default 127.0.0.1)")
    ap.add_argument("--port", type=int, default=8765, help="port to serve on (default 8765)")
    ap.add_argument("--public-port", type=int, default=None,
                    help="port the browser uses, if a proxy sits in front (default: --port)")
    ap.add_argument("--data-dir", default="data", help="where triage.json is kept (default ./data)")
    ap.add_argument("--keep-subjects", action="store_true",
                    help="keep example subject lines in memory and in exports (off by default)")
    args = ap.parse_args(argv)

    try:
        server = make_server(args.host, args.port, args.data_dir, public_port=args.public_port,
                             keep_subjects=args.keep_subjects)
    except (ValueError, OSError) as err:
        sys.exit(f"Cannot start: {err}")

    public = args.public_port or server.server_address[1]
    print("Forget Me is running. Open this address in your browser (keep this window open):", flush=True)
    print(f"  http://127.0.0.1:{public}/?t={server.state.token}", flush=True)
    print("Stop with Ctrl+C.", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
