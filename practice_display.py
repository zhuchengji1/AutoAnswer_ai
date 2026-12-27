"""在屏幕左上角显示一张题目图片，供 AutoAnswer_ai 截取测试。"""
import ctypes
import sys
import tkinter as tk
from PIL import Image, ImageTk

try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass

image_path = sys.argv[1] if len(sys.argv) > 1 else "practice_question.png"
root = tk.Tk()
root.title("AutoAnswer 练习窗口")
root.attributes("-topmost", True)
root.bind("<Escape>", lambda _event: root.destroy())
image = ImageTk.PhotoImage(Image.open(image_path))
root.geometry(f"{image.width()}x{image.height()}+120+120")
label = tk.Label(root, image=image, bd=0)
label.pack()
root.mainloop()
