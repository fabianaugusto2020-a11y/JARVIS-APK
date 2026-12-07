import os, re

H = os.path.expanduser("~")
P = os.environ.get("PREFIX", "/data/data/com.termux/files/usr")
RUTA = H + "/jarvis.py"
s = open(RUTA, encoding="utf-8").read()


def reemplazar_def(s, nombre, nuevo):
    pat = re.compile(r"^def " + nombre + r"\(.*?(?=^def |\Z)", re.S | re.M)
    if not pat.search(s):
        print("NO ENCONTRADO: def", nombre)
        raise SystemExit(1)
    return pat.sub(lambda m: nuevo.strip("\n") + "\n\n\n", s, count=1)


GEMINI = r"""
def gemini(contents, system=None, solo_json=False):
    global SIN_PENSAR
    for modelo in MODELOS:
        if bloqueado.get(modelo, 0) > time.time():
            continue
        for _ in range(2):
            cuerpo = {"contents": contents}
            if system:
                cuerpo["system_instruction"] = {"parts": [{"text": system}]}
            gc = {}
            if solo_json:
                gc["responseMimeType"] = "application/json"
            if SIN_PENSAR:
                gc["thinkingConfig"] = {"thinkingBudget": 0}
            if gc:
                cuerpo["generationConfig"] = gc
            try:
                r = S.post(BASE + modelo + ":generateContent", timeout=(5, 15),
                           headers={"x-goog-api-key": KEY}, json=cuerpo)
                d = r.json()
                if "candidates" in d:
                    return d["candidates"][0]["content"]["parts"][0]["text"].strip()
                err = d.get("error", {})
                cod = err.get("code")
                if cod == 400 and SIN_PENSAR:
                    SIN_PENSAR = False
                    continue
                if cod == 429:
                    dia = "PerDay" in json.dumps(err)
                    bloqueado[modelo] = time.time() + (3600 if dia else 45)
                elif cod == 404:
                    bloqueado[modelo] = time.time() + 86400
                print("Fallo", modelo, str(err.get("message", d))[:60])
                break
            except requests.exceptions.ReadTimeout:
                print("Fallo", modelo, "tardó demasiado")
                break
            except Exception as e:
                print("Fallo", modelo, str(e)[:60])
                continue
    return None
"""

PREPARAR = r"""
def preparar(ruta):
    r = subprocess.run(["ffmpeg", "-y", "-i", ruta, "-af", "volumedetect",
                        "-ar", "16000", "-ac", "1", "-c:a", "libmp3lame", "-b:a", "32k", WAV],
                       capture_output=True, text=True)
    m = re.search(r"max_volume: (-?[\d.]+) dB", r.stderr)
    if not m or float(m.group(1)) < UMBRAL:
        return None
    print("  [pico %s dB]" % m.group(1))
    with open(WAV, "rb") as f:
        return base64.b64encode(f.read()).decode()
"""

LIMPIAR = r"""
def limpiar(t, n=90):
    t = re.sub(r"https?://\S+|www\.\S+", "", t or "")
    t = re.sub(r"[^\w\s.,:;¿?¡!()%$+@-]", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    if len(t) > n:
        t = t[:n].rsplit(" ", 1)[0]
    return t
"""

MENSAJES = r"""
def leer_mensajes():
    items = []
    try:
        out = subprocess.run(["termux-notification-list"], capture_output=True,
                             text=True, timeout=8).stdout
        vistos = set()
        for n in json.loads(out):
            pkg = (n.get("packageName") or "").lower()
            if any(k in pkg for k in ("whatsapp", "messaging", "mms", "telegram",
                                      "messenger", "discord", "instagram", "sms")):
                titulo = limpiar(n.get("title"), 30)
                cont = limpiar(n.get("content"))
                if cont and not re.match(r"^\d+ (mensajes|messages)", cont) and titulo not in vistos:
                    vistos.add(titulo)
                    items.append((0, (titulo + ": " + cont) if titulo else cont))
    except subprocess.TimeoutExpired:
        print("Notificaciones: sin respuesta")
    except Exception as e:
        print("Notificaciones:", str(e)[:60])
    try:
        out = subprocess.run(["termux-sms-list", "-l", "5", "-t", "inbox"],
                             capture_output=True, text=True, timeout=10).stdout
        for m in json.loads(out):
            if not m.get("read", True):
                numero = re.sub(r"\D", "", str(m.get("number") or ""))
                quien = limpiar(str(m.get("sender") or m.get("number") or ""), 25)
                items.append((1 if len(numero) <= 6 else 0,
                              "SMS de %s: %s" % (quien, limpiar(m.get("body")))))
    except Exception as e:
        print("SMS:", str(e)[:60])
    if not items:
        return "No tiene mensajes nuevos, señor."
    items.sort(key=lambda x: x[0])
    textos = [t for _, t in items]
    n = len(textos)
    resp = "Tiene %d mensaje%s. " % (n, "" if n == 1 else "s") + ". ".join(textos[:3])
    if n > 3:
        resp += ". Y %d más." % (n - 3)
    return resp
"""

CALENTAR = r"""
def calentar():
    try:
        r = S.get("https://generativelanguage.googleapis.com/v1beta/models?pageSize=200",
                  headers={"x-goog-api-key": KEY}, timeout=10)
        extra = []
        for m in r.json().get("models", []):
            n = m.get("name", "").replace("models/", "")
            if ("flash" in n and "generateContent" in m.get("supportedGenerationMethods", [])
                    and n not in MODELOS
                    and not any(x in n for x in ("image", "tts", "live", "audio", "preview", "exp",
                                                 "thinking", "latest", "robotics", "computer", "native"))):
                extra.append(n)
        extra.sort(reverse=True)
        extra.sort(key=lambda n: "lite" not in n)
        MODELOS.extend(extra[:3])
    except Exception:
        pass
"""

# ---------- 1) arreglos de jarvis.py ----------
if "UMBRAL =" not in s:
    s, k = re.subn(r"^(VENTANA = \d+\n)", r"\1UMBRAL = -25\nbloqueado = {}\n", s, count=1, flags=re.M)
    if not k:
        print("NO ENCONTRADO: VENTANA")
        raise SystemExit(1)
s = reemplazar_def(s, "gemini", GEMINI)
s = reemplazar_def(s, "preparar", PREPARAR)
s = reemplazar_def(s, "leer_mensajes", MENSAJES)
s = reemplazar_def(s, "calentar", CALENTAR)
if "def limpiar(" in s:
    s = reemplazar_def(s, "limpiar", LIMPIAR)
else:
    s = s.replace("def leer_mensajes(", LIMPIAR.strip("\n") + "\n\n\ndef leer_mensajes(", 1)
viejo = '"Temporizador de %d minutos en marcha, señor." % round(seg / 60)'
nuevo = ('("Temporizador de %d minuto%s en marcha." % (round(seg / 60), "" if round(seg / 60) == 1 else "s"))'
         ' if seg >= 60 else ("Temporizador de %d segundos en marcha." % seg)')
if viejo in s:
    s = s.replace(viejo, nuevo)
open(RUTA, "w", encoding="utf-8").write(s)

# ---------- 2) Jarvis como app ----------
def escribir(ruta, texto, modo=0o755):
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    with open(ruta, "w", encoding="utf-8") as f:
        f.write(texto)
    os.chmod(ruta, modo)

SH = "#!/data/data/com.termux/files/usr/bin/bash\n"

START = SH + r"""[ -f "$HOME/.jarvis_env" ] && . "$HOME/.jarvis_env"
if [ -f "$HOME/.jarvis.pid" ] && kill -0 "$(cat "$HOME/.jarvis.pid")" 2>/dev/null; then
  termux-toast "Jarvis ya está activo"
  exit 0
fi
if [ "$(stat -c %s "$HOME/jarvis.log" 2>/dev/null || echo 0)" -gt 1000000 ]; then : > "$HOME/jarvis.log"; fi
termux-wake-lock
nohup bash -c '
  python -u "$HOME/jarvis.py" >> "$HOME/jarvis.log" 2>&1 &
  echo $! > "$HOME/.jarvis.pid"
  wait $!
  termux-microphone-record -q
  termux-notification-remove jarvis
  termux-wake-unlock
  rm -f "$HOME/.jarvis.pid"
' > /dev/null 2>&1 &
sleep 1
termux-notification --id jarvis --title "Jarvis activo" --content "Escuchando. Di Jarvis" \
  --ongoing --priority low --button1 "Detener" --button1-action "$HOME/.jarvis/stop.sh"
"""

STOP = SH + r"""[ -f "$HOME/.jarvis.pid" ] && kill "$(cat "$HOME/.jarvis.pid")" 2>/dev/null
sleep 1
termux-microphone-record -q
termux-notification-remove jarvis
termux-wake-unlock
rm -f "$HOME/.jarvis.pid"
termux-toast "Jarvis detenido"
"""

BOOT = SH + r"""termux-wake-lock
sleep 25
"$HOME/.jarvis/start.sh"
"""

key = os.environ.get("GEMINI_API_KEY", "")
if key:
    escribir(H + "/.jarvis_env", 'export GEMINI_API_KEY="%s"\n' % key, 0o600)
elif not os.path.exists(H + "/.jarvis_env"):
    print("AVISO: no encuentro tu clave GEMINI_API_KEY en esta sesión.")

escribir(H + "/.jarvis/start.sh", START)
escribir(H + "/.jarvis/stop.sh", STOP)
escribir(H + "/.shortcuts/tasks/Jarvis", SH + 'exec "$HOME/.jarvis/start.sh"\n')
escribir(H + "/.shortcuts/tasks/Detener Jarvis", SH + 'exec "$HOME/.jarvis/stop.sh"\n')
escribir(H + "/.termux/boot/jarvis", BOOT)
escribir(P + "/bin/jarvis", SH + 'exec "$HOME/.jarvis/start.sh"\n')
escribir(P + "/bin/jarvis-stop", SH + 'exec "$HOME/.jarvis/stop.sh"\n')
escribir(P + "/bin/jarvis-log", SH + 'exec tail -n 40 -f "$HOME/jarvis.log"\n')

print("Listo: Jarvis ya es una app (comandos: jarvis, jarvis-stop, jarvis-log)")
