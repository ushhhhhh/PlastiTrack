"""
PlastiTrack production server (waitress), for running it for a class.

    python -m backend.serve                      # this computer only
    python -m backend.serve --host 0.0.0.0       # reachable on the network
    python -m backend.serve --port 8000 --threads 8

It runs the deployment self-check first (see deploy_check.py), prints the
results, and refuses to start if there is a problem that would break
sign-in or data. Settings come from environment variables (see README,
"Deploying for a class"): PLASTITRACK_DB, PLASTITRACK_SECRET_KEY,
PLASTITRACK_SECURE_COOKIES, PLASTITRACK_PROXY_HOPS.

Waitress does not log request bodies, so passwords never reach the logs.
"""

import argparse
import logging
import sys

from . import deploy_check
from .app import create_app


def main(argv=None, serve=None):
    parser = argparse.ArgumentParser(
        prog="python -m backend.serve",
        description=__doc__.strip().split("\n\n")[0])
    parser.add_argument("--host", default="127.0.0.1",
                        help="address to listen on (default 127.0.0.1; "
                             "0.0.0.0 = every network)")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--threads", type=int, default=8)
    args = parser.parse_args(argv)

    if serve is None:
        try:
            from waitress import serve
        except ImportError:
            print("waitress is not installed. Run:\n"
                  "  .\\.venv\\Scripts\\python.exe -m pip install -r "
                  "backend\\requirements.txt", file=sys.stderr)
            return 1

    app = create_app()                  # also applies pending migrations
    results = deploy_check.run_checks(app, host=args.host)
    print("PlastiTrack deployment check:")
    deploy_check.print_checks(results)
    if deploy_check.has_problems(results):
        print("Not starting: fix the PROBLEM lines above first.",
              file=sys.stderr)
        return 1

    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: "
                               "%(message)s")
    shown = "127.0.0.1" if args.host in ("0.0.0.0", "::") else args.host
    print("PlastiTrack is running at http://%s:%d/ (press Ctrl+C to stop)"
          % (shown, args.port))
    if args.host in ("0.0.0.0", "::"):
        print("Other computers use this computer's network address, e.g. "
              "http://192.168.1.20:%d/ (find it with ipconfig)." % args.port)
    serve(app, host=args.host, port=args.port, threads=args.threads,
          ident="PlastiTrack")
    return 0


if __name__ == "__main__":
    sys.exit(main())
