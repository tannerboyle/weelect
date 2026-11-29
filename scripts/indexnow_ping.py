"""Tell IndexNow (Bing, Yandex, Seznam, Naver and others; Google does not use it) which weelect.org pages changed.

Run this from the repo root AFTER a deploy is live on https://weelect.org, never from a preview:

    python scripts/indexnow_ping.py --since 2026-11-29             # pages whose sitemap lastmod is on/after a date
    python scripts/indexnow_ping.py https://weelect.org/measures    # or list URLs (or paths) explicitly
    python scripts/indexnow_ping.py --since 2026-11-29 --dry-run    # show what would be sent, send nothing

Safety checks before anything is sent:
  * every URL must be on the production host (https://weelect.org by default; --host to override),
  * the live site must already serve the key file at https://weelect.org/<key>.txt with the right key
    (so a preview or an undeployed branch can never ping),
  * at most 10,000 URLs per request (the IndexNow limit).
"""
import argparse, json, os, re, sys, urllib.request
from urllib.parse import urlsplit

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import seo  # noqa: E402

ENDPOINT = "https://api.indexnow.org/indexnow"
UA = {"User-Agent": "weelect-indexnow/1.0 (+https://weelect.org)"}


def fetch(url, data=None, headers=None):
    req = urllib.request.Request(url, data=data, headers={**UA, **(headers or {})}, method="POST" if data else "GET")
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.status, r.read().decode("utf-8", "replace")


def sitemap_since(host, since):
    _, xml = fetch(host + "/sitemap.xml")
    rows = re.findall(r"<url><loc>([^<]+)</loc>(?:<lastmod>([^<]+)</lastmod>)?</url>", xml)
    return [loc for loc, last in rows if last and last >= since]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("urls", nargs="*", help="full URLs or paths like /measures")
    ap.add_argument("--since", help="YYYY-MM-DD: every live sitemap URL with lastmod on or after this date")
    ap.add_argument("--host", default="https://weelect.org", help="production base URL (default https://weelect.org)")
    ap.add_argument("--key", default=None, help="IndexNow key (default: INDEXNOW_KEY env or the committed default)")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)

    host = seo.normalize_site_url(a.host)
    hostname = urlsplit(host).netloc
    key = seo.indexnow_key(a.key or "")
    urls = [u if u.startswith("http") else host + "/" + u.lstrip("/") for u in a.urls]
    if a.since:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", a.since):
            sys.exit("--since must be YYYY-MM-DD")
        urls += sitemap_since(host, a.since)
    urls = list(dict.fromkeys(urls))
    bad = [u for u in urls if urlsplit(u).netloc.lower() != hostname or not u.lower().startswith("https://")]
    if bad:
        sys.exit("Refusing: not on the production host %s: %s" % (host, ", ".join(bad[:5])))
    if not urls:
        sys.exit("Nothing to send.")
    if len(urls) > 10000:
        sys.exit(f"{len(urls)} URLs; IndexNow accepts at most 10,000 per request.")

    key_url = f"{host}/{key}.txt"
    try:
        status, body = fetch(key_url)
    except Exception as e:
        sys.exit(f"Refusing: the live key file {key_url} is not reachable ({e}). Deploy first.")
    if status != 200 or body.strip() != key:
        sys.exit(f"Refusing: {key_url} does not return the expected key. Deploy first.")

    payload = {"host": hostname, "key": key, "keyLocation": key_url, "urlList": urls}
    print(f"{len(urls)} URL(s):", *urls[:20], "..." if len(urls) > 20 else "", sep="\n  ")
    if a.dry_run:
        print("Dry run: nothing sent.")
        return 0
    status, body = fetch(ENDPOINT, json.dumps(payload).encode(), {"Content-Type": "application/json; charset=utf-8"})
    print(f"IndexNow answered HTTP {status}" + (f": {body[:300]}" if body.strip() else ""))
    return 0 if status in (200, 202) else 1


if __name__ == "__main__":
    sys.exit(main())
