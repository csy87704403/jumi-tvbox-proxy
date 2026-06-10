#!/usr/bin/env python3
import base64
import hashlib
import json
import os
import time
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


ROOT = os.getenv("SHANDIAN_ROOT", "http://103.212.186.41:6688").rstrip("/")
API_BASE = os.getenv("SHANDIAN_API_BASE", ROOT + "/cms/api.php/smtv").rstrip("/")
AUTHORIZATION = os.getenv("SHANDIAN_AUTHORIZATION", "Basic c2hlbm1hOnNoZW5tYQ==")
APP_ID = os.getenv("SHANDIAN_APP_ID", "10000")
EDITION = os.getenv("SHANDIAN_EDITION", "7.8")
ACCOUNT = os.getenv("SHANDIAN_ACCOUNT", "b397feccd3ff9d93")
PASSWORD = os.getenv("SHANDIAN_PASSWORD", "b397feccd3ff9d93")
TOKEN = os.getenv("SHANDIAN_TOKEN", "6d28a7c43caca875393d9f7514d40519")
MACHINE_ID = os.getenv("SHANDIAN_MACHINE_ID", ACCOUNT)
PORT = int(os.getenv("PORT", "8788"))
PUBLIC_BASE_URL = os.getenv("PUBLIC_BASE_URL", "").rstrip("/")

CONSTANT_C = "e2he2peIHGpjsFJW"
CONSTANT_D = "9DAWg7IYUXIZDx1217EXNwIDAQABsdEOe2he2peIHGpjsFJW"
REQUEST_DATA = "wjBO+0pJGs6v+cG2gYZNkja9nV80T+Zb1gOWrqpuyqtTHnW6jUWbY/YGdSyQM9EX"
RESPONSE_RC4_KEY = hashlib.md5(CONSTANT_D.encode("utf-8")).hexdigest()


class ShandianError(Exception):
    pass


class ShandianClient:
    def categories(self):
        data = self.upstream_json("/Category")
        return [
            {"type_id": str(item.get("type_en", "")).lower(), "type_name": item.get("type_name", "")}
            for item in data
            if item.get("type_en") and int(item.get("type_status", 1)) == 1
        ]

    def list_videos(self, type_id, page):
        class_id = str(type_id or "movie").lower()
        path = "/vod/?ac=list&class=" + urllib.parse.quote(class_id)
        path += "&page=" + urllib.parse.quote(str(page or 1))
        return convert_list(self.upstream_json(path))

    def search(self, wd, page):
        path = "/vod/?ac=list&zm=" + urllib.parse.quote(wd or "")
        path += "&page=" + urllib.parse.quote(str(page or 1))
        return convert_list(self.upstream_json(path))

    def detail(self, ids, public_base):
        if not ids:
            raise ShandianError("missing ids")
        data = self.upstream_json("/vod/?ac=detail&ids=" + urllib.parse.quote(str(ids)))
        return convert_detail(data, public_base)

    def resolve_play(self, src, title, line):
        if not src:
            raise ShandianError("missing src")
        if not TOKEN:
            raise ShandianError("missing SHANDIAN_TOKEN")

        params = {
            "url": src,
            "app": APP_ID,
            "account": ACCOUNT,
            "password": PASSWORD,
            "token": TOKEN,
            "machineid": MACHINE_ID,
            "edition": EDITION,
            "vodname": title or "",
            "line": line or parse_line(src),
            "new": "1",
        }
        text = http_get(ROOT + "/user/Client/?" + urllib.parse.urlencode(params)).decode(
            "utf-8", errors="ignore"
        )
        start = text.find("{")
        end = text.rfind("}")
        if start >= 0 and end > start:
            text = text[start : end + 1]
        data = json.loads(text)
        payload = data.get("data") or {}
        return payload.get("url") or data.get("url") or ""

    def upstream_json(self, path):
        text = http_post(API_BASE + path, make_request_body()).decode("utf-8", errors="ignore").strip()
        if text.startswith("{") or text.startswith("["):
            return json.loads(text)
        plain = rc4_bytes(base64.b64decode(text), RESPONSE_RC4_KEY).decode("utf-8", errors="ignore")
        return json.loads(plain)


client = ShandianClient()


def make_request_body():
    now = str(int(time.time()))
    params = {
        "data": REQUEST_DATA,
        "sign": base64.b64encode(rot13(CONSTANT_C).encode("utf-8")).decode("ascii") + "\n",
        "time": now,
        "key": rc4_bytes(now.encode("utf-8"), now).hex(),
        "os": "34",
    }
    return urllib.parse.urlencode(params).encode("utf-8")


def http_get(url, timeout=20):
    req = urllib.request.Request(
        url,
        headers={
            "Authorization": AUTHORIZATION,
            "User-Agent": "Mozilla/5.0",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def http_post(url, body, timeout=20):
    req = urllib.request.Request(
        url,
        data=body,
        method="POST",
        headers={
            "Authorization": AUTHORIZATION,
            "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
            "User-Agent": "Mozilla/5.0",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def rc4_bytes(data, key):
    key_bytes = key.encode("utf-8") if isinstance(key, str) else bytes(key)
    box = list(range(256))
    j = 0
    for i in range(256):
        j = (j + box[i] + key_bytes[i % len(key_bytes)]) & 255
        box[i], box[j] = box[j], box[i]

    out = bytearray()
    i = j = 0
    for b in data:
        i = (i + 1) & 255
        j = (j + box[i]) & 255
        box[i], box[j] = box[j], box[i]
        out.append(b ^ box[(box[i] + box[j]) & 255])
    return bytes(out)


def rot13(text):
    rows = []
    for ch in text:
        code = ord(ch)
        if 65 <= code <= 90:
            rows.append(chr(((code - 65 + 13) % 26) + 65))
        elif 97 <= code <= 122:
            rows.append(chr(((code - 97 + 13) % 26) + 97))
        else:
            rows.append(ch)
    return "".join(rows)


def convert_list(data):
    rows = data.get("data") or data.get("list") or []
    items = []
    for row in rows:
        items.append(
            {
                "vod_id": pick_id(row),
                "vod_name": row.get("title") or "",
                "vod_pic": row.get("pic") or "",
                "vod_remarks": row.get("state") or "",
                "type_name": row.get("type") or "",
            }
        )

    return {
        "code": 1,
        "msg": "list",
        "page": int(data.get("pageindex") or data.get("page") or 1),
        "pagecount": int(data.get("totalpage") or data.get("pagecount") or 1),
        "limit": len(items) or 20,
        "total": int(data.get("videonum") or data.get("total") or len(items)),
        "list": items,
    }


def convert_detail(data, public_base):
    title = data.get("title") or ""
    source_names = []
    source_urls = []
    for source in data.get("video_list") or []:
        episodes = source.get("list") or []
        if not episodes:
            continue
        line = source.get("type") or parse_line(episodes[0].get("url"))
        source_names.append(source.get("name") or line)
        source_urls.append(build_episode_urls(episodes, title, line, public_base))

    vod = {
        "vod_id": str(data.get("id") or ""),
        "vod_name": title,
        "vod_pic": data.get("img_url") or "",
        "vod_remarks": data.get("trunk") or "",
        "vod_content": data.get("intro") or "",
        "vod_actor": join_any(data.get("actor")),
        "vod_director": join_any(data.get("director")),
        "vod_area": join_any(data.get("area")),
        "vod_year": str(data.get("pubtime") or ""),
        "type_name": join_any(data.get("type")),
        "vod_play_from": "$$$".join(source_names),
        "vod_play_url": "$$$".join(source_urls),
    }
    return {"code": 1, "msg": "list", "list": [vod]}


def build_episode_urls(episodes, video_name, line, public_base):
    rows = []
    for ep in episodes:
        ep_title = str(ep.get("title") or "play")
        raw = str(ep.get("url") or "")
        play_title = video_name + "-" + ep_title
        url = (
            public_base
            + "/play?src="
            + urllib.parse.quote(raw, safe="")
            + "&title="
            + urllib.parse.quote(play_title, safe="")
            + "&line="
            + urllib.parse.quote(line or parse_line(raw), safe="")
        )
        rows.append(ep_title + "$" + url)
    return "#".join(rows)


def pick_id(item):
    nextlink = str(item.get("nextlink") or "")
    query = urllib.parse.parse_qs(urllib.parse.urlparse(nextlink).query)
    if query.get("ids"):
        return query["ids"][0]
    if "ids=" in nextlink:
        return nextlink.split("ids=", 1)[1].split("&", 1)[0]
    return str(item.get("id") or item.get("vod_id") or nextlink)


def parse_line(src):
    value = str(src or "")
    if "-" in value:
        return value.split("-", 1)[0]
    if "^" in value:
        return value.split("^", 1)[0]
    return ""


def join_any(value):
    if isinstance(value, list):
        return ",".join(str(x) for x in value if x is not None)
    return str(value or "")


def first(params, key):
    value = params.get(key)
    return value[0] if value else ""


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_GET(self):
        try:
            parsed = urllib.parse.urlparse(self.path)
            params = urllib.parse.parse_qs(parsed.query)
            path = parsed.path.rstrip("/")

            if path in ("", "/"):
                self.write_json({"ok": True, "api": "/api.php/provide/vod/"})
                return
            if path == "/health":
                self.write_json({"ok": True, "root": ROOT, "api_base": API_BASE})
                return
            if path in ("/tvbox.json", "/config.json"):
                self.write_json(self.tvbox_config())
                return
            if path == "/play":
                self.handle_play(params)
                return
            if path in ("/api.php/provide/vod", "/api.php/provide/vod/"):
                self.handle_vod(params)
                return
            self.write_json({"code": 0, "msg": "not found"}, status=404)
        except Exception as exc:
            self.write_json({"code": 0, "msg": str(exc)}, status=500)

    def handle_vod(self, params):
        ac = first(params, "ac")
        wd = first(params, "wd")
        ids = first(params, "ids") or first(params, "id")
        page = first(params, "pg") or first(params, "page") or "1"
        type_id = (
            first(params, "t")
            or first(params, "tid")
            or first(params, "type")
            or first(params, "type_id")
            or first(params, "cid")
            or first(params, "category")
            or first(params, "class")
        )

        if ids:
            self.write_json(client.detail(ids, self.public_base()))
        elif wd:
            self.write_json(client.search(wd, page))
        elif type_id:
            self.write_json(client.list_videos(type_id, page))
        else:
            self.write_json({"code": 1, "msg": "list", "class": client.categories(), "list": []})

    def handle_play(self, params):
        src = first(params, "src")
        title = first(params, "title")
        line = first(params, "line")
        media_url = client.resolve_play(src, title, line)
        if first(params, "json") == "1" or not media_url:
            self.write_json({"url": media_url})
            return
        self.send_response(302)
        self.send_header("Location", media_url)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def public_base(self):
        if PUBLIC_BASE_URL:
            return PUBLIC_BASE_URL
        host = self.headers.get("Host", "127.0.0.1:" + str(PORT))
        proto = self.headers.get("X-Forwarded-Proto", "http")
        return proto + "://" + host

    def tvbox_config(self):
        return {
            "sites": [
                {
                    "key": "shandian",
                    "name": "ShandianTV",
                    "type": 1,
                    "api": self.public_base() + "/api.php/provide/vod/",
                    "searchable": 1,
                    "quickSearch": 1,
                    "filterable": 0,
                }
            ]
        }

    def write_json(self, obj, status=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):
        print("[%s] %s" % (self.log_date_time_string(), fmt % args))


def main():
    server = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    print("Shandian TVBox proxy listening on 0.0.0.0:%d" % PORT)
    print("TVBox api: http://YOUR_VPS:%d/api.php/provide/vod/" % PORT)
    server.serve_forever()


if __name__ == "__main__":
    main()
