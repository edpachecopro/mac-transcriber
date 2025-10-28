import objc
from Cocoa import (
    NSApplication, NSStatusBar, NSVariableStatusItemLength,
    NSMenu, NSMenuItem, NSObject
)
import threading, subprocess, time, os, re, sys, signal, json

SCRIPT_PATH   = os.path.join(os.path.dirname(__file__), "main_gui.py")
SETTINGS_PATH = os.path.join(os.path.dirname(__file__), "settings.json")

class RecorderGUI(NSObject):
    def applicationDidFinishLaunching_(self, notification):
        self.status_bar  = NSStatusBar.systemStatusBar()
        self.status_item = self.status_bar.statusItemWithLength_(NSVariableStatusItemLength)
        self.status_item.button().setTitle_("🎙️ Ready")

        self.is_recording = False
        self.is_paused    = False
        self.start_time   = None
        self.timer_thread = None
        self.proc         = None
        self.stdout_thread = None
        self.last_folder  = None

        self._build_default_menu()
        self.status_item.setMenu_(self.menu)

    # ========= Menus =========
    def _make_item(self, title, action):
        item = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(title, action, "")
        item.setTarget_(self)
        return item

    def _build_default_menu(self):
        self.menu = NSMenu.alloc().init()
        self.menu.addItem_(self._make_item("▶️ Start Recording", "startRecording:"))
        self.menu.addItem_(self._make_item("📁 Last Recording", "openLastRecording:"))
        self.menu.addItem_(self._make_item("📂 Default Folder", "openDefaultFolder:"))
        self.menu.addItem_(self._make_item("⚙️ Settings", "openSettings:"))
        self.menu.addItem_(self._make_item("❌ Quit", "terminate:"))

    def _build_recording_menu(self):
        self.menu = NSMenu.alloc().init()
        if not self.is_paused:
            self.menu.addItem_(self._make_item("⏸️ Pause Recording", "pauseRecording:"))
        else:
            self.menu.addItem_(self._make_item("🔁 Resume Recording", "resumeRecording:"))
        self.menu.addItem_(self._make_item("⏹️ Stop Recording", "stopRecording:"))
        self.menu.addItem_(self._make_item("⚙️ Settings", "openSettings:"))
        self.menu.addItem_(self._make_item("❌ Quit", "terminate:"))

    def _set_title_on_main(self, text):
        # Evita travamentos de thread ao atualizar a UI
        self.status_item.button().performSelectorOnMainThread_withObject_waitUntilDone_(
            "setTitle:", text, False
        )

    # ========= Ações =========
    def startRecording_(self, sender):
        if self.is_recording:
            return
        self.is_recording = True
        self.is_paused    = False
        self.start_time   = time.time()
        self._set_title_on_main("🎙️ 00:00")

        # Inicia cronômetro em thread separada (não congela ao abrir o menu)
        self.timer_thread = threading.Thread(target=self._timer_loop, daemon=True)
        self.timer_thread.start()

        # Inicia backend e captura stdout para progresso
        self.stdout_thread = threading.Thread(target=self._run_backend_and_track, daemon=True)
        self.stdout_thread.start()

        # Troca para menu de gravação
        self._build_recording_menu()
        self.status_item.setMenu_(self.menu)

    def _timer_loop(self):
        while self.is_recording:
            if not self.is_paused:
                elapsed = int(time.time() - self.start_time)
                mins, secs = divmod(elapsed, 60)
                self._set_title_on_main(f"🎙️ {mins:02d}:{secs:02d}")
            time.sleep(1)

    def _run_backend_and_track(self):
        # Executa o main_gui.py em subprocess e monitora o stdout para progresso
        self.proc = subprocess.Popen(
            ["python3", SCRIPT_PATH],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1
        )

        progress = 0

        for line in self.proc.stdout:
            # espelha no terminal do VS Code pra debug
            sys.stdout.write(line)
            sys.stdout.flush()

            # Mapeamento simples de progresso
            if "Transcrevendo com Whisper" in line:
                progress = max(progress, 10)
            elif "Transcrição concluída" in line:
                progress = max(progress, 30)
            elif "Formatando transcrição" in line or "Formatando transcrição" in line or "Formatando" in line:
                progress = max(progress, 50)
            elif "Gerando resumos" in line or "Gerando resumo" in line:
                progress = max(progress, 80)
            elif "✅ Transcrição, formatação e resumo salvos" in line:
                progress = 100
                m = re.search(r"salvos em:\s*(.+)", line)
                if m:
                    self.last_folder = m.group(1).strip()

            # Exibe progresso no menubar somente quando não estiver gravando (pós-stop)
            if not self.is_recording:
                if progress < 100:
                    self._set_title_on_main(f"🤖 Processing {progress}%")

        # Final do processo
        self.proc.wait()
        self.proc = None
        self.is_recording = False
        self.is_paused = False

        # Se terminou processamento, mostra Done e volta ao menu default
        self._set_title_on_main("✅ Done")
        time.sleep(2)
        self._set_title_on_main("🎙️ Ready")
        self._build_default_menu()
        self.status_item.setMenu_(self.menu)

    def pauseRecording_(self, sender):
        if self.is_recording and not self.is_paused and self.proc and self.proc.pid:
            try:
                os.kill(self.proc.pid, signal.SIGSTOP)  # pausa o processo inteiro
                self.is_paused = True
                self._set_title_on_main("⏸️ Paused")
                # Reconstroi menu (mostra Resume)
                self._build_recording_menu()
                self.status_item.setMenu_(self.menu)
            except Exception as e:
                print(f"⚠️ Erro ao pausar: {e}")

    def resumeRecording_(self, sender):
        if self.is_recording and self.is_paused and self.proc and self.proc.pid:
            try:
                os.kill(self.proc.pid, signal.SIGCONT)  # continua o processo
                self.is_paused = False
                # volta a mostrar cronômetro; timer_loop continua rodando
                # Reconstroi menu (mostra Pause)
                self._build_recording_menu()
                self.status_item.setMenu_(self.menu)
            except Exception as e:
                print(f"⚠️ Erro ao retomar: {e}")

    def stopRecording_(self, sender):
        # Stop "gracioso": envia SIGINT (equivale a Ctrl+C no backend),
        # que faz o main_gui.py encerrar a gravação, salvar .wav e seguir para transcrição/resumo.
        if self.is_recording and self.proc and self.proc.pid:
            try:
                self.is_recording = False
                self.is_paused = False
                self._set_title_on_main("🤖 Processing 0%")
                os.kill(self.proc.pid, signal.SIGINT)
                # não matamos o processo: deixamos o loop do stdout atualizar a % até "Done"
                # menu volta ao default quando o subprocess terminar (_run_backend_and_track)
            except Exception as e:
                print(f"⚠️ Erro ao parar: {e}")

    # ========= atalhos =========
    def openDefaultFolder_(self, sender):
        try:
            with open(SETTINGS_PATH, "r") as f:
                s = json.load(f)
            folder = s.get("default_folder", "")
            if folder and os.path.exists(folder):
                subprocess.run(["open", folder])
            else:
                print("⚠️ Pasta padrão não encontrada.")
        except Exception as e:
            print(f"⚠️ Erro ao abrir pasta padrão: {e}")

    def openLastRecording_(self, sender):
        if self.last_folder and os.path.exists(self.last_folder):
            subprocess.run(["open", self.last_folder])
        else:
            print("⚠️ Nenhuma gravação anterior encontrada.")

    def openSettings_(self, sender):
        print("⚙️ Settings (implementaremos a janela na próxima etapa).")

if __name__ == "__main__":
    app = NSApplication.sharedApplication()
    delegate = RecorderGUI.alloc().init()
    app.setDelegate_(delegate)
    app.run()
