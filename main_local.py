import os
import sys
import time
import wave
import queue
import signal
import datetime as dt
import numpy as np
import sounddevice as sd
import whisper
import ollama
from collections import deque
from pydub import AudioSegment
import tempfile
import subprocess
import warnings
import gc
import atexit
import calendar

# ---------- SUPRIME AVISOS ----------
warnings.filterwarnings("ignore", message="FP16 is not supported on CPU")

# ---------- CONFIG ----------
DEVICE_NAME_HINT = "BlackHole"
SAMPLE_RATE = 16000
CHANNELS = 1
CHUNK_SECONDS = 15
MAX_SILENCE_SECONDS = 60  # auto-stop se ficar mudo por 1 min

WHISPER_MODEL_SIZE = "small"  # tiny, base, small, medium, large
OLLAMA_MODEL = "llama3.2:3b"

# ---------- ESTADO (global para sinal/limpeza) ----------
audio_q = queue.Queue()
stop_flag = False

# ---------- LIMPEZA SEGURA ----------
def clean_exit():
    """Encerra recursos sem crashar o Python"""
    try:
        sd.stop()
    except Exception:
        pass
    try:
        gc.collect()
    except Exception:
        pass

atexit.register(clean_exit)

def sigint_handler(sig, frame):
    global stop_flag
    stop_flag = True

signal.signal(signal.SIGINT, sigint_handler)

# ---------- FUNÇÕES UTILITÁRIAS ----------
def beep():
    """Toca um som no final (macOS)"""
    try:
        subprocess.run(["afplay", "/System/Library/Sounds/Glass.aiff"], check=False)
    except Exception:
        pass

def mac_notify(title: str, message: str):
    """Notificação nativa do macOS"""
    try:
        subprocess.run([
            "osascript", "-e",
            f'display notification "{message}" with title "{title}"'
        ], check=False)
    except Exception:
        pass

def countdown(seconds=3):
    for i in range(seconds, 0, -1):
        print(f"\r🎬 Gravando em {i}...", end="", flush=True)
        time.sleep(1)
    print("\r🎧 Gravando!            ")

def pick_input_device(name_hint: str):
    devs = sd.query_devices()
    for idx, d in enumerate(devs):
        if d["max_input_channels"] > 0 and name_hint.lower() in d["name"].lower():
            return idx, d["name"]
    return None, "Default Input"

def record_chunks(device_index, chunk_seconds, sample_rate, channels):
    frames_per_chunk = int(sample_rate * chunk_seconds)
    with sd.InputStream(
        samplerate=sample_rate,
        channels=channels,
        dtype="float32",
        device=device_index,
    ) as stream:
        while not stop_flag:
            data, _ = stream.read(frames_per_chunk)
            audio_q.put(data.copy())

def save_wav(np_audio: np.ndarray, path: str):
    audio_int16 = (np_audio * 32767.0).astype(np.int16)
    with wave.open(path, "wb") as wf:
        wf.setnchannels(CHANNELS)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(audio_int16.tobytes())

def convert_to_mp3(wav_path: str, mp3_path: str):
    audio = AudioSegment.from_wav(wav_path)
    audio.export(mp3_path, format="mp3", bitrate="128k")

def generate_title(text: str) -> str:
    """Cria uma frase curta baseada no conteúdo (sem pontuação, minúsculas)"""
    prompt = f"""
Crie uma frase curta e inspiradora (máx 6 palavras), em minúsculas e sem pontuação,
que resuma o tema central do texto abaixo. Retorne apenas a frase.
Texto:
\"\"\"{text}\"\"\"
"""
    resp = ollama.chat(model=OLLAMA_MODEL, messages=[{"role": "user", "content": prompt}])
    title = resp["message"]["content"].strip()
    # sanitize para nomes de arquivo/pasta
    safe = "".join(ch if ch.isalnum() or ch in " _-" else " " for ch in title).strip().lower()
    safe = "_".join([p for p in safe.split() if p])  # troca espaços por _
    return safe[:60] if safe else "sem_titulo"

def rms_volume(np_audio):
    return np.sqrt(np.mean(np_audio**2))

def summarize_and_translate(full_text: str, lang: str) -> str:
    """Cria resumo no idioma original e traduz se necessário"""
    if lang == "en":
        # resumo em inglês
        prompt_summary = f"Summarize the following English transcript into key insights and life lessons in markdown:\n\n{full_text}"
        summary_en = ollama.chat(model=OLLAMA_MODEL, messages=[{"role": "user", "content": prompt_summary}])["message"]["content"]

        # traduz para português
        prompt_translate = f"Traduza para português de forma natural o texto abaixo:\n\n{summary_en}"
        summary_pt = ollama.chat(model=OLLAMA_MODEL, messages=[{"role": "user", "content": prompt_translate}])["message"]["content"]

        return "## Summary (English)\n\n" + summary_en + "\n\n## Tradução (Português)\n\n" + summary_pt
    else:
        # resumo direto em português
        prompt_pt = f"Resuma em markdown o texto abaixo destacando aprendizados e reflexões práticas:\n\n{full_text}"
        summary_pt = ollama.chat(model=OLLAMA_MODEL, messages=[{"role": "user", "content": prompt_pt}])["message"]["content"]
        return "## Resumo & Insights (Português)\n\n" + summary_pt

def create_output_path(short_title: str) -> str:
    """Cria estrutura de pastas: output/ANO/Month/Day XX/título"""
    now = dt.datetime.now()
    year = str(now.year)
    month_name = calendar.month_name[now.month]  # inglês
    day_folder = f"Day {now.day:02d}"
    base_dir = os.path.join("output", year, month_name, day_folder, short_title)
    os.makedirs(base_dir, exist_ok=True)
    return base_dir

def ask_for_custom_name() -> str | None:
    print("\n🎙️  Bem-vindo ao MAC Transcriber!")
    answer = input("👉 Você quer colocar um nome para essa gravação? (yes/no): ").strip().lower()
    if answer in ["yes", "y", "sim", "s"]:
        custom = input("📝 Qual nome você deseja? ").strip().lower()
        # sanitiza
        custom = "".join(ch if ch.isalnum() or ch in " _-" else " " for ch in custom)
        custom = "_".join([p for p in custom.split() if p])[:60]
        if not custom:
            print("[i] Nenhum nome válido informado. Usando nome automático.")
            return None
        print(f"[✓] Nome definido: {custom}")
        return custom
    else:
        print("[i] Ok! O nome será gerado automaticamente depois da transcrição.")
        return None

# ---------- UMA SESSÃO COMPLETA ----------
def run_session():
    global stop_flag
    stop_flag = False  # reset para nova sessão
    silence_buffer = deque(maxlen=int(MAX_SILENCE_SECONDS / CHUNK_SECONDS))

    custom_title = ask_for_custom_name()

    dev_index, dev_name = pick_input_device(DEVICE_NAME_HINT)
    print(f"[i] Dispositivo de captura: {dev_name} ({dev_index if dev_index is not None else 'default'})")

    print("[i] Carregando modelo Whisper local (pode baixar na primeira vez)...")
    model = whisper.load_model(WHISPER_MODEL_SIZE)

    # Contagem regressiva antes de iniciar a captura
    countdown(3)

    # Inicia gravação
    all_audio = []
    import threading
    t = threading.Thread(target=record_chunks, args=(dev_index, CHUNK_SECONDS, SAMPLE_RATE, CHANNELS), daemon=True)
    t.start()

    print("[i] Capturando... Pressione Ctrl+C para parar manualmente.")
    full_text_accum = []
    chunk_no = 0
    detected_lang = None
    start_time = time.time()

    while not stop_flag:
        try:
            data = audio_q.get(timeout=0.5)
        except queue.Empty:
            continue

        vol = rms_volume(data)
        silence_buffer.append(vol < 0.001)

        elapsed = time.time() - start_time
        print(f"\r⏱️  Tempo gravado: {int(elapsed)}s", end="")

        if len(silence_buffer) == silence_buffer.maxlen and all(silence_buffer):
            print("\n[i] Nenhum áudio detectado por 1 min. Encerrando automaticamente.")
            stop_flag = True
            break

        chunk_no += 1
        tmp_wav = f"chunk-{chunk_no}.wav"
        save_wav(data, tmp_wav)
        all_audio.append(data)

        try:
            # multilíngue automático
            result = model.transcribe(tmp_wav)
            text = result["text"].strip()
            lang = result.get("language", "unknown")
            detected_lang = detected_lang or lang
            if text:
                print(f"\n[+] Chunk {chunk_no} transcrito ({lang}).")
                full_text_accum.append(text)
            else:
                print(f"\n[ ] Chunk {chunk_no} vazio.")
        except Exception as e:
            print(f"\n[!] Erro ao transcrever chunk {chunk_no}: {e}")
        finally:
            try:
                os.remove(tmp_wav)
            except:
                pass

    # Pós-gravação
    if not all_audio:
        print("\n[i] Nada foi gravado.")
        return

    combined = np.concatenate(all_audio, axis=0)
    wav_temp = tempfile.NamedTemporaryFile(delete=False, suffix=".wav").name
    save_wav(combined, wav_temp)

    # Gera frase do tema OU usa o nome manual
    full_text = "\n".join(full_text_accum)
    short_title = custom_title or generate_title(full_text)
    date_str = dt.datetime.now().strftime("%d-%m-%Y")

    output_path = create_output_path(short_title)
    base_name = f"transcription_{date_str}_{short_title}"

    mp3_path = os.path.join(output_path, f"{base_name}.mp3")
    md_path  = os.path.join(output_path, f"{base_name}.md")
    txt_path = os.path.join(output_path, f"{base_name}.txt")

    convert_to_mp3(wav_temp, mp3_path)
    os.remove(wav_temp)
    print(f"\n[✓] Áudio salvo em: {mp3_path}")

    with open(txt_path, "w", encoding="utf-8") as f:
        f.write(full_text)
    print(f"[✓] Texto simples salvo em: {txt_path}")

    print("\n[i] Gerando resumo local...")
    summary_md = summarize_and_translate(full_text, detected_lang or "pt")

    with open(md_path, "w", encoding="utf-8") as f:
        f.write(f"# Transcrição\n\n- **Idioma detectado:** {detected_lang}\n- **Data:** {date_str}\n\n---\n\n")
        f.write(full_text)
        f.write("\n\n---\n")
        f.write(summary_md)

    print(f"[✓] Markdown completo salvo em: {md_path}")

    # resumo rápido no terminal
    total_duration = int(time.time() - start_time)
    minutes = total_duration // 60
    seconds = total_duration % 60
    print("\n" + "=" * 60)
    print(f"🧠 Tema: {short_title.replace('_', ' ').capitalize()}")
    print(f"🌐 Idioma detectado: {detected_lang}")
    print(f"⏱️  Duração: {minutes}m {seconds}s")
    print(f"📂 Arquivos salvos em: {output_path}")
    print("=" * 60)

    # Sinalizações finais
    beep()
    mac_notify("MAC Transcriber", f"Transcrição concluída ({minutes}m{seconds}s).")
    print("\n🔔 Fim da transcrição!")

# ---------- LOOP DE REGRAVAÇÃO ----------
def main():
    while True:
        run_session()
        ans = input("\n🔁 Deseja iniciar uma nova gravação? (yes/no): ").strip().lower()
        if ans not in ["yes", "y", "sim", "s"]:
            print("Até a próxima! 👋")
            break

if __name__ == "__main__":
    main()
