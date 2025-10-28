import os
import re
import ollama
import time

# ----------------------------------------------------------
# 🔍 Detecta idioma básico (pt/en)
# ----------------------------------------------------------
_PT_WORDS = {"que","de","do","da","para","com","uma","não","é","em","no","na","os","as","se","por","mais","como","sobre"}
_EN_WORDS = {"the","and","that","with","from","this","have","not","you","for","are","was","were","they","their","his","her"}

def detect_lang(text: str) -> str:
    t = re.sub(r"[\W_]+", " ", text.lower())
    words = set(t.split()[:5000])
    pt_hits = len(words & _PT_WORDS)
    en_hits = len(words & _EN_WORDS)
    return "en" if en_hits >= pt_hits else "pt"

# ----------------------------------------------------------
# 🧠 Função principal
# ----------------------------------------------------------
def format_transcription(text: str, model="mistral:7b") -> str:
    lang = detect_lang(text)
    print(f"🌐 Idioma detectado: {lang.upper()}")
    print("🪄 Formatando transcrição com Mistral...")

    prompt = (
        "Você é um assistente especializado em formatação de transcrições. "
        "Seu papel é reformatar o texto abaixo para torná-lo legível, com pontuação e parágrafos naturais. "
        "Não altere o conteúdo, não resuma, apenas organize a estrutura e a pontuação. "
        "Adicione quebras de linha entre blocos de ideia e falas, se houver. "
        "Mantenha o idioma original do texto.\n\n"
        "Texto:\n" + text[:16000]
    ) if lang == "pt" else (
        "You are a transcription formatter. "
        "Reformat the following raw transcript into readable form with natural punctuation and paragraph breaks. "
        "Do not summarize or add information. Keep the original meaning and language.\n\n"
        "Text:\n" + text[:16000]
    )

    start_time = time.time()
    resp = ollama.chat(model=model, messages=[{"role": "user", "content": prompt}])
    formatted = resp["message"]["content"].strip()
    elapsed = time.time() - start_time
    m, s = divmod(int(elapsed), 60)

    print(f"✅ Transcrição formatada! Tempo: {m}m{s:02d}s")
    return formatted

# ----------------------------------------------------------
# 🧾 Interface interativa
# ----------------------------------------------------------
if __name__ == "__main__":
    print("🧠 Modo: Formatar transcrição (texto corrido → legível)")
    path = input("📂 Digite o caminho do arquivo .txt ou .md com a transcrição bruta: ").strip()

    if not os.path.exists(path):
        print("❌ Caminho inválido.")
        exit()

    with open(path, "r", encoding="utf-8") as f:
        raw_text = f.read()

    formatted = format_transcription(raw_text)

    out_path = re.sub(r"\.md$|\.txt$", "", path) + "__formatted.md"
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(formatted)

    print(f"💾 Arquivo formatado salvo em:\n{out_path}")
