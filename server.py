import os
import time
import random
import threading
import queue
from flask import Flask, Response, request, render_template_string

app = Flask(__name__)

# Konfigurasi Path
BASE_DIR = os.getcwd()
SCRIPTS_DIR = os.path.join(BASE_DIR, "scripts")
FRAMES_ROOT = os.path.join(BASE_DIR, "frames")

# ANSI Helper
COLORS = ["\033[31m", "\033[32m", "\033[33m", "\033[34m", "\033[35m", "\033[36m", "\033[37m"]
RESET = "\033[0m"
CLEAR_CODE = "\033[2J\033[3J\033[H"

@app.route("/<name>")
def serve_script(name):
    script_path = os.path.join(SCRIPTS_DIR, name)
    # Folder frame: parrot.live-frames
    frame_folder = os.path.join(FRAMES_ROOT, f"{name}-frames")
    ua = request.headers.get('User-Agent', '').lower()
    if not os.path.isfile(script_path):
        return f"Error: Script '{name}' not found in {SCRIPTS_DIR}", 404

    # Cek Curl vs Browser
# Di dalam fungsi serve_script(name) pada server.py
    if "curl" not in ua and not request.args.get('raw'):
        return render_template_string("""
            <!DOCTYPE html>
            <html lang="id">
            <head>
                <meta charset="UTF-8">
                <title>Terminal Live - {{ name }}</title>
                <link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/xterm@5.3.0/css/xterm.min.css">
                <script src="https://cdn.jsdelivr.net/npm/xterm@5.3.0/lib/xterm.min.js"></script>
                <script src="https://cdn.jsdelivr.net/npm/xterm-addon-fit@0.8.0/lib/xterm-addon-fit.min.js"></script>
                <style>
                    body { 
                        background: #000; 
                        margin: 0; 
                        display: flex; 
                        height: 100vh; 
                        width: 100vw; 
                        overflow: hidden; 
                    }
                    #terminal-container { 
                        width: 100%; 
                        height: 100%; 
                    }
                </style>
            </head>
            <body>
                <div id="terminal-container"></div>
                <script>
                    // Inisialisasi Terminal
                    const term = new Terminal({
                        cursorBlink: true,
                        theme: { background: '#000000' },
                        fontSize: 20, // Nanti akan di-fit otomatis
                        fontFamily: 'Courier New, monospace',
                        convertEol: true
                    });
                    
                    const fitAddon = new FitAddon.FitAddon();
                    term.loadAddon(fitAddon);
                    term.open(document.getElementById('terminal-container'));
                    fitAddon.fit();

                    // Agar ukuran tetap maksimal saat browser di-resize
                    window.onresize = () => fitAddon.fit();

                    async function stream() {
                        const params = window.location.search;
                        const url = window.location.pathname + "?raw=1" + params.replace('?', '&');
                        
                        try {
                            const res = await fetch(url);
                            const reader = res.body.getReader();
                            const decoder = new TextDecoder();

                            while (true) {
                                const { value, done } = await reader.read();
                                if (done) break;
                                
                                let chunk = decoder.decode(value);
                                // xterm.js butuh karakter ESC asli, bukan string "\\033"
                                // Kita kembalikan string literal ke karakter kontrol asli
                                let rawChunk = chunk.replace(/\\\\033|\\\\x1b/g, '\\x1b');
                                
                                term.write(rawChunk);
                            }
                        } catch (e) {
                            term.write('\\r\\n[Connection Error]: ' + e);
                        }
                    }

                    stream();
                </script>
            </body>
            </html>
        """, name=name)
    all_params = request.args.to_dict()
    def generate():
        q = queue.Queue(maxsize=5)
        stop_event = threading.Event()
        # Fungsi yang akan diberikan ke dalam script .live
        def custom_print(*args):
            if stop_event.is_set(): return
            text = " ".join(map(str, args))
            # Pewarnaan otomatis tiap baris (seperti color.sh)
            formatted = f"{random.choice(COLORS)}{text}{RESET}\n"
            try:
                q.put(formatted, timeout=1)
            except queue.Full: pass

        def clear_screen():
            if not stop_event.is_set():
                q.put(CLEAR_CODE)

        def run_script():
            try:
                # Masuk ke folder frames spesifik
                if os.path.exists(frame_folder):
                    os.chdir(frame_folder)
                else:
                    os.chdir(FRAMES_ROOT)

                with open(script_path, "r") as f:
                    code = f.read()
                
                # Environment Python untuk script .live
                exec_globals = {
                    "print": custom_print,
                    "clear": clear_screen,
                    "time": time,
                    "os": os,
                    "random": random,
                    "is_stopped": stop_event.is_set,
                    "getcwd": os.getcwd
                }
                exec_globals.update(all_params)
                exec(code, exec_globals)
            except Exception as e:
                q.put(f"\n[Script Error]: {e}\n")
            finally:
                stop_event.set()

        # Jalankan script di thread terpisah
        t = threading.Thread(target=run_script)
        t.daemon = True
        t.start()

        try:
            while not stop_event.is_set():
                try:
                    yield q.get(timeout=0.2)
                except queue.Empty:
                    continue
        except (GeneratorExit, ConnectionResetError):
            # Berhenti jika user tutup koneksi (Ctrl+C di curl)
            stop_event.set()
        finally:
            stop_event.set()

    return Response(generate(), mimetype="text/plain")

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8000, threaded=True)

