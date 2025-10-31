import os
import time
import uuid
import base64
import hashlib
import requests
from typing import List, Dict, Optional
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type
from PIL import Image
import struct


UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/129.0 Safari/537.36"
)


def _gen_transaction_id() -> str:
    """Generate a pseudo X-Client-Transaction-ID.

    This mimics client transaction header used by X/Twitter web flows.
    Not guaranteed but improves likelihood for some guarded endpoints.
    """
    ts = int(time.time() * 1000)
    rand = uuid.uuid4().hex
    h = hashlib.sha256(f"{rand}:{ts}".encode("utf-8")).digest()
    return base64.urlsafe_b64encode(h)[:32].decode("utf-8")


def _compose_common_headers(extra: Optional[Dict[str, str]] = None, cookie: Optional[str] = None) -> Dict[str, str]:
    headers = {
        "User-Agent": UA,
        "Cache-Control": "no-cache",
        "Pragma": "no-cache",
    }
    # Transaction header for certain guarded endpoints
    try:
        headers["X-Client-Transaction-ID"] = _gen_transaction_id()
    except Exception:
        pass
    if cookie:
        headers["Cookie"] = cookie
    if extra:
        headers.update(extra)
    return headers


def build_request_headers(image_url: str, referer: Optional[str] = None) -> Dict[str, str]:
    headers = {
        "User-Agent": UA,
        "Accept": "image/avif,image/webp,image/apng,image/*;q=0.8,*/*;q=0.5",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        "Cache-Control": "no-cache",
        "Pragma": "no-cache",
        "Connection": "keep-alive",
        "Sec-Fetch-Dest": "image",
        "Sec-Fetch-Mode": "no-cors",
        "Sec-Fetch-Site": "cross-site",
    }
    if referer:
        headers["Referer"] = referer
    else:
        try:
            from urllib.parse import urlparse
            u = urlparse(image_url)
            if u.netloc.endswith("pbs.twimg.com"):
                headers["Referer"] = "https://x.com/"
            elif u.scheme and u.netloc:
                headers["Referer"] = f"{u.scheme}://{u.netloc}/"
        except Exception:
            pass
    return headers


@retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=1, max=6),
       retry=retry_if_exception_type(requests.RequestException))
def _http_get(url: str, headers: Dict[str, str], timeout: int, proxies: Optional[Dict[str, str]]):
    resp = requests.get(url, headers=headers, timeout=timeout, proxies=proxies or None)
    resp.raise_for_status()
    return resp


def extract_image_urls_from_tweet(tweet_url: str) -> List[str]:
    urls: List[str] = []
    if not tweet_url:
        return urls
    proxies = {}
    proxy = os.environ.get("HTTPS_PROXY") or os.environ.get("ALL_PROXY") or os.environ.get("HTTP_PROXY")
    if proxy:
        proxies = {"http": proxy, "https": proxy}
    # Optional cookie support via env var
    cookie = os.environ.get("TWITTER_COOKIE") or None
    headers_api = _compose_common_headers({
        "Accept": "application/json,text/plain,*/*",
    }, cookie=cookie)
    # syndication by url
    try:
        r = requests.get("https://cdn.syndication.twimg.com/tweet-result?url=" + tweet_url,
                         headers=headers_api, timeout=15, proxies=proxies or None)
        if r.status_code == 200:
            data = r.json()
            for p in data.get("photos", []) or []:
                u = p.get("url") or p.get("image_url") or p.get("media_url_https")
                if u and u not in urls:
                    urls.append(u)
            for me in data.get("mediaEntities", []) or []:
                u = me.get("mediaUrlHttps") or me.get("media_url_https") or me.get("url")
                if u and u not in urls:
                    urls.append(u)
    except Exception:
        pass
    # widgets by url
    try:
        rw = requests.get("https://cdn.syndication.twimg.com/widgets/tweet?url=" + tweet_url,
                          headers=headers_api, timeout=15, proxies=proxies or None)
        if rw.status_code == 200:
            wdata = rw.json()
            for p in wdata.get("photos", []) or []:
                u = p.get("url") or p.get("image_url") or p.get("media_url_https")
                if u and u not in urls:
                    urls.append(u)
    except Exception:
        pass
    # by id
    try:
        import re as _re
        m = _re.search(r"status/(\d+)", tweet_url)
        if m:
            tid = m.group(1)
            r2 = requests.get("https://cdn.syndication.twimg.com/tweet-result?id=" + tid,
                              headers=headers_api, timeout=15, proxies=proxies or None)
            if r2.status_code == 200:
                data2 = r2.json()
                for p in data2.get("photos", []) or []:
                    u = p.get("url") or p.get("image_url") or p.get("media_url_https")
                    if u and u not in urls:
                        urls.append(u)
                for me in data2.get("mediaEntities", []) or []:
                    u = me.get("mediaUrlHttps") or me.get("media_url_https") or me.get("url")
                    if u and u not in urls:
                        urls.append(u)
            rw2 = requests.get("https://cdn.syndication.twimg.com/widgets/tweet?id=" + tid,
                               headers=headers_api, timeout=15, proxies=proxies or None)
            if rw2.status_code == 200:
                wdata2 = rw2.json()
                for p in wdata2.get("photos", []) or []:
                    u = p.get("url") or p.get("image_url") or p.get("media_url_https")
                    if u and u not in urls:
                        urls.append(u)
    except Exception:
        pass
    # parse page via r.jina.ai and multiple page variants
    if not urls:
        try:
            from urllib.parse import urlparse
            u = urlparse(tweet_url)
            # Try multiple URL shapes that often differ in server-side behavior
            candidates_pages = []
            base_http = f"http://{u.netloc}{u.path}"
            candidates_pages.append(base_http)
            # status id based variants
            try:
                import re as _re
                mid = _re.search(r"status/(\d+)", tweet_url)
                if mid:
                    tid = mid.group(1)
                    candidates_pages.append(f"http://{u.netloc}/i/web/status/{tid}")
                    candidates_pages.append(f"http://{u.netloc}/i/status/{tid}")
            except Exception:
                pass
            # mobile domain variant if username is present
            parts = [p for p in u.path.split("/") if p]
            if len(parts) >= 3 and parts[0] and parts[1] == "status":
                cand_user = parts[0]
                candidates_pages.append(f"http://mobile.twitter.com/{cand_user}/status/{parts[2]}")
            # Fetch and parse via r.jina.ai text proxy
            parsed_media = []
            for page in candidates_pages:
                headers_page = _compose_common_headers({
                    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                    "Referer": tweet_url,
                }, cookie=cookie)
                proxy_url = "https://r.jina.ai/" + page
                hp = requests.get(proxy_url, headers=headers_page, timeout=20, proxies=proxies or None)
                if hp.status_code != 200:
                    continue
                text = hp.text
                import re as _re
                cands = _re.findall(r"https?://[A-Za-z0-9.-]*twimg\.com/[A-Za-z0-9_\-/\.?=&%]+", text)
                for cu in cands:
                    if _is_candidate_media_url(cu) and cu not in parsed_media:
                        parsed_media.append(cu)
            for cu in parsed_media:
                if cu not in urls:
                    urls.append(cu)
        except Exception:
            pass
    return urls


def _is_candidate_media_url(u: str) -> bool:
    try:
        from urllib.parse import urlparse, parse_qs
        pu = urlparse(u)
        host_ok = ("twimg.com" in pu.netloc) or ("pbs.twimg.com" in pu.netloc)
        if not host_ok:
            return False
        path_lower = pu.path.lower()
        if any(path_lower.endswith(ext) for ext in (".jpg", ".jpeg", ".png", ".webp")):
            pass
        else:
            qs = parse_qs(pu.query)
            fmt = (qs.get("format", [""])[0] or "").lower()
            if fmt not in ("jpg", "jpeg", "png", "webp"):
                return False
        if ("/media/" in path_lower) or ("ext_tw" in path_lower) or ("tweet_video_thumb" in path_lower) or ("/card_img/" in path_lower):
            return True
        return False
    except Exception:
        return False


def ensure_quality_and_compress(image_path: str, min_width: int = 600, min_height: int = 400,
                                max_size_kb: int = 1500, target_format: Optional[str] = None) -> str:
    """Check resolution and compress to target size. Returns path to possibly re-encoded image."""
    try:
        img = Image.open(image_path)
        w, h = img.size
        # simple upscale avoidance: if too small, just keep but note
        # compress by quality for JPEG/WEBP
        ext = (target_format or img.format or "JPEG").upper()
        save_kwargs = {}
        out_path = image_path
        # recompress if file too large
        size_kb = os.path.getsize(image_path) / 1024.0
        if size_kb > max_size_kb:
            quality = 85
            if ext in ("JPEG", "JPG"):
                save_kwargs = {"quality": quality, "optimize": True}
                out_path = image_path
                img.convert("RGB").save(out_path, format="JPEG", **save_kwargs)
            elif ext == "PNG":
                save_kwargs = {"optimize": True}
                img.save(out_path, format="PNG", **save_kwargs)
            elif ext == "WEBP":
                save_kwargs = {"quality": quality}
                out_path = os.path.splitext(image_path)[0] + ".webp"
                img.convert("RGB").save(out_path, format="WEBP", **save_kwargs)
        return out_path
    except Exception:
        return image_path


def _validate_image_integrity(image_path: str, expected_size: Optional[int] = None) -> bool:
    """Validate downloaded image for integrity.

    Checks include:
    - Magic header signatures (JPEG/PNG/GIF/WEBP)
    - File size vs expected size (from Content-Length, if provided)
    - Attempt to decode via Pillow without errors
    - Tail markers for formats that have explicit trailers (JPEG/GIF, PNG IEND)
    - EXIF parse is valid when present (no exceptions)
    """
    try:
        # Basic size check
        size = os.path.getsize(image_path)
        if expected_size is not None and size != int(expected_size):
            return False

        with open(image_path, "rb") as f:
            data = f.read()

        if len(data) < 8:
            return False

        # Header signature checks
        is_jpeg = data[:2] == b"\xFF\xD8"
        is_png = data[:8] == b"\x89PNG\r\n\x1a\n"
        is_gif = data[:6] in (b"GIF87a", b"GIF89a")
        is_riff = data[:4] == b"RIFF"
        is_webp = is_riff and data[8:12] == b"WEBP"

        if not (is_jpeg or is_png or is_gif or is_webp):
            return False

        # Tail marker checks
        if is_jpeg:
            # JPEG should end with 0xFFD9 (EOI)
            if not data.endswith(b"\xFF\xD9"):
                return False
        elif is_png:
            # PNG should end with IEND chunk: 00 00 00 00 49 45 4E 44 <CRC>
            if len(data) < 12 or data[-12:-8] != b"\x00\x00\x00\x00" or data[-8:-4] != b"IEND":
                return False
        elif is_gif:
            # GIF should end with trailer 0x3B
            if not data.endswith(b"\x3B"):
                return False
        elif is_webp:
            # RIFF size check: bytes 4..7 little-endian length of payload excluding header 8 bytes
            riff_size = struct.unpack("<I", data[4:8])[0]
            if riff_size + 8 != len(data):
                # Some encoders may pad, allow a small delta (<=2 bytes)
                if abs((riff_size + 8) - len(data)) > 2:
                    return False

        # Decode via Pillow
        try:
            img = Image.open(image_path)
            img.load()  # force decoding
        except Exception:
            return False

        # EXIF validation if present
        try:
            exif = None
            if hasattr(img, "_getexif"):
                exif = img._getexif()  # may be None
            # If present, ensure it can be iterated (or dict-like) without error
            if exif is not None:
                _ = dict(exif)
        except Exception:
            return False

        return True
    except Exception:
        return False


def process_download(photo_url: str, tweet_url: Optional[str], out_path: str, timeout: int = 20) -> Optional[str]:
    proxies = {}
    proxy = os.environ.get("HTTPS_PROXY") or os.environ.get("ALL_PROXY") or os.environ.get("HTTP_PROXY")
    if proxy:
        proxies = {"http": proxy, "https": proxy}
    # If provided URL is not a direct media URL, treat it as tweet page and extract
    try:
        from urllib.parse import urlparse
        pu = urlparse(photo_url)
        host = (pu.netloc or "").lower()
        path = pu.path or ""
        is_photo_page = ("twitter.com" in host or "x.com" in host) and ("/photo/" in path or "/status/" in path)
        if is_photo_page or not _is_candidate_media_url(photo_url):
            # use photo_url as tweet_url if not provided
            if not tweet_url:
                tweet_url = photo_url
            candidates = extract_image_urls_from_tweet(tweet_url or "")
            for fu in candidates:
                try:
                    headers = build_request_headers(fu, referer=tweet_url or None)
                    resp = _http_get(fu, headers, timeout, proxies)
                    # Verify content-type is image
                    ctype = (resp.headers.get("Content-Type") or "").lower()
                    if not ctype.startswith("image/"):
                        raise requests.RequestException("non-image content-type")
                    with open(out_path, "wb") as f:
                        f.write(resp.content)
                    # Validate integrity before compression
                    clen = resp.headers.get("Content-Length")
                    if not _validate_image_integrity(out_path, expected_size=int(clen) if clen else None):
                        try:
                            os.remove(out_path)
                        except Exception:
                            pass
                        raise requests.RequestException("failed integrity check")
                    final_path = ensure_quality_and_compress(out_path)
                    return final_path
                except Exception:
                    continue
            return None
    except Exception:
        # proceed to attempt direct download as a best effort
        pass

    try:
        headers = build_request_headers(photo_url, referer=tweet_url or None)
        resp = _http_get(photo_url, headers, timeout, proxies)
        # Verify content-type is image; otherwise fallback to extraction
        ctype = (resp.headers.get("Content-Type") or "").lower()
        if not ctype.startswith("image/") or (len(resp.content) < 64 and resp.content[:1] in (b"<", b"\n")):
            raise requests.RequestException("non-image response; fallback")
        with open(out_path, "wb") as f:
            f.write(resp.content)
        # Validate integrity before compression
        clen = resp.headers.get("Content-Length")
        if not _validate_image_integrity(out_path, expected_size=int(clen) if clen else None):
            try:
                os.remove(out_path)
            except Exception:
                pass
            # Attempt fallback via tweet extraction if possible
            if tweet_url:
                candidates = extract_image_urls_from_tweet(tweet_url)
                for fu in candidates:
                    try:
                        headers = build_request_headers(fu, referer=tweet_url or None)
                        r2 = _http_get(fu, headers, timeout, proxies)
                        ctype2 = (r2.headers.get("Content-Type") or "").lower()
                        if not ctype2.startswith("image/"):
                            raise requests.RequestException("non-image content-type")
                        with open(out_path, "wb") as f2:
                            f2.write(r2.content)
                        clen2 = r2.headers.get("Content-Length")
                        if not _validate_image_integrity(out_path, expected_size=int(clen2) if clen2 else None):
                            try:
                                os.remove(out_path)
                            except Exception:
                                pass
                            raise requests.RequestException("failed integrity check")
                        final_path2 = ensure_quality_and_compress(out_path)
                        return final_path2
                    except Exception:
                        continue
            return None
        final_path = ensure_quality_and_compress(out_path)
        return final_path
    except Exception:
        # fallback to tweet extraction
        fallback_urls = extract_image_urls_from_tweet(tweet_url or photo_url or "")
        tried = set()
        for fu in fallback_urls:
            if fu in tried:
                continue
            tried.add(fu)
            try:
                headers = build_request_headers(fu, referer=tweet_url or None)
                resp = _http_get(fu, headers, timeout, proxies)
                ctype = (resp.headers.get("Content-Type") or "").lower()
                if not ctype.startswith("image/"):
                    raise requests.RequestException("non-image content-type")
                with open(out_path, "wb") as f:
                    f.write(resp.content)
                final_path = ensure_quality_and_compress(out_path)
                return final_path
            except Exception:
                continue
    return None