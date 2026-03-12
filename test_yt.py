import requests

def test_cobalt():
    instances = [
        'https://api.cobalt.tools',
        'https://co.wuk.sh',
        'https://cobalt.q-m.info',
        'https://cobalt-api.kwiatekit.com',
        'https://api.cobalt.kwiatekit.com',
    ]

    headers = {
        'Accept': 'application/json',
        'Content-Type': 'application/json',
        'User-Agent': 'Mozilla/5.0'
    }
    payload = {
        'url': 'https://youtu.be/LC1Bmflu5lg',
        'videoQuality': 'audio'
    }

    for inst in instances:
        print(f"Testing {inst}...")
        try:
            r = requests.post(inst + "/", json=payload, headers=headers, timeout=5)
            print("  Status:", r.status_code)
            print("  Response:", r.text[:200])
        except Exception as e:
            print("  Failed:", type(e).__name__)

def test_pytubefix():
    print("\nTesting pytubefix...")
    try:
        from pytubefix import YouTube
        yt = YouTube('https://youtu.be/LC1Bmflu5lg', client='WEB', use_po_token=True)
        print("  pytubefix success! Title:", yt.title)
    except Exception as e:
        print("  pytubefix error:", e)

test_cobalt()
test_pytubefix()
