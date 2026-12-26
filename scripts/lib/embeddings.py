"""Turns text into embeddings with a model in Ollama on this machine. Text is never sent anywhere else."""
import array
import json
import math
import os
import re
import urllib.error
import urllib.parse
import urllib.request

import common

LOCAL = re.compile(r"localhost|127(\.\d+){3}|::1")
OPEN = urllib.request.build_opener(urllib.request.ProxyHandler({})).open      # a proxy would take the text off this machine


class Unavailable(Exception):
    """Meaning search cannot be used. The text says why, for the person to read."""


def address():
    given = os.environ.get("OLLAMA_HOST", "").strip() or "127.0.0.1"
    url = urllib.parse.urlsplit(given if "://" in given else "http://" + given)
    host = "127.0.0.1" if url.hostname == "0.0.0.0" else url.hostname or "127.0.0.1"
    if not LOCAL.fullmatch(host):
        raise Unavailable("OLLAMA_HOST is not on this machine, and program text stays here")
    return "%s://%s:%d" % (url.scheme, "[%s]" % host if ":" in host else host, url.port or 11434)


def call(where, body=None, timeout=5):
    req = urllib.request.Request(address() + where, None if body is None else json.dumps(body).encode("utf-8"), {"Content-Type": "application/json"})
    try:
        with OPEN(req, timeout=timeout) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        raise Unavailable("Ollama refused: %s" % e.read().decode("utf-8", "replace")[:200])
    except urllib.error.URLError as e:
        raise Unavailable("Ollama is not running" if isinstance(e.reason, ConnectionRefusedError) else "Ollama did not answer: %s" % e.reason)
    except (OSError, ValueError) as e:
        raise Unavailable("Ollama did not answer: %s" % e)


class Model:
    """The model named in config/search.json. `id` changes when its content does."""

    def __init__(self):
        cfg = common.load_json(common.ROOT / "config/search.json", {})
        if not cfg.get("meaning") or not cfg.get("model"):
            raise Unavailable("it is switched off in config/search.json")
        self.name, self.prefix = cfg["model"], cfg.get("query_prefix", "")
        found = next((m for m in call("/api/tags").get("models") or [] if m.get("name") in (self.name, self.name + ":latest")), None)
        if not found:
            raise Unavailable("the model is not in Ollama; get it with: ollama pull %s" % self.name)
        if found.get("remote_host") or found.get("remote_model"):
            raise Unavailable("the model %s runs elsewhere, and program text stays on this machine" % self.name)
        self.id = found.get("digest") or self.name

    def embed(self, texts):
        """One vector of length 1 for each text."""
        out = call("/api/embed", {"model": self.name, "input": texts}, 120).get("embeddings") or []
        try:
            vectors = []
            for v in out:
                size = math.sqrt(sum(x * x for x in v))
                if not size > 0 or math.isinf(size):
                    raise ValueError
                vectors.append(array.array("f", [x / size for x in v]))
            if len(vectors) != len(texts) or len({len(v) for v in vectors}) != 1:
                raise ValueError
        except (TypeError, ValueError):
            raise Unavailable("what the model returned is not usable")
        return vectors

    def question(self, text):
        return self.embed([self.prefix + text])[0]
