"""Serve just the launcher on loopback. Ctrl+C to exit."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import webbrowser

page = Path(__file__).with_name('start.html').read_bytes()
class Page(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.headers.get('Host') != address or self.path != '/':
            return self.send_error(404)
        self.send_response(200)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Frame-Options', 'DENY')
        self.send_header('Content-Length', str(len(page)))
        self.end_headers()
        self.wfile.write(page)

with ThreadingHTTPServer(('127.0.0.1', 0), Page) as server:
    address = '%s:%s' % server.server_address
    url = 'http://' + address + '/'
    print(url, flush=True)
    webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
