import socket
import requests
import urllib.request
import json
import ssl

def _resolve_doh_ip(hostname):
    req = urllib.request.Request(
        f"https://cloudflare-dns.com/dns-query?name={hostname}&type=A",
        headers={"accept": "application/dns-json"}
    )
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    with urllib.request.urlopen(req, context=ctx, timeout=5) as response:
        data = json.loads(response.read().decode())
        for ans in data.get("Answer", []):
            if ans["type"] == 1:
                return ans["data"]
    return None

def test_dns_patch():
    hostname = "api.cobalt.tools"
    ip = _resolve_doh_ip(hostname)
    print(f"Resolved {hostname} -> {ip}")

    # Monkey patch socket
    _orig_getaddrinfo = socket.getaddrinfo
    def patched_getaddrinfo(host, port, family=0, type=0, proto=0, flags=0):
        if host == hostname:
            return [(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, '', (ip, port))]
        return _orig_getaddrinfo(host, port, family, type, proto, flags)
    
    socket.getaddrinfo = patched_getaddrinfo

    headers = {
        "Accept": "application/json",
        "Content-Type": "application/json",
        "Origin": "https://cobalt.tools",
        "Referer": "https://cobalt.tools/",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0.0.0 Safari/537.36",
    }
    payload = {"url": "https://youtu.be/LC1Bmflu5lg", "isAudioOnly": True, "aFormat": "mp3"}

    try:
        # requests now sees the hostname, sends correct SNI, but uses IP under the hood!
        resp = requests.post(f"https://{hostname}/api/json", json=payload, headers=headers)
        print("Status Code:", resp.status_code)
        print("Response:", resp.json())
    except Exception as e:
        print("Error:", e)
    finally:
        socket.getaddrinfo = _orig_getaddrinfo

if __name__ == "__main__":
    test_dns_patch()
