import requests

SESSION = requests.Session()
SESSION.headers.update({"User-Agent": "NCAABResearchEngine/0.1 (research; contact repo owner)"})

def get_json(url, *, params=None, headers=None, timeout=25):
    response = SESSION.get(url, params=params, headers=headers, timeout=timeout)
    response.raise_for_status()
    return response.json()

def get_text(url, *, timeout=30):
    response = SESSION.get(url, timeout=timeout)
    response.raise_for_status()
    return response.text
