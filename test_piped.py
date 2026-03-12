import requests

instances = [
    'https://pipedapi.kavin.rocks',
    'https://pipedapi.smnz.de',
    'https://pipedapi.adminforge.de',
    'https://api.piped.privacydev.net',
    'https://pipedapi.in.projectsegfau.lt'
]
video_id = 'LC1Bmflu5lg'

for inst in instances:
    print(f'Trying {inst}...')
    try:
        r = requests.get(f'{inst}/streams/{video_id}', timeout=10)
        if r.status_code == 200:
            data = r.json()
            audio_streams = data.get('audioStreams', [])
            if audio_streams:
                best = max(audio_streams, key=lambda x: x.get('bitrate', 0))
                print(f'  SUCCESS! Found audio stream: {best.get("url")[:50]}...')
            else:
                print('  No audio streams.')
        else:
            print(f'  HTTP {r.status_code}: {r.text[:100]}')
    except Exception as e:
        print('  Failed:', type(e).__name__)
