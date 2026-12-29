from PIL import Image
import os

icon_source = r"C:\Users\gelne\.gigacode-desktop\uploads\1794513873266-radiohost_101100.ico"
output = r"C:\Users\gelne\Desktop\Папка с проектами\Радиолюбительский_Журнал_UD6AUO\app.ico"

img = Image.open(icon_source)
print(f"Source size: {img.size}, mode: {img.mode}")

# Сохраняем с явными размерами
img.save(output, format='ICO')
print(f"Saved: {os.path.getsize(output)} bytes")

# Проверяем
import subprocess
subprocess.run([r"C:\Program Files\WindowsApps\PythonSoftwareFoundation.Python.3.12_3.12.2800.0_x64__qbz5n2kfra8p0\python.exe", "-c", 
    "from PIL import Image; img=Image.open(r'C:\\Users\\gelne\\Desktop\\Папка с проектами\\Радиолюбительский_Журнал_UD6AUO\\app.ico'); print(img.size, img.info.get('sizes', 'no sizes'))"],
    capture_output=True, text=True)
