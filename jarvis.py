import os, re, json, time, base64, socket, difflib, subprocess, requests
import urllib3.util.connection as _c
_c.allowed_gai_family = lambda: socket.AF_INET

KEY = os.environ["GEMINI_API_KEY"]
BASE = "https://generativelanguage.googleapis.com/v1beta/models/"
MODELOS = ["gemini-flash-lite-latest", "gemini-flash-latest"]
HOME = os.path.expanduser("~")
REC = HOME + "/rec.m4a"
WAV = HOME + "/rec.wav"
CACHE = HOME + "/apps_cache.json"
SYSTEM = ("Eres JARVIS, el asistente de IA personal de tu usuario. "
          "Hablas en español con tono elegante, calmado y levemente ingenioso, "
          "como un mayordomo británico. Llamas al usuario 'señor'. "
          "Respondes en máximo 2 frases, porque se leen en voz alta.")
PROMPT = """Eres el oído de JARVIS, un asistente de voz en español (acento peruano).
Escucha el audio y responde SOLO con un JSON con estas claves:
"texto": transcripción literal en español.
"activado": true si el usuario se dirige a Jarvis (su nombre puede sonar como Jarvis, Yarvis, Garvis, Yervis, Harvis, Jervis...) o si CONVERSANDO es true y hay voz clara dirigida a él; false si es ruido, otra conversación o no hay voz clara.
"accion": una de "abrir_app", "llamar", "alarma", "temporizador", "leer_mensajes", "apagar", "responder", "ninguna".
"objetivo": nombre de la app, o del contacto, o número de teléfono (para abrir_app y llamar); si no aplica, "".
"hora": hora de la alarma en 24h "HH:MM" (para alarma); si no aplica, "".
"minutos": duración en minutos (para temporizador); si no aplica, 0.
"mensaje": etiqueta opcional de la alarma; si no aplica, "".
Usa "responder" para preguntas, charla o cualquier orden que no sea una de las acciones. Usa "ninguna" si solo dijo el nombre de Jarvis, o si no está dirigido a él.
Ejemplos: "abre WhatsApp" o "necesito que abras Discord" -> abrir_app. "llama a mamá" -> llamar. "ponme una alarma a las 6 y media de la mañana" -> alarma 06:30. "avísame en 10 minutos" -> temporizador 10. "léeme mis mensajes" -> leer_mensajes. "apágate" o "adiós" -> apagar."""
hist = []
_apps = []


def gemini(contents, system=None, solo_json=False):
    cuerpo = {"contents": contents}
    if system:
        cuerpo["system_instruction"] = {"parts": [{"text": system}]}
    if solo_json:
        cuerpo["generationConfig"] = {"responseMimeType": "application/json"}
    for modelo in MODELOS:
        try:
            r = requests.post(BASE + modelo + ":generateContent", timeout=25,
                              headers={"x-goog-api-key": KEY}, json=cuerpo)
            return r.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
        except Exception as e:
            print("Fallo", modelo, str(e)[:60])
    return None


def hablar(t):
    subprocess.run(["termux-tts-speak", "-l", "es", t])


def hay_voz():
    r = subprocess.run(["ffmpeg", "-i", REC, "-af", "volumedetect", "-f", "null", "-"],
                       capture_output=True, text=True)
    m = re.search(r"max_volume: (-?[\d.]+) dB", r.stderr)
    return bool(m) and float(m.group(1)) > -30


def grabar():
    print("Escuchando...")
    subprocess.run(["termux-microphone-record", "-q"], capture_output=True)
    if os.path.exists(REC):
        os.remove(REC)
    subprocess.run(["termux-microphone-record", "-f", REC, "-l", "5", "-e", "aac"],
                   capture_output=True)
    time.sleep(5.5)
    subprocess.run(["termux-microphone-record", "-q"], capture_output=True)
    if not os.path.exists(REC) or not hay_voz():
        return None
    subprocess.run(["ffmpeg", "-y", "-loglevel", "quiet", "-i", REC,
                    "-ar", "16000", "-ac", "1", WAV])
    with open(WAV, "rb") as f:
        return base64.b64encode(f.read()).decode()


def entender(audio, conversando):
    prompt = PROMPT + "\nCONVERSANDO: " + ("true" if conversando else "false")
    txt = gemini([{"role": "user", "parts": [
        {"text": prompt},
        {"inline_data": {"mime_type": "audio/wav", "data": audio}}]}], solo_json=True)
    if not txt:
        return None
    txt = txt.strip().strip("`").strip()
    if txt.lower().startswith("json"):
        txt = txt[4:]
    try:
        d = json.loads(txt)
    except Exception:
        print("JSON raro:", txt[:80])
        return None
    if isinstance(d, list):
        d = d[0] if d else {}
    return d if isinstance(d, dict) else None


def confirmar(pregunta):
    hablar(pregunta)
    audio = grabar()
    if not audio:
        return False
    r = gemini([{"role": "user", "parts": [
        {"text": "¿La persona confirma (sí, dale, ok, claro, hazlo) o niega? "
                 "Responde SOLO SI o NO. Si no se entiende, responde NO."},
        {"inline_data": {"mime_type": "audio/wav", "data": audio}}]}])
    return bool(r) and r.strip().upper().replace("Í", "I").startswith("SI")


# ---------- acciones ----------
def am_n(comp):
    r = subprocess.run(["am", "start", "--user", "0", "-n", comp],
                       capture_output=True, text=True)
    return "Error" not in (r.stdout + r.stderr)


def listar_apps():
    global _apps
    if not _apps:
        out = subprocess.run(
            ["cmd", "package", "query-activities", "--user", "0", "--brief",
             "-a", "android.intent.action.MAIN", "-c", "android.intent.category.LAUNCHER"],
            capture_output=True, text=True).stdout
        _apps = sorted(set(re.findall(r"^\s+([\w.]+/[\w.$]+)\s*$", out, re.M)))
    return _apps


def abrir_app(nombre):
    n = (nombre or "").lower().strip()
    if not n:
        return "¿Qué aplicación desea abrir, señor?"
    try:
        with open(CACHE) as f:
            cache = json.load(f)
    except Exception:
        cache = {}
    comp = cache.get(n)
    if not comp:
        apps = listar_apps()
        if not apps:
            return "No logro ver sus aplicaciones, señor."
        pregunta = ("Apps instaladas en un Android (paquete/actividad):\n" + "\n".join(apps)
                    + "\n\nEl usuario pidió abrir: '" + n + "' (puede venir mal escrito por "
                    "un reconocedor de voz, o en inglés). Responde SOLO con el componente "
                    "exacto de la lista que mejor coincida. Si ninguno coincide, responde NINGUNA.")
        resp = (gemini([{"role": "user", "parts": [{"text": pregunta}]}]) or "").strip().strip("`").strip()
        if resp in apps:
            comp = resp
        else:
            for c in apps:
                if n.replace(" ", "") in c.lower():
                    comp = c
                    break
        if comp:
            cache[n] = comp
            with open(CACHE, "w") as f:
                json.dump(cache, f)
    if comp and am_n(comp):
        return "Abriendo " + n + ", señor."
    return "No pude abrir " + n + ", señor."


def buscar_contacto(nombre):
    out = subprocess.run(["termux-contact-list"], capture_output=True, text=True, timeout=30).stdout
    try:
        lista = json.loads(out)
    except Exception:
        return None
    nombres = {c["name"].lower(): c for c in lista if c.get("name") and c.get("number")}
    n = nombre.lower().strip()
    cand = [n] if n in nombres else [k for k in nombres if n in k or (len(k) >= 3 and k in n)]
    if not cand:
        cand = difflib.get_close_matches(n, list(nombres), n=1, cutoff=0.5)
    if not cand:
        return None
    c = nombres[cand[0]]
    return c["name"], c["number"]


def llamar(objetivo):
    objetivo = (objetivo or "").strip()
    digitos = re.sub(r"[\s\-().]", "", objetivo)
    if re.fullmatch(r"\+?\d{6,15}", digitos):
        nombre, num = objetivo, digitos
    else:
        c = buscar_contacto(objetivo)
        if not c:
            return "No encontré a " + objetivo + " en sus contactos, señor."
        nombre, num = c
    if not confirmar("¿Llamo a " + nombre + ", señor?"):
        return "Llamada cancelada, señor."
    subprocess.run(["termux-telephony-call", num])
    return "Llamando a " + nombre + ", señor."


def alarma(hora, mensaje):
    m = re.match(r"\s*(\d{1,2}):(\d{2})", hora or "")
    if not m:
        return "No entendí la hora, señor."
    h, mi = int(m.group(1)), int(m.group(2))
    r = subprocess.run(
        ["am", "start", "-a", "android.intent.action.SET_ALARM",
         "--ei", "android.intent.extra.alarm.HOUR", str(h),
         "--ei", "android.intent.extra.alarm.MINUTES", str(mi),
         "--es", "android.intent.extra.alarm.MESSAGE", mensaje or "Jarvis",
         "--ez", "android.intent.extra.alarm.SKIP_UI", "true"],
        capture_output=True, text=True)
    if "Error" in (r.stdout + r.stderr):
        return "No pude poner la alarma, señor."
    return "Alarma puesta a las %d y %02d, señor." % (h, mi)


def temporizador(minutos):
    try:
        seg = int(float(minutos) * 60)
    except Exception:
        seg = 0
    if seg <= 0:
        return "No entendí cuánto tiempo, señor."
    r = subprocess.run(
        ["am", "start", "-a", "android.intent.action.SET_TIMER",
         "--ei", "android.intent.extra.alarm.LENGTH", str(seg),
         "--ez", "android.intent.extra.alarm.SKIP_UI", "true"],
        capture_output=True, text=True)
    if "Error" in (r.stdout + r.stderr):
        return "No pude poner el temporizador, señor."
    return "Temporizador de %d minutos en marcha, señor." % round(seg / 60)


def leer_mensajes():
    partes = []
    try:
        out = subprocess.run(["termux-notification-list"], capture_output=True,
                             text=True, timeout=30).stdout
        for n in json.loads(out):
            pkg = (n.get("packageName") or "").lower()
            if any(k in pkg for k in ("whatsapp", "messaging", "mms", "telegram",
                                      "messenger", "discord", "instagram", "sms")):
                titulo = (n.get("title") or "").strip()
                cont = (n.get("content") or "").strip()
                if cont and not re.match(r"^\d+ (mensajes|messages)", cont):
                    linea = (titulo + ": " + cont) if titulo else cont
                    if linea not in partes:
                        partes.append(linea)
    except Exception as e:
        print("Notificaciones:", str(e)[:60])
    try:
        out = subprocess.run(["termux-sms-list", "-l", "5", "-t", "inbox"],
                             capture_output=True, text=True, timeout=30).stdout
        for s in json.loads(out):
            if not s.get("read", True):
                partes.append("SMS de %s: %s" % (s.get("sender") or s.get("number"), s.get("body")))
    except Exception as e:
        print("SMS:", str(e)[:60])
    if not partes:
        return "No tiene mensajes nuevos, señor."
    partes = partes[:5]
    return "Tiene %d mensajes. " % len(partes) + ". ".join(partes)


def ia(texto):
    hist.append({"role": "user", "parts": [{"text": texto}]})
    resp = gemini(hist[-20:], SYSTEM)
    if resp is None:
        hist.pop()
        return "Mis servidores están saturados, señor."
    hist.append({"role": "model", "parts": [{"text": resp}]})
    return resp


def main():
    hablar("Jarvis en línea, señor.")
    conversando = False
    while True:
        audio = grabar()
        if not audio:
            conversando = False
            continue
        d = entender(audio, conversando)
        if not d:
            continue
        texto = d.get("texto", "")
        print("Oído:", texto)
        if not d.get("activado"):
            conversando = False
            continue
        accion = d.get("accion", "ninguna")
        try:
            if accion == "apagar":
                hablar("Hasta pronto, señor.")
                break
            elif accion == "abrir_app":
                resp = abrir_app(d.get("objetivo"))
            elif accion == "llamar":
                resp = llamar(d.get("objetivo"))
            elif accion == "alarma":
                resp = alarma(d.get("hora"), d.get("mensaje"))
            elif accion == "temporizador":
                resp = temporizador(d.get("minutos"))
            elif accion == "leer_mensajes":
                resp = leer_mensajes()
            elif accion == "responder":
                print("Pensando...")
                resp = ia(texto)
            else:
                resp = "¿Sí, señor?"
        except Exception as e:
            print("Error:", e)
            resp = "Tuve un problema con eso, señor."
        print("Jarvis:", resp)
        hablar(resp)
        conversando = accion in ("responder", "ninguna")


if __name__ == "__main__":
    main()
