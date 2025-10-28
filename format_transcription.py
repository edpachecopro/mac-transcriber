import os
import re
import textwrap
import time

def add_paragraph_breaks(text: str, max_sentences_per_paragraph: int = 3):
    """Cria quebras de linha a cada X sentenças sem alterar o conteúdo."""
    # Normaliza espaços
    text = re.sub(r'\s+', ' ', text).strip()

    # Divide em sentenças
    sentences = re.split(r'(?<=[.!?])\s+(?=[A-Z0-9])', text)
    paragraphs = []
    buffer = []

    for sentence in sentences:
        buffer.append(sentence.strip())
        if len(buffer) >= max_sentences_per_paragraph:
            paragraphs.append(" ".join(buffer))
            buffer = []

    # Último bloco
    if buffer:
        paragraphs.append(" ".join(buffer))

    # Junta os parágrafos com linhas em branco entre eles
    return "\n\n".join(paragraphs)

def format_transcription_file(path: str):
    if not os.path.exists(path):
        print("❌ Caminho inválido.")
        return

    print("🧠 Formatando transcrição localmente (modo offline)...")
    start = time.time()

    with open(path, "r", encoding="utf-8", errors="ignore") as f:
        raw = f.read()

    formatted = add_paragraph_breaks(raw, max_sentences_per_paragraph=3)

    base, ext = os.path.splitext(path)
    out_path = f"{base}__formatted.md"
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(formatted)

    elapsed = time.time() - start
    m, s = divmod(int(elapsed), 60)
    print(f"✅ Formatação concluída! Tempo: {m}m{s:02d}s")
    print(f"📄 Arquivo salvo em: {out_path}")

if __name__ == "__main__":
    print("🧾 Formatador de transcrições (adiciona quebras de linha e parágrafos)")
    path = input("📂 Caminho do arquivo (.md ou .txt): ").strip()
    format_transcription_file(path)
