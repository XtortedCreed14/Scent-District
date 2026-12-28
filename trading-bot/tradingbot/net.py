"""Small HTTPS client: timeouts, retries for reads, and errors that never contain keys."""
import json
import time
import urllib.error
import urllib.parse
import urllib.request


class NetError(Exception):
    """status is None when no answer arrived."""
    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):  # a redirect could carry key headers to another host
        return None


_opener = urllib.request.build_opener(_NoRedirect)


def request(method, url, headers=None, params=None, body=None, timeout=15, tries=4, raw=None):
    """Only GET is retried. Repeating an order could place it twice."""
    host = urllib.parse.urlsplit(url).netloc
    if params:
        url += "?" + urllib.parse.urlencode(params)
    data = raw if raw is not None else json.dumps(body).encode() if body is not None else None
    headers = {"User-Agent": "tradingbot/1.0", **({"Content-Type": "application/json"} if body is not None else {}), **(headers or {})}
    for attempt in range(tries if method == "GET" else 1):
        if attempt:
            time.sleep(2 ** (attempt - 1))
        try:
            with _opener.open(urllib.request.Request(url, data, headers, method=method), timeout=timeout) as res:
                text = res.read()
                return json.loads(text) if text else None
        except urllib.error.HTTPError as e:
            detail = e.read(300).decode("utf-8", "replace")
            error = NetError(f"{host} answered {e.code}: {detail}", e.code)
            if e.code != 429 and e.code < 500:
                break
        except ValueError:
            error = NetError(f"{host} sent something unreadable")
        except OSError as e:
            error = NetError(f"Could not reach {host}: {getattr(e, 'reason', None) or e or type(e).__name__}")
    raise error
