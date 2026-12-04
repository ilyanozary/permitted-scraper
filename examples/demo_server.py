"""Loopback-only showcase: cards are populated by a same-origin JSON request."""
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HTML = """<!doctype html><meta charset="utf-8"><title>Demo store</title>
<main id="catalog"></main>
<script>
(async () => {
  const data = await (await fetch('/data.json')).json();
  for (const product of data) {
    const row = document.createElement('article');
    row.className = 'product';
    const name = document.createElement('h2');
    name.textContent = product.name;
    const price = document.createElement('span');
    price.className = 'price';
    price.textContent = product.price;
    const link = document.createElement('a');
    link.href = product.path;
    link.textContent = 'Details';
    row.append(name, price, link);
    document.querySelector('#catalog').append(row);
  }
  document.querySelector('#catalog').dataset.ready = 'true';
})();
</script>"""
DATA = [
    {"name": "Field Notebook", "price": "12.00", "path": "/products/notebook"},
    {"name": "Mechanical Pencil", "price": "8.00", "path": "/products/pencil"},
]


class DemoHandler(BaseHTTPRequestHandler):
    def answer(self, status, content_type, body, **headers):
        if isinstance(body, str):
            body = body.encode()
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        for key, value in headers.items():
            self.send_header(key, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def do_GET(self):
        if self.path == "/robots.txt":
            return self.answer(200, "text/plain", "User-agent: *\nDisallow: /private/*\n")
        if self.path == "/catalog":
            return self.answer(200, "text/html; charset=utf-8", HTML)
        if self.path == "/data.json":
            return self.answer(200, "application/json", json.dumps(DATA))
        if self.path == "/throttled":
            return self.answer(429, "text/plain", "Throttled", **{"Retry-After": "30"})
        if self.path == "/forbidden":
            return self.answer(403, "text/plain", "Forbidden")
        if self.path == "/redirect":
            return self.answer(302, "text/plain", "Redirect", Location="/catalog")
        return self.answer(404, "text/plain", "Not found")


if __name__ == "__main__":
    with ThreadingHTTPServer(("127.0.0.1", 8765), DemoHandler) as server:
        print("Demo listening at http://127.0.0.1:8765/catalog", flush=True)
        server.serve_forever()
