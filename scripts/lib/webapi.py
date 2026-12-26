"""HTTPS calls with an API key: retries, no key sent to another host, no key in any message."""
import base64
import json
import os
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request

import common


SYSTEM_ROOTS = ("/etc/ssl/cert.pem", "/etc/ssl/certs/ca-certificates.crt", "/etc/pki/tls/certs/ca-bundle.crt")


def tls_context(ca_file=None):
    """Certificates are always checked. Python from python.org can arrive with no root certificates; then use the system's."""
    ctx = ssl.create_default_context()
    paths = ssl.get_default_verify_paths()
    if not ctx.cert_store_stats()["x509_ca"] and not paths.cafile and not (paths.capath and os.listdir(paths.capath)):
        found = next((p for p in SYSTEM_ROOTS if os.path.exists(p)), None)
        if found:
            ctx.load_verify_locations(found)
    if ca_file:         # a company's own root certificate, trusted as well as the public ones
        if not os.path.exists(os.path.expanduser(ca_file)):
            raise common.CheckError("the certificate file set in .env does not exist")
        ctx.load_verify_locations(os.path.expanduser(ca_file))
    return ctx


def origin(url):
    p = urllib.parse.urlsplit(url)
    return p.scheme, p.hostname, p.port


class SameHostOnly(urllib.request.HTTPRedirectHandler):
    """urllib repeats every header, the key included, wherever a redirect points."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if origin(newurl) != origin(req.full_url):
            raise common.CheckError("%s redirects to another host (%s). The key was not sent there. Check the base URL"
                                    % (urllib.parse.urlsplit(req.full_url).hostname, urllib.parse.urlsplit(newurl).hostname))
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def http_fetch(method, url, headers, body, ca_file=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.build_opener(SameHostOnly, urllib.request.HTTPSHandler(context=tls_context(ca_file))).open(req, timeout=60) as r:
            raw = r.read().decode("utf-8", "replace")
            try:
                return r.status, dict(r.headers), json.loads(raw or "{}")
            except ValueError:
                raise common.CheckError("%s answered with a page that is not JSON, often a sign-in page. Check the base URL"
                                        % urllib.parse.urlsplit(url).hostname)
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), {}
    except urllib.error.URLError as e:
        if isinstance(e.reason, ssl.SSLCertVerificationError):
            raise common.CheckError("the certificate of %s could not be checked, so nothing was sent. On a company network, ask IT for "
                                    "the root certificate file and set SSL_CERT_FILE to its path" % urllib.parse.urlsplit(url).hostname)
        raise common.CheckError("cannot reach %s: %s" % (urllib.parse.urlsplit(url).hostname, e.reason))


def fetcher(ca_file):
    return lambda method, url, headers, body: http_fetch(method, url, headers, body, ca_file)


def atlassian_auth(email, token):
    """Cloud takes email and API token; Data Center takes a personal access token alone."""
    if email:
        return "Basic " + base64.b64encode(("%s:%s" % (email, token)).encode()).decode()
    return "Bearer " + token


class Client:
    def __init__(self, base, headers, name, fetch=http_fetch, sleep=time.sleep):
        if not base.startswith("https://"):
            raise common.CheckError("the %s base URL must start with https://, so the key is never sent in the clear" % name)
        self.base, self.name, self.fetch, self.sleep = base.rstrip("/"), name, fetch, sleep
        self.headers = dict({"Accept": "application/json", "Content-Type": "application/json"}, **headers)
        self.last_headers = {}

    def call(self, path, params=None, body=None, allow=()):
        """One answer as JSON, or None for a status in allow. path may be a full URL on the same host."""
        url = path if path.startswith("https://") else self.base + path
        if origin(url) != origin(self.base):
            raise common.CheckError("%s gave a link to another host (%s); not followed" % (self.name, origin(url)[1]))
        if params:
            url += ("&" if "?" in url else "?") + urllib.parse.urlencode(params)
        where = urllib.parse.urlsplit(url).path
        for attempt in range(7):
            status, headers, data = self.fetch("POST" if body is not None else "GET", url, self.headers, body)
            self.last_headers = {k.lower(): v for k, v in headers.items()}
            if status in (429, 503):
                wait = self.last_headers.get("retry-after", "")
                self.sleep(min(120, int(wait)) if wait.isdigit() else min(120, 2 ** attempt))
                continue
            if status in allow:
                return None
            if status in (401, 403):
                raise common.CheckError("%s refused the key (HTTP %d for %s). Check the key and its permissions" % (self.name, status, where))
            if status >= 400:
                raise common.CheckError("%s answered HTTP %d for %s" % (self.name, status, where))
            return data
        raise common.CheckError("%s kept rate-limiting %s" % (self.name, where))
