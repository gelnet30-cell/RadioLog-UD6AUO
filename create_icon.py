from PIL import Image
import os

icon_path = r"C:\Users\gelne\.gigacode-desktop\uploads\1794513873266-radiohost_101100.ico"
output_path = r"C:\Users\gelne\Desktop\Папка с проектами\Радиолюбительский_Журнал_UD6AUO\app.ico"

try:
    img = Image.open(icon_path)
    # Создаём иконку с разными размерами
    sizes = [16, 20, 24, 32, 40, 48, 64, 128, 256]
    img.save(output_path, format='ICO', sizes=[(s, s) for s in sizes])
    print("Иконка создана успешно")
except ImportError:
    from tkinter import messagebox
    print("PIL не установлен, копируем оригинал")
    import shutil
    shutil.copy2(icon_path, output_path)
    print("Скопировано")
