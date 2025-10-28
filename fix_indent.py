with open("gui_app.py", "r") as f:
    text = f.read().replace("\t", "    ")
with open("gui_app.py", "w") as f:
    f.write(text)
print("✅ Tabs convertidos em espaços!")
