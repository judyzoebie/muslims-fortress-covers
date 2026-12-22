"""Posts the Instagram Reels queued in publish/instagram.json (this public repo, so GitHub Actions minutes are free).
Each item: {"id", "publish_at": "DD/MM/YYYY HH:MM" (GST), "status": "ready"}. Video: videos/<id>.mp4, cover: <id>.jpg (if present),
caption: captions/<id>.txt - all public in this repo. Instagram fetches the video by its link (the only way that works for full
Reels), the container is made ahead of time and published at publish_at. An item missed by more than 12 hours is never posted
late on its own. Secrets: IG_USER_ID, IG_ACCESS_TOKEN.
Usage: python3 tools/ig_post.py [--check | --ids]"""
import datetime as dt, json, os, sys, time
import requests

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
QUEUE = os.path.join(ROOT, 'publish', 'instagram.json')
RAW = 'https://raw.githubusercontent.com/judyzoebie/muslims-fortress-covers/main'
G = 'https://graph.facebook.com/v21.0'
GST = dt.timezone(dt.timedelta(hours=4))
WINDOW, MAX_PER_RUN = 3, 3


def when(it):
    return dt.datetime.strptime(it['publish_at'], '%d/%m/%Y %H:%M').replace(tzinfo=GST)


def due(q):
    now = dt.datetime.now(GST)
    return sorted([it for it in q['items'] if it.get('status') == 'ready'
                   and now - dt.timedelta(hours=12) <= when(it) <= now + dt.timedelta(hours=WINDOW)], key=when)[:MAX_PER_RUN]


def api(method, path, **params):
    r = requests.request(method, f'{G}/{path}', params={**params, 'access_token': os.environ['IG_ACCESS_TOKEN']}, timeout=120)
    j = r.json()
    if r.status_code >= 400 or 'error' in j:
        raise RuntimeError(f"{path}: {j.get('error', {}).get('message', r.text)[:300]}")
    return j


def container(ep):
    video = f'{RAW}/videos/{ep}.mp4'
    if requests.head(video, timeout=30).status_code != 200:
        raise RuntimeError(f'videos/{ep}.mp4 is not in the covers repo')
    cap = open(os.path.join(ROOT, 'captions', f'{ep}.txt'), encoding='utf-8').read().strip()[:2200]
    params = dict(media_type='REELS', video_url=video, caption=cap, share_to_feed='true')
    cover = f'{RAW}/{ep}.jpg'
    if requests.head(cover, timeout=30).status_code == 200:
        params['cover_url'] = cover
    c = api('POST', f"{os.environ['IG_USER_ID']}/media", **params)
    for _ in range(90):
        st = api('GET', c['id'], fields='status_code,status')
        if st.get('status_code') == 'FINISHED':
            return c['id']
        if st.get('status_code') in ('ERROR', 'EXPIRED'):
            raise RuntimeError(f"processing: {st.get('status')}")
        time.sleep(10)
    raise RuntimeError('processing did not finish in 15 minutes')


def main():
    if sys.argv[1:] == ['--check']:
        print('Instagram login OK: @' + api('GET', os.environ['IG_USER_ID'], fields='username').get('username', '?'))
        return
    q = json.load(open(QUEUE, encoding='utf-8'))
    items = due(q)
    if sys.argv[1:] == ['--ids']:
        print(' '.join(it['id'] for it in items)); return
    ready = []
    for it in items:
        log = it.setdefault('log', [])
        try:
            it['container'] = container(it['id']); log.append(f"container {it['container']}"); ready.append(it)
        except Exception as e:                            # noqa: BLE001
            it['status'] = 'failed'; log.append(f'failed: {e}'); print(f"{it['id']}: failed: {e}")
    for it in ready:
        wait = (when(it) - dt.datetime.now(GST)).total_seconds()
        if wait > 0:
            print(f"{it['id']}: waiting {wait / 60:.0f} min for {it['publish_at']} GST", flush=True); time.sleep(wait)
        try:
            m = api('POST', f"{os.environ['IG_USER_ID']}/media_publish", creation_id=it['container'])
            link = api('GET', m['id'], fields='permalink').get('permalink', '')
            it.update(status='published', media_id=m['id'], permalink=link, published=dt.datetime.now(GST).strftime('%d/%m/%Y %H:%M GST'))
            it['log'].append(f'published: {link}'); print(f"{it['id']}: published {link}", flush=True)
        except Exception as e:                            # noqa: BLE001
            it['status'] = 'failed'; it['log'].append(f'publish failed: {e}'); print(f"{it['id']}: publish failed: {e}")
        save(q)
    save(q)


def save(q):
    json.dump(q, open(QUEUE, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    open(QUEUE, 'a').write('\n')


if __name__ == '__main__':
    main()
