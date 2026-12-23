#!/usr/bin/env python3
"""Read-only web server for the finished price files, https and http on the same port.

GitHub reads over https and accepts only this server's own certificate (server/server_cert.pem in the
repository), so nobody on the way can change the prices. Plain http still answers, so the log can be
opened in a browser; nothing that is published is read that way.
Usage: web_server.py <folder> <port> <cert.pem> <key.pem>      (started by smartcart-web.service, see https_on.sh)
"""
import functools, socket, ssl, sys
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer


class Handler(SimpleHTTPRequestHandler):
    timeout = 60  # a silent connection must not hold a thread for ever


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, addr, handler, ctx):
        self.ctx = ctx
        super().__init__(addr, handler)

    # runs in the connection's own thread, so a slow client can't block the others
    def finish_request(self, request, client_address):
        request.settimeout(20)
        if request.recv(1, socket.MSG_PEEK) == b'\x16':  # first byte of a TLS handshake
            with self.ctx.wrap_socket(request, server_side=True) as tls:
                super().finish_request(tls, client_address)
                try:
                    tls.unwrap()
                except OSError:
                    pass
        else:
            super().finish_request(request, client_address)

    def handle_error(self, request, client_address):
        print(client_address[0], repr(sys.exc_info()[1]), file=sys.stderr)


def make(folder, port, cert, key, host='0.0.0.0'):
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.load_cert_chain(cert, key)
    return Server((host, port), functools.partial(Handler, directory=folder), ctx)


if __name__ == '__main__':
    make(sys.argv[1], int(sys.argv[2]), sys.argv[3], sys.argv[4]).serve_forever()
