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
import ollama  # modelo local para resumo

# ---------- CONFIG ----------
DEVICE_NAME_HINT = "BlackHole"
SAMPLE_RATE = 16000
CHANNELS = 1
CHUNK_SECONDS = 15

WHISPER_MODEL_SIZE = "small"  # tiny, base, small, medium, large
OLLAMA_MODEL = "llama3.2:3b"

# ---------- ESTADO ----------
audio_q = queue.Queue()
stop_flag = False

def handle_sigint(sig, frame):
    global stop_flag
    stop_flag = True
signal.signal(signal.SIGINT, handle_sigint)

def pick_input_device(name_hint: str):
    devs = sd.query_devices()
    for idx, d in enumerate(devs):
        if d["max_input_channels"] > 0 and name_hint.lower() in d["name"].lower():
            return idx, d["name"]
    return None, "Default Input"

def record_chunks(device_index):
    frames_per_chunk = int(SAMPLE_RATE * CHUNK_SECONDS)
    with sd.InputStream(
        samplerate=SAMPLE_RATE,
        channels=CHANNELS,
        dtype="float32",
        device=device_index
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

def ensure_output_file():
    os.makedirs("output", exist_ok=True)
    fname = f"session-{dt.datetime.now().strftime('%Y%m%d-%H%M')}.md"
    path = os.path.join("output", fname)
    header = (
        "# Transcrição\n\n"
        f"- **Início:** {dt.datetime.now().isoformat()}\n"
        "- **Fonte:** Áudio do sistema (via dispositivo virtual)\n\n---\n\n"
    )
    with open(path, "w", encoding="utf-8") as f:
        f.write(header)
    return path

def append_transcript(md_path: str, text: str):
    ts = dt.datetime.now().strftime("%H:%M:%S")
    block = f"\n**[{ts}]** {text}\n"
    with open(md_path, "a", encoding="utf-8") as f:
        f.write(block)

def append_summary(md_path: str, summary_md: str):
    with open(md_path, "a", encoding="utf-8") as f:
        f.write("\n\n---\n")
        f.write(summary_md.strip())
        f.write("\n")

def build_summary_prompt(full_text: str) -> str:
    return f"""
Você é um assistente offline. Resuma em Markdown o conteúdo a seguir como **diário de ensinamentos**.

Faça:
- 5 a 10 bullets com aprendizados práticos
- Lista de ações imediatas
- 1–3 citações curtas marcantes (se houver)
- 3–5 hashtags temáticas no final

Conteúdo:
\"\"\"{full_text}\"\"\""""

def summarize_locally(full_text: str) -> str:
    prompt = build_summary_prompt(full_text)
    resp = ollama.chat(model=OLLAMA_MODEL, messages=[
        {"role": "system", "content": "Seja claro, objetivo e em bom português."},
        {"role": "user", "content": prompt},
    ])
    return resp["message"]["content"]

def main():
    dev_index, dev_name = pick_input_device(DEVICE_NAME_HINT)
    print(f"[i] Dispositivo de captura: {dev_name} ({dev_index if dev_index is not None else 'default'})")

    md_path = ensure_output_file()

    print("[i] Carregando modelo Whisper local (pode baixar na primeira vez)...")
    model = whisper.load_model(WHISPER_MODEL_SIZE)

    import threading
    t = threading.Thread(target=record_chunks, args=(dev_index,), daemon=True)
    t.start()

    print("[i] Capturando... Pressione Ctrl+C para finalizar e gerar o resumo.")
    full_text_accum = []
    chunk_no = 0

    while not stop_flag:
        try:
            data = audio_q.get(timeout=0.5)
        except queue.Empty:
            continue

        chunk_no += 1
        tmp_wav = f"chunk-{chunk_no}.wav"
        save_wav(data, tmp_wav)

        try:
            result = model.transcribe(tmp_wav, language="pt")
            text = result["text"].strip()
            if text:
                append_transcript(md_path, text)
                full_text_accum.append(text)
                print(f"[+] Chunk {chunk_no} transcrito.")
            else:
                print(f"[ ] Chunk {chunk_no} vazio.")
        except Exception as e:
            print(f"[!] Erro ao transcrever chunk {chunk_no}: {e}")
        finally:
            try: os.remove(tmp_wav)
            except: pass

    print("\n[i] Finalizando. Gerando resumo local...")
    try:
        full_text = "\n".join(full_text_accum)
        summary_md = summarize_locally(full_text)
        append_summary(md_path, "## Resumo & Insights (estilo diário)\n\n" + summary_md)
        print(f"[✓] Markdown pronto: {md_path}")
    except Exception as e:
        print(f"[!] Falha ao gerar resumo: {e}\n[!] Transcrição salva (sem resumo) em: {md_path}")

if __name__ == "__main__":
    main()
