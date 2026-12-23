"""Start the dashboard without interfering with older local servers."""
import os
import socket
import threading
import time
import webbrowser
from urllib.request import build_opener, ProxyHandler

import uvicorn


def open_dashboard(url):
    client = build_opener(ProxyHandler({}))
    for _ in range(100):
        try:
            with client.open(url, timeout=1) as response:
                if b'AquaTrace' in response.read():
                    print('AquaTrace is ready at', url, flush=True)
                    webbrowser.open(url)
                    return
        except OSError:
            pass
        time.sleep(.25)


if __name__ == '__main__':
    from api import app, openrouter_key
    chat = os.getenv('OCEAN_TRACE_OPEN_CHAT') == '1'
    if chat:
        print('OpenRouter key loaded.' if openrouter_key() else 'No OpenRouter key configured.', flush=True)
    with socket.socket() as sock:
        port = int(os.environ.get('OCEAN_TRACE_PORT', '8001'))
        for candidate in (port, port+1, 0):
            try:
                sock.bind(('127.0.0.1', candidate))
                break
            except OSError as exc:
                import errno
                if exc.errno != errno.EADDRINUSE or not candidate:
                    raise
        url = 'http://127.0.0.1:%d/' % sock.getsockname()[1]
        if chat:
            url += 'assistant'
        threading.Thread(target=open_dashboard, args=(url,), daemon=True).start()
        uvicorn.Server(uvicorn.Config(app, host='127.0.0.1', port=sock.getsockname()[1])).run(sockets=[sock])
