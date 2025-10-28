import os
import time
import json
import sounddevice as sd
import numpy as np
import wave
from datetime import datetime
from faster_whisper import WhisperModel
import ollama
import signal
from pydub import AudioSegment
import re
import sys
import warnings

# -----------------------------------------------------------
# 🔧 CONFIGURAÇÕES
# -----------------------------------------------------------

warnings.filterwarnings("ignore", message="FP16 is not supported on CPU")

SETTINGS_FILE = "settings.json"

def load_settings():
    if not os.path.exists(SETTINGS_FILE):
        settings = {
            "default_folder": "output",
            "device_name": "System Input",
            "whisper_model": "small",
            "silence_timeout": 60  # segundos sem áudio para parar automaticamente
        }
        with open(SETTINGS_FILE, "w") as f:
            json.dump(settings, f, indent=4)
    else:
        with open(SETTINGS_FILE, "r") as f:
            settings = json.load(f)
    return settings

settings = load_settings()
DEFAULT_FOLDER = settings["default_folder"]
DEVICE_NAME = settings["device_name"]
WHISPER_MODEL = settings["whisper_model"]
SILENCE_TIMEOUT = settings["silence_timeout"]

stop_flag = False
def signal_handler(sig, frame):
    global stop_flag
    print("\n🛑 Parando gravação manualmente...")
    stop_flag = True

signal.signal(signal.SIGINT, signal_handler)

# -----------------------------------------------------------
# ⏱️ CRONÔMETRO AO VIVO
# -----------------------------------------------------------

def live_timer(start_time):
    """Mostra um cronômetro ao vivo no terminal."""
    elapsed = time.time() - start_time
    mins, secs = divmod(int(elapsed), 60)
    sys.stdout.write(f"\r🎙️ Gravando... {mins:02d}:{secs:02d}")
    sys.stdout.flush()

# -----------------------------------------------------------
# 🎧 GRAVAÇÃO DE ÁUDIO COM DETECÇÃO DE SILÊNCIO
# -----------------------------------------------------------

def record_audio(output_filename, device_name=DEVICE_NAME, silence_timeout=SILENCE_TIMEOUT):
    print(f"🎧 Usando dispositivo: {device_name}")
    samplerate = 44100
    blocksize = 1024
    channels = 2

    silence_start = None
    threshold = 0.001  # sensibilidade do silêncio
    recording = []

    try:
        device_info = next((d for d in sd.query_devices() if device_name in d['name']), None)
        if not device_info:
            print(f"⚠️ Dispositivo '{device_name}' não encontrado. Usando padrão.")
            device_info = sd.query_devices(None, 'input')
        device_index = sd.query_devices().index(device_info)

        print(f"🎙️ Gravando de: {device_info['name']} (Index {device_index})")
        print(f"🕒 Timeout configurado: {silence_timeout}s de silêncio")

        start_time = time.time()

        def callback(indata, frames, time_info, status):
            nonlocal silence_start
            global stop_flag
            if stop_flag:
                raise sd.CallbackStop()

            volume_norm = np.linalg.norm(indata) / frames
            recording.append(indata.copy())

            # Atualiza cronômetro
            live_timer(start_time)

            # Detecta silêncio
            if volume_norm < threshold:
                if silence_start is None:
                    silence_start = time.time()
                elif time.time() - silence_start >= silence_timeout:
                    print("\n⏹️ Nenhum áudio detectado por muito tempo. Encerrando gravação automaticamente...")
                    raise sd.CallbackStop()
            else:
                silence_start = None

        with sd.InputStream(samplerate=samplerate, channels=channels,
                            blocksize=blocksize, callback=callback, device=device_index):
            while not stop_flag:
                sd.sleep(200)

    except sd.CallbackStop:
        pass
    except Exception as e:
        print(f"\n⚠️ Erro na gravação: {e}")
    finally:
        elapsed = time.time() - start_time
        mins, secs = divmod(int(elapsed), 60)
        print(f"\n🕒 Duração total da gravação: {mins}m{secs:02d}s")

        if recording:
            audio_data = np.concatenate(recording, axis=0)
            with wave.open(output_filename, "wb") as wf:
                wf.setnchannels(channels)
                wf.setsampwidth(2)
                wf.setframerate(samplerate)
                wf.writeframes((audio_data * 32767).astype(np.int16).tobytes())
            print(f"💾 Áudio salvo em: {output_filename}")
        else:
            print("⚠️ Nenhum áudio gravado.")

# -----------------------------------------------------------
# 🧠 FORMATADOR DE TEXTO (parágrafos)
# -----------------------------------------------------------

def add_paragraph_breaks(text: str, max_sentences_per_paragraph: int = 3):
    text = re.sub(r'\s+', ' ', text).strip()
    sentences = re.split(r'(?<=[.!?])\s+(?=[A-Z0-9])', text)
    paragraphs = []
    buffer = []

    for sentence in sentences:
        buffer.append(sentence.strip())
        if len(buffer) >= max_sentences_per_paragraph:
            paragraphs.append(" ".join(buffer))
            buffer = []

    if buffer:
        paragraphs.append(" ".join(buffer))

    return "\n\n".join(paragraphs)

# -----------------------------------------------------------
# 🧠 TRANSCRIÇÃO E RESUMO
# -----------------------------------------------------------

def transcribe_audio(filename, whisper_model=WHISPER_MODEL):
    print("🎧 Transcrevendo com Whisper...")
    model = WhisperModel(whisper_model)
    segments, info = model.transcribe(filename)
    text = " ".join([seg.text for seg in segments])
    print(f"✅ Transcrição concluída ({info.language})")
    return text.strip(), info.language

def summarize_and_translate(full_text: str, lang: str) -> str:
    print("🧠 Gerando resumos (curto + narrativo) com Mistral 7B...")
    try:
        prompt_long = (
            f"Resuma o texto abaixo em português de forma narrativa, explicando o que aconteceu, "
            f"quem falou, as ideias centrais e conclusões. Seja fiel e mantenha o tom natural.\n\n{full_text[:16000]}"
            if lang == "pt"
            else f"Summarize the text below in English narratively, explaining what happened, who said what, and the key ideas. "
                 f"Be faithful and natural. Then translate it into Portuguese.\n\n{full_text[:16000]}"
        )
        prompt_short = f"Resuma o texto abaixo em até 5 frases curtas e claras, destacando as principais ideias.\n\n{full_text[:16000]}"

        resp_long = ollama.chat(model="mistral:7b", messages=[{"role": "user", "content": prompt_long}])
        resp_short = ollama.chat(model="mistral:7b", messages=[{"role": "user", "content": prompt_short}])

        long_summary = resp_long["message"]["content"].strip()
        short_summary = resp_short["message"]["content"].strip()

        return f"## Resumo curto\n\n{short_summary}\n\n---\n\n## Resumo narrativo\n\n{long_summary}"
    except Exception as e:
        return f"⚠️ Erro ao gerar resumo: {e}"

# -----------------------------------------------------------
# 🗂️ ORGANIZAÇÃO DE PASTAS
# -----------------------------------------------------------

def generate_folder_structure(base_folder, short_title):
    now = datetime.now()
    year_folder = os.path.join(base_folder, str(now.year))
    month_folder = os.path.join(year_folder, now.strftime("%B"))
    day_folder = os.path.join(month_folder, f"Day {now.day:02d}")
    title_folder = os.path.join(day_folder, short_title)
    os.makedirs(title_folder, exist_ok=True)
    return title_folder

def generate_title(full_text):
    print("🧩 Gerando título curto...")
    prompt = (
        "Crie uma frase curta em português que resuma o tema principal, "
        "como um título inspirador. Exemplo: 'O poder da mente', 'Equilíbrio e fé'.\n\n" + full_text[:800]
    )
    try:
        resp = ollama.chat(model="mistral:7b", messages=[{"role": "user", "content": prompt}])
        title = resp["message"]["content"].strip().replace("\n", " ")
        return title[:60] if title else "sem_titulo"
    except Exception:
        return "sem_titulo"

# -----------------------------------------------------------
# 🚀 EXECUÇÃO PRINCIPAL
# -----------------------------------------------------------

def main():
    global stop_flag
    start_time = time.time()

    settings = load_settings()
    base_folder = settings["default_folder"]
    os.makedirs(base_folder, exist_ok=True)

    print("🎙️ Iniciando gravação...")
    timestamp = datetime.now().strftime("%d-%m-%Y")
    temp_audio = f"temp_{timestamp}.wav"
    record_audio(temp_audio)

    print("🛑 Parando gravação...")
    text, lang = transcribe_audio(temp_audio)

    print("🪄 Formatando transcrição (quebras de linha e parágrafos)...")
    formatted_text = add_paragraph_breaks(text)

    short_title = generate_title(formatted_text)
    summary = summarize_and_translate(formatted_text, lang)

    folder_path = generate_folder_structure(base_folder, short_title)
    date_str = datetime.now().strftime("%d-%m-%Y")
    base_filename = f"transcription_{date_str}_{short_title.replace(' ', '_')}"

    md_path = os.path.join(folder_path, f"{base_filename}.md")
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(f"# {short_title}\n\n")
        f.write(f"**Data:** {date_str}  \n")
        f.write(f"**Idioma detectado:** {lang}\n\n---\n\n")
        f.write("## Transcrição formatada\n\n")
        f.write(formatted_text + "\n\n---\n\n")
        f.write(summary)

    mp3_path = os.path.join(folder_path, f"{base_filename}.mp3")
    audio = AudioSegment.from_wav(temp_audio)
    audio.export(mp3_path, format="mp3", bitrate="128k")
    os.remove(temp_audio)

    total_elapsed = time.time() - start_time
    m, s = divmod(int(total_elapsed), 60)
    print(f"\n✅ Transcrição, formatação e resumo salvos em: {folder_path}")
    print(f"⏱️ Tempo total de processamento: {m}m{s:02d}s")

if __name__ == "__main__":
    main()
