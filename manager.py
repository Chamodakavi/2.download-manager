import os
import time
import socket
import requests
import gdown
import shutil
import subprocess
from datetime import datetime, timedelta
from urllib.parse import urlparse, urlunparse, parse_qs, urlencode
from requests.exceptions import RequestException
import threading
import re
import urllib.parse
from playwright.sync_api import sync_playwright

CHUNK_SIZE = 8192
MAX_RETRIES = 2
pause_flag = threading.Event()
pause_flag.set()  

def toggle_pause():
    if pause_flag.is_set():
        pause_flag.clear()  
        print("Downloads paused")
    else:
        pause_flag.set()    
        print("Downloads resumed")

def is_network_available():
    try:
        socket.create_connection(("1.1.1.1", 53), timeout=2)
        return True
    except OSError:
        return False

def clean_url(url):
    parsed = urlparse(url)
    query = {k: v for k, v in parse_qs(parsed.query).items() if not k.startswith("utm_")}
    parsed = parsed._replace(query=urlencode(query, doseq=True))
    return urlunparse(parsed)

def validate_url(url):
    try:
        r = requests.head(url, allow_redirects=True, timeout=5)
        if r.status_code == 200 and 'Content-Length' in r.headers:
            return int(r.headers['Content-Length'])
            
        r = requests.get(url, stream=True, allow_redirects=True, timeout=5)
        if r.status_code == 200:
            if 'Content-Length' in r.headers:
                return int(r.headers['Content-Length'])
            else:
                return -1  
    except:
        pass
    return None

def resume_supported(url):
    try:
        r = requests.head(url, timeout=5)
        return 'bytes' in r.headers.get('Accept-Ranges', '')
    except:
        return False

def resolve_landing_page(url, progress_callback=None):
    parsed_path = urlparse(url).path.lower()
    if any(parsed_path.endswith(ext) for ext in ['.zip', '.rar', '.mp4', '.mkv', '.pdf', '.exe', '.torrent']):
        return url

    print(f"[Resolver] Processing potential landing page layout: {url}")
    if progress_callback:
        progress_callback("Resolving Dynamic Page...", 0, "Extracting true download resource link...")

    resolved_url = url
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page()
            page.goto(url, wait_until="domcontentloaded", timeout=30000)
            page.wait_for_timeout(2000)  
            
            selectors = [
                "a[href*='download']", 
                "button:has-text('Download')", 
                "a:has-text('Download')",
                "[class*='download']", 
                "[id*='download']",
                "a.btn-primary",
                "div[role='button']:has-text('Download')"
            ]
            
            for selector in selectors:
                try:
                    if page.is_visible(selector):
                        element = page.locator(selector).first
                        href = element.get_attribute("href")
                        
                        if href and href.startswith("http") and not any(x in href for x in ["/login", "/register"]):
                            resolved_url = href
                            break
                        
                        with page.expect_download(timeout=7000) as download_info:
                            element.click()
                        download = download_info.value
                        resolved_url = download.url
                        break
                except Exception:
                    continue
            browser.close()
    except Exception as e:
        print(f"[Resolver Warning] Playwright fallback: {e}")
        
    return resolved_url

def download_file(url, full_save_path, expected_size, progress_callback=None, cancel_event=None):
    filename = os.path.basename(full_save_path)
    attempt = 0
    while attempt <= MAX_RETRIES:
        if cancel_event and cancel_event.is_set():
            return False

        if not is_network_available():
            if progress_callback:
                progress_callback(filename, 0, "Network unavailable, waiting...")
            time.sleep(10)
            continue

        headers = {}
        mode = 'wb'
        downloaded = 0

        if os.path.exists(full_save_path) and expected_size != -1:
            downloaded = os.path.getsize(full_save_path)
            if downloaded == expected_size:
                if progress_callback:
                    progress_callback(filename, 100, f"100% | Completed")
                return True
            elif resume_supported(url):
                headers['Range'] = f'bytes={downloaded}-'
                mode = 'ab'

        try:
            with requests.get(url, headers=headers, stream=True, timeout=10) as r:
                r.raise_for_status()
                
                total_to_download = expected_size
                if 'Content-Range' in r.headers:
                    content_range = r.headers['Content-Range']
                    total_to_download = int(content_range.split('/')[-1])

                with open(full_save_path, mode) as f:
                    downloaded_bytes = downloaded
                    start_time = time.time()
                    bytes_since_start = 0

                    for chunk in r.iter_content(chunk_size=CHUNK_SIZE):
                        if cancel_event and cancel_event.is_set():
                            return False
                        
                        pause_flag.wait()  
                        
                        if chunk:
                            f.write(chunk)
                            downloaded_bytes += len(chunk)
                            bytes_since_start += len(chunk)
                            
                            if progress_callback:
                                elapsed = time.time() - start_time
                                speed = bytes_since_start / elapsed if elapsed > 0 else 0
                                speed_mb = speed / (1024 * 1024)
                                downloaded_mb = downloaded_bytes / (1024 * 1024)
                                
                                if total_to_download != -1:
                                    total_mb = total_to_download / (1024 * 1024)
                                    percent = int(downloaded_bytes * 100 / total_to_download)
                                    size_str = f"{downloaded_mb/1024:.2f} GB / {total_mb/1024:.2f} GB" if total_mb > 1024 else f"{downloaded_mb:.1f} MB / {total_mb:.1f} MB"
                                    stats = f"{size_str} | Speed: {speed_mb:.2f} MB/s"
                                    progress_callback(filename, percent, stats)
                                else:
                                    percent = 50  
                                    stats = f"{downloaded_mb:.1f} MB downloaded | Speed: {speed_mb:.2f} MB/s"
                                    progress_callback(filename, percent, stats)
            
            if total_to_download == -1 or os.path.getsize(full_save_path) == total_to_download:
                if progress_callback:
                    progress_callback(filename, 100, "Finished")
                return True
        except RequestException as e:
            print(f"Download error: {e}")
        attempt += 1
    return False

def is_google_drive_link(url):
    return "drive.google.com" in url or "usercontent.google.com" in url

def get_drive_file_id(url):
    if "id=" in url:
        return url.split("id=")[-1].split("&")[0]
    elif "file/d/" in url:
        return url.split("file/d/")[-1].split("/")[0]
    return None

def download_from_google_drive(url, download_path, progress_callback=None, cancel_event=None):
    file_id = get_drive_file_id(url)
    if not file_id:
        return False
    try:
        if progress_callback:
            progress_callback("Google Drive Download", 50, "Downloading via gdown...")
        gdown.download(id=file_id, output=download_path, quiet=False)
        if progress_callback:
            progress_callback("Google Drive Download", 100, "Finished")
        return True
    except Exception as e:
        return False

def is_torrent_link(url):
    return url.lower().endswith(".torrent") or url.startswith("magnet:?")

def parse_aria2_progress(line):
    pattern = r"\[#\w+\s+[\d\.]+\w+/[\d\.]+\w+\((\d+)%\)"
    match = re.search(pattern, line)
    if match:
        return int(match.group(1))
    return None

def download_torrent(url, download_path, progress_callback=None, cancel_event=None):
    if not shutil.which("aria2c"):
        if progress_callback:
            progress_callback("aria2c not found", 0, "Install aria2c to download torrents")
        return False

    process = subprocess.Popen(
        ["aria2c", "--dir", download_path, "--enable-color=false", "--console-log-level=info", "--show-console-readout=false", url],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
    )

    for line in process.stdout:
        if cancel_event and cancel_event.is_set():
            process.terminate()
            if progress_callback:
                progress_callback("Cancelled", 0, "Torrent cancelled")
            break
        line = line.strip()
        percent = parse_aria2_progress(line)
        if percent is not None and progress_callback:
            speed_match = re.search(r"DL:([\d\.]+\w+)", line)
            speed_str = f"Speed: {speed_match.group(1)}" if speed_match else "Downloading..."
            progress_callback("Torrent Download", percent, speed_str)

    process.wait()
    return process.returncode == 0

def download_all_links(start_hour, start_minute, end_hour, end_minute, auto_schedule, download_path, progress_callback=None, cancel_event=None):
    if not os.path.exists("links.txt"):
        return

    with open("links.txt") as f:
        raw_links = [line.strip() for line in f if line.strip()]
    links = list({clean_url(link) for link in raw_links})

    if not os.path.exists(download_path):
        os.makedirs(download_path)

    for link in links:
        if cancel_event and cancel_event.is_set():
            return

        if is_torrent_link(link):
            download_torrent(link, download_path, progress_callback=progress_callback, cancel_event=cancel_event)
            continue

        if is_google_drive_link(link):
            download_from_google_drive(link, download_path, progress_callback=progress_callback, cancel_event=cancel_event)
            continue

        direct_url = resolve_landing_page(link, progress_callback)

        if cancel_event and cancel_event.is_set():
            return

        expected_size = validate_url(direct_url)
        if expected_size is None:
            if progress_callback:
                progress_callback("Link Error", 0, "Cannot validate file layout size")
            continue

        raw_filename = os.path.basename(urlparse(direct_url).path) or "downloaded_file"
        filename = urllib.parse.unquote(raw_filename).split("?")[0]
        filename = re.sub(r'^\d+-', '', filename)
        
        if "." not in filename:
            filename += ".zip"

        full_save_path = os.path.join(download_path, filename)
        download_file(direct_url, full_save_path, expected_size, progress_callback, cancel_event)