#!/usr/bin/env python3
"""Development only: reach Neko's API from the iOS simulator without Tailscale.

The API answers only requests that `tailscale serve` passed on, which carry
the caller's Tailscale login. A Mac outside the tailnet can reach the API
through an SSH tunnel instead; this proxy adds the header Tailscale would.

    ssh -N -L 8080:127.0.0.1:8080 neko-0.local &      # the API, on this Mac
    app/dev/proxy.py --login you@example.com          # on 127.0.0.1:8081

Then set the app's address to http://localhost:8081. The login must be one
allowed in /etc/default/neko-api. Standard library only.

This acts as you to anything on this Mac that can reach 127.0.0.1:8081, so
stop it when done.
"""

import argparse
import http.server
import urllib.error
import urllib.request

DROP = {"host", "connection", "content-length", "accept-encoding"}


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--login", required=True, help="Tailscale login to act as")
    parser.add_argument(
        "--api", default="http://127.0.0.1:8080", help="the tunnelled API"
    )
    parser.add_argument("--port", type=int, default=8081)
    args = parser.parse_args()

    class Proxy(http.server.BaseHTTPRequestHandler):
        def forward(self):
            length = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(length) if length else None
            headers = {
                k: v
                for k, v in self.headers.items()
                if k.lower() not in DROP and not k.lower().startswith("tailscale-")
            }
            headers["Tailscale-User-Login"] = args.login
            request = urllib.request.Request(
                args.api + self.path, data=body, headers=headers, method=self.command
            )
            try:
                with urllib.request.urlopen(request, timeout=30) as response:
                    status, data = response.status, response.read()
                    content_type = response.headers.get("Content-Type", "")
            except urllib.error.HTTPError as e:
                status, data = e.code, e.read()
                content_type = e.headers.get("Content-Type", "")
            except OSError as e:
                status, data, content_type = 502, str(e).encode(), "text/plain"
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        do_GET = forward
        do_POST = forward

    server = http.server.ThreadingHTTPServer(("127.0.0.1", args.port), Proxy)
    print(f"http://localhost:{args.port} -> {args.api} as {args.login}")
    server.serve_forever()


if __name__ == "__main__":
    main()
