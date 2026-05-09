#!/usr/bin/env python3
"""
Extract YouTube cookies from a running Chrome instance via CDP.

Usage:
    python extract_cookies.py --port 9223 --output cookies.txt --domain youtube.com

Requirements:
    pip install websocket-client
"""

import argparse
import json
import sys
import time
import urllib.request


def check_cdp(port: int) -> bool:
    """Verify CDP is reachable on the given port."""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version", timeout=5) as resp:
            data = json.loads(resp.read())
            print(f"  Browser: {data.get('Browser', 'unknown')}")
            return True
    except Exception as e:
        print(f"  CDP not reachable: {e}")
        return False


def get_page_ws_url(port: int) -> str | None:
    """Get the WebSocket URL for the first page target."""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/json", timeout=5) as resp:
            targets = json.loads(resp.read())
        for t in targets:
            if t.get("type") == "page":
                return t.get("webSocketDebuggerUrl")
    except Exception:
        pass
    return None


def extract_cookies(port: int, domain: str) -> list[dict]:
    """Connect to CDP, navigate to domain, and extract cookies."""
    try:
        from websocket import create_connection, WebSocketException
    except ImportError:
        print("ERROR: websocket-client not installed. Run: pip install websocket-client")
        sys.exit(1)

    ws_url = get_page_ws_url(port)
    if not ws_url:
        print("ERROR: No page target found in CDP. Is Chrome running with the right profile?")
        sys.exit(1)

    print(f"Connecting to CDP WebSocket: {ws_url[:60]}...")
    try:
        ws = create_connection(ws_url, timeout=10)
    except WebSocketException as e:
        print(f"ERROR: WebSocket connection failed: {e}")
        print("  Try restarting Chrome with --remote-allow-origins=*")
        sys.exit(1)

    # Navigate to domain to populate cookie jar
    print(f"Navigating to https://www.{domain} ...")
    nav_cmd = json.dumps({
        "id": 1,
        "method": "Page.navigate",
        "params": {"url": f"https://www.{domain}"}
    })
    ws.send(nav_cmd)
    result = ws.recv()
    nav_data = json.loads(result)
    if "error" in nav_data:
        print(f"  Navigation error: {nav_data['error']}")
    else:
        print(f"  Navigation OK")

    # Wait for page to load
    time.sleep(3)

    # Get cookies
    print(f"Extracting cookies for {domain} ...")
    cookie_cmd = json.dumps({
        "id": 2,
        "method": "Network.getCookies",
        "params": {"urls": [f"https://www.{domain}", f"https://.{domain}"]}
    })
    ws.send(cookie_cmd)
    result = ws.recv()
    ws.close()

    cookie_data = json.loads(result)
    cookies = cookie_data.get("result", {}).get("cookies", [])
    print(f"  Found {len(cookies)} cookies")
    return cookies


def convert_to_netscape(cookies: list[dict], output_path: str):
    """Convert CDP cookie dicts to Netscape format and write to file."""
    lines = [
        "# Netscape HTTP Cookie File",
        "# Extracted via Chrome CDP by youtube-downloader skill",
        "# Generated: " + time.strftime("%Y-%m-%d %H:%M:%S"),
        ""
    ]

    for c in cookies:
        domain = c.get("domain", "")
        include_sub = "TRUE" if domain.startswith(".") else "FALSE"
        path = c.get("path", "/")
        secure = "TRUE" if c.get("secure", False) else "FALSE"
        expires = int(c.get("expires", 0)) if c.get("expires") else 0
        name = c.get("name", "")
        value = c.get("value", "")

        lines.append(f"{domain}\t{include_sub}\t{path}\t{secure}\t{expires}\t{name}\t{value}")

    with open(output_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))

    print(f"Saved {len(cookies)} cookies to {output_path}")


def main():
    parser = argparse.ArgumentParser(description="Extract cookies from Chrome via CDP")
    parser.add_argument("--port", type=int, default=9223, help="Chrome CDP port (default: 9223)")
    parser.add_argument("--output", "-o", required=True, help="Output file path (Netscape format)")
    parser.add_argument("--domain", "-d", default="youtube.com", help="Domain to extract cookies for")
    args = parser.parse_args()

    print(f"YouTube Cookie Extractor (CDP)")
    print(f"  Domain: {args.domain}")
    print(f"  CDP Port: {args.port}")
    print()

    # Step 1: Check CDP
    print("[1/3] Checking CDP connection...")
    if not check_cdp(args.port):
        print("\nChrome is not running with remote debugging enabled.")
        print("Launch Chrome with:")
        print(f'  chrome --remote-debugging-port={args.port} --remote-allow-origins=*')
        sys.exit(1)

    # Step 2: Extract cookies
    print("\n[2/3] Extracting cookies...")
    cookies = extract_cookies(args.port, args.domain)

    if not cookies:
        print("No cookies found! The Chrome profile may not be logged into YouTube.")
        sys.exit(1)

    # Check for auth cookies
    auth_cookies = ["SAPISID", "HSID", "SSID", "LOGIN_INFO", "SIDCC"]
    found_auth = [c["name"] for c in cookies if c["name"] in auth_cookies]
    if found_auth:
        print(f"  Auth cookies present: {', '.join(found_auth)}")
    else:
        print("  WARNING: No auth cookies found! Download may fail.")

    # Step 3: Save Netscape format
    print("\n[3/3] Saving Netscape format...")
    convert_to_netscape(cookies, args.output)

    print(f"\nReady! Use with yt-dlp:")
    print(f"  yt-dlp URL --cookies {args.output}")


if __name__ == "__main__":
    main()
