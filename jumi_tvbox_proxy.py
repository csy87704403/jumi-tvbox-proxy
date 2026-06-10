#!/usr/bin/env python3
import json
import os
import time
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


ROOT_DISCOVERY_URL = os.getenv(
    "JUMI_ROOT_DISCOVERY_URL",
    "https://app-1361125462.cos.ap-guangzhou.myqcloud.com/azapp1.json",
)
APP_ID = os.getenv("JUMI_APP_ID", "10000")
ACCOUNT = os.getenv("JUMI_ACCOUNT", "520720")
PASSWORD = os.getenv("JUMI_PASSWORD", "520720")
EDITION = os.getenv("JUMI_EDITION", "2.9")
PORT = int(os.getenv("PORT", "8787"))
PUBLIC_BASE_URL = os.getenv("PUBLIC_BASE_URL", "").rstrip("/")
CONFIG_TTL = int(os.getenv("JUMI_CONFIG_TTL", "1800"))


class JumiError(Exception):
    pass


class JumiClient:
    def __init__(self):
        self.config = {}
        self.config_time = 0

    def ensure_config(self):
        if self.config and time.time() - self.config_time < CONFIG_TTL:
            return

        root = http_get(ROOT_DISCOVERY_URL).decode("utf-8", errors="ignore").strip()
        if not root.startswith(("http://", "https://")):
            root = "http://" + root
        root = root.rstrip("/")

        data = json.loads(http_get(root + "/extend/api/set.php?type=set").decode("utf-8"))
        if int(data.get("code", 0)) != 200:
            raise JumiError("upstream config returned non-200")

        cfg = data.get("data") or {}
        pgdz = (cfg.get("pgdz") or "").rstrip("/")
        if not pgdz:
            raise JumiError("upstream config missing pgdz")

        self.config = {
            "root": root,
            "pgdz": pgdz,
            "miyao": cfg.get("miyao") or "",
            "rck": cfg.get("rck") or "",
        }
        self.config_time = time.time()

    @property
    def root(self):
        self.ensure_config()
        return self.config["root"]

    @property
    def pgdz(self):
        self.ensure_config()
        return self.config["pgdz"]

    @property
    def miyao(self):
        self.ensure_config()
        return self.config["miyao"]

    @property
    def rck(self):
        self.ensure_config()
        return self.config["rck"]

    def upstream_json(self, url):
        text = http_get(url).decode("utf-8", errors="ignore").strip()
        if is_hex(text):
            text = rc4_hex_decrypt(text, self.miyao)
        return json.loads(text)

    def categories(self):
        data = self.upstream_json(self.pgdz + "/api.php/localhost/Category")
        return [
            {
                "type_id": item.get("type_en", ""),
                "type_name": item.get("type_name", ""),
            }
            for item in data
            if item.get("type_en") and int(item.get("type_status", 1)) == 1
        ]

    def list_videos(self, type_id, page):
        path = "/api.php/localhost/vod/?ac=list&class=" + urllib.parse.quote(type_id or "movie")
        if page and str(page) != "1":
            path += "&page=" + urllib.parse.quote(str(page))
        data = self.upstream_json(self.pgdz + path)
        return convert_list(data)

    def search(self, wd, page):
        path = (
            "/api.php/localhost/So/?ac=list&zm="
            + urllib.parse.quote(wd or "")
            + "&page="
            + urllib.parse.quote(str(page or 1))
        )
        data = self.upstream_json(self.pgdz + path)
        return convert_list(data)

    def detail(self, ids, public_base):
        if not ids:
            raise JumiError("missing ids")
        data = self.upstream_json(
            self.pgdz + "/api.php/localhost/vod/?ac=detail&ids=" + urllib.parse.quote(str(ids))
        )
        return convert_detail(data, public_base, self.miyao)

    def resolve_play(self, src, title, client_number=""):
        if not src:
            raise JumiError("missing src")

        client_number = "".join(ch for ch in str(client_number or "") if ch.isdigit())
        key_plain = (
            "&account="
            + ACCOUNT
            + "&password="
            + PASSWORD
            + "&series="
            + urllib.parse.quote(title or "")
            + "&edition="
            + EDITION
        )
        key = rc4_hex_encrypt(key_plain, self.rck)
        url = self.root + "/Client" + client_number + "/?url=" + urllib.parse.quote(src, safe="")
        body = urllib.parse.urlencode({"app": APP_ID, "key": key}).encode("utf-8")
        text = http_post(url, body).decode("utf-8", errors="ignore").strip()
        if is_hex(text):
            text = rc4_hex_decrypt(text, self.miyao)
        return json.loads(text)


client = JumiClient()


def http_get(url, timeout=20):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def http_post(url, body, timeout=20):
    req = urllib.request.Request(
        url,
        data=body,
        method="POST",
        headers={
            "User-Agent": "Mozilla/5.0",
            "Content-Type": "application/x-www-form-urlencoded",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def is_hex(text):
    text = text.strip()
    return len(text) >= 2 and len(text) % 2 == 0 and all(c in "0123456789abcdefABCDEF" for c in text)


def rc4_bytes(data, key):
    if not key:
        raise JumiError("missing rc4 key")
    key_bytes = key.encode("utf-8")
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


def rc4_hex_decrypt(hex_text, key):
    return rc4_bytes(bytes.fromhex(hex_text.strip()), key).decode("utf-8", errors="ignore")


def rc4_hex_encrypt(text, key):
    return rc4_bytes(text.encode("utf-8"), key).hex()


def pick_id(item):
    for key in ("id", "vod_id"):
        if item.get(key):
            return str(item[key])
    nextlink = str(item.get("nextlink") or item.get("tjurl") or "")
    query = urllib.parse.parse_qs(urllib.parse.urlparse(nextlink).query)
    if query.get("ids"):
        return query["ids"][0]
    if "ids=" in nextlink:
        return nextlink.split("ids=", 1)[1].split("&", 1)[0]
    return nextlink


def convert_list(data):
    rows = data.get("data") or data.get("list") or []
    items = []
    for row in rows:
        vod_id = pick_id(row)
        items.append(
            {
                "vod_id": vod_id,
                "vod_name": row.get("title") or row.get("vod_name") or row.get("tjinfo") or "",
                "vod_pic": row.get("pic") or row.get("vod_pic") or row.get("tjpicurl") or "",
                "vod_remarks": row.get("state") or row.get("vod_remarks") or "",
                "type_name": row.get("type") or row.get("type_name") or row.get("tjtype") or "",
            }
        )

    page = int(data.get("pageindex") or data.get("page") or 1)
    total = int(data.get("videonum") or data.get("total") or len(items))
    pagecount = int(data.get("totalpage") or data.get("pagecount") or 1)
    return {
        "code": 1,
        "msg": "数据列表",
        "page": page,
        "pagecount": pagecount,
        "limit": len(items) or 20,
        "total": total,
        "list": items,
    }


def convert_detail(data, public_base, miyao):
    title = data.get("title") or data.get("vod_name") or ""
    player_defs = []
    if data.get("player") and is_hex(str(data.get("player"))):
        try:
            player_defs = json.loads(rc4_hex_decrypt(data["player"], miyao))
        except Exception:
            player_defs = []

    source_names = []
    source_urls = []
    videolist = data.get("videolist") or {}

    for source in player_defs:
        source_key = source.get("from")
        episodes = videolist.get(source_key) or []
        if not episodes:
            continue
        source_names.append(source.get("show") or source_key)
        source_urls.append(build_episode_urls(episodes, title, public_base))

    if not source_names:
        for source_key, episodes in videolist.items():
            if not episodes:
                continue
            source_names.append(source_key)
            source_urls.append(build_episode_urls(episodes, title, public_base))

    vod = {
        "vod_id": str(data.get("id") or ""),
        "vod_name": title,
        "vod_pic": data.get("img_url") or data.get("pic") or "",
        "vod_remarks": data.get("trunk") or data.get("cur_episode") or "",
        "vod_content": data.get("intro") or "",
        "vod_actor": join_any(data.get("actor")),
        "vod_director": join_any(data.get("director")),
        "vod_area": join_any(data.get("area")),
        "vod_year": str(data.get("pubtime") or ""),
        "type_name": join_any(data.get("type")),
        "vod_play_from": "$$$".join(source_names),
        "vod_play_url": "$$$".join(source_urls),
    }
    return {"code": 1, "msg": "数据列表", "list": [vod]}


def build_episode_urls(episodes, video_name, public_base):
    rows = []
    for ep in episodes:
        ep_title = str(ep.get("title") or "播放")
        raw = str(ep.get("url") or "")
        play_title = video_name + "-" + ep_title
        play_url = (
            public_base
            + "/play?src="
            + urllib.parse.quote(raw, safe="")
            + "&title="
            + urllib.parse.quote(play_title, safe="")
        )
        rows.append(ep_title + "$" + play_url)
    return "#".join(rows)


def join_any(value):
    if isinstance(value, list):
        return ",".join(str(x) for x in value if x is not None)
    return str(value or "")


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
                client.ensure_config()
                self.write_json({"ok": True, "root": client.root, "pgdz": client.pgdz})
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
        ids = first(params, "ids")
        page = first(params, "pg") or first(params, "page") or "1"
        type_id = (
            first(params, "t")
            or first(params, "type")
            or first(params, "type_id")
            or first(params, "class")
        )

        if ac == "detail" and ids:
            self.write_json(client.detail(ids, self.public_base()))
        elif wd:
            self.write_json(client.search(wd, page))
        elif type_id:
            self.write_json(client.list_videos(type_id or "movie", page))
        else:
            self.write_json({"code": 1, "msg": "数据列表", "class": client.categories(), "list": []})

    def handle_play(self, params):
        src = first(params, "src")
        title = first(params, "title")
        client_number = first(params, "client") or ""
        result = client.resolve_play(src, title, client_number)
        media_url = result.get("url") or ""
        if first(params, "json") == "1" or not media_url:
            self.write_json(result)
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
                    "key": "jumi",
                    "name": "剧迷",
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


def first(params, key):
    value = params.get(key)
    return value[0] if value else ""


def main():
    server = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    print("Jumi TVBox proxy listening on 0.0.0.0:%d" % PORT)
    print("TVBox api: http://YOUR_VPS:%d/api.php/provide/vod/" % PORT)
    server.serve_forever()


if __name__ == "__main__":
    main()
