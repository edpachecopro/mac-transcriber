# settings_gui.py
import os, json, sounddevice as sd, objc
from Cocoa import NSWindow, NSTextField, NSPopUpButton, NSButton, NSView, NSApplication, NSOpenPanel
from Cocoa import NSRunningApplication, NSApplicationActivateIgnoringOtherApps

ROOT = os.path.dirname(__file__)
SETTINGS_PATH = os.path.join(ROOT, "settings.json")

def ensure_settings():
    if not os.path.exists(SETTINGS_PATH):
        with open(SETTINGS_PATH, "w") as f:
            json.dump({
                "default_folder": os.path.join(ROOT, "output"),
                "device_name": "BlackHole",
                "whisper_model": "small",
                "silence_timeout": 60
            }, f, indent=4)
    with open(SETTINGS_PATH, "r") as f:
        return json.load(f)

def save_settings(data):
    with open(SETTINGS_PATH, "w") as f:
        json.dump(data, f, indent=4)

class SettingsWindow(NSWindow):
    def init(self):
        frame = ((200.0, 500.0), (420.0, 300.0))
        self = objc.super(SettingsWindow, self).initWithContentRect_styleMask_backing_defer_(
            frame, 15, 2, False
        )
        self.setTitle_("Settings")
        self.buildUI()
        return self

    def buildUI(self):
        settings = ensure_settings()
        view = NSView.alloc().initWithFrame_(((0, 0), (420, 300)))
        self.setContentView_(view)

        y = 250
        # Input device
        device_label = self.make_label("Input device:", 20, y)
        view.addSubview_(device_label)

        self.device_menu = NSPopUpButton.alloc().initWithFrame_pullsDown_(((180, y), (200, 24)), False)
        for d in sd.query_devices():
            self.device_menu.addItemWithTitle_(d["name"])
        if settings.get("device_name"):
            self.device_menu.selectItemWithTitle_(settings["device_name"])
        view.addSubview_(self.device_menu)

        # Whisper model
        y -= 40
        model_label = self.make_label("Whisper model:", 20, y)
        view.addSubview_(model_label)

        self.model_menu = NSPopUpButton.alloc().initWithFrame_pullsDown_(((180, y), (200, 24)), False)
        for m in ["tiny", "base", "small", "medium", "large"]:
            self.model_menu.addItemWithTitle_(m)
        self.model_menu.selectItemWithTitle_(settings.get("whisper_model", "small"))
        view.addSubview_(self.model_menu)

        # Silence timeout
        y -= 40
        timeout_label = self.make_label("Silence timeout (s):", 20, y)
        view.addSubview_(timeout_label)

        self.timeout_field = NSTextField.alloc().initWithFrame_(((180, y), (200, 24)))
        self.timeout_field.setStringValue_(str(settings.get("silence_timeout", 60)))
        view.addSubview_(self.timeout_field)

        # Default folder
        y -= 40
        folder_label = self.make_label("Default folder:", 20, y)
        view.addSubview_(folder_label)

        self.folder_field = NSTextField.alloc().initWithFrame_(((180, y), (200, 24)))
        self.folder_field.setStringValue_(settings.get("default_folder", os.path.join(ROOT, "output")))
        view.addSubview_(self.folder_field)

        choose_btn = NSButton.alloc().initWithFrame_(((385, y), (24, 24)))
        choose_btn.setTitle_("Select")
        choose_btn.setAction_("chooseFolder:")
        choose_btn.setTarget_(self)
        view.addSubview_(choose_btn)

        # Save
        y -= 60
        save_btn = NSButton.alloc().initWithFrame_(((160, y), (100, 32)))
        save_btn.setTitle_("Save")
        save_btn.setAction_("saveSettings:")
        save_btn.setTarget_(self)
        view.addSubview_(save_btn)

    def make_label(self, text, x, y):
        lbl = NSTextField.alloc().initWithFrame_(((x, y), (150, 24)))
        lbl.setStringValue_(text)
        lbl.setBezeled_(False)
        lbl.setDrawsBackground_(False)
        lbl.setEditable_(False)
        lbl.setSelectable_(False)
        return lbl

    def chooseFolder_(self, sender):
        panel = NSOpenPanel.openPanel()
        panel.setCanChooseFiles_(False)
        panel.setCanChooseDirectories_(True)
        panel.setAllowsMultipleSelection_(False)
        if panel.runModal() == 1:
            folder_url = panel.URLs()[0]
            self.folder_field.setStringValue_(str(folder_url.path()))

    def saveSettings_(self, sender):
        data = {
            "device_name": self.device_menu.titleOfSelectedItem(),
            "whisper_model": self.model_menu.titleOfSelectedItem(),
            "silence_timeout": int(self.timeout_field.stringValue()),
            "default_folder": self.folder_field.stringValue(),
        }
        save_settings(data)
        print("✅ Settings updated:", data)
        self.close()

def open_settings_window():
    app = NSApplication.sharedApplication()
    NSRunningApplication.currentApplication().activateWithOptions_(NSApplicationActivateIgnoringOtherApps)
    window = SettingsWindow.alloc().init()
    window.makeKeyAndOrderFront_(None)
    app.run()
