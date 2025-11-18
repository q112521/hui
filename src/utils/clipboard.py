import pyperclip
from PyQt5.QtWidgets import QApplication
from PyQt5.QtCore import QMimeData
from PyQt5.QtGui import QImage

def get_clipboard_text():
    """获取剪贴板中的文本内容"""
    try:
        return pyperclip.paste()
    except Exception as e:
        print(f"获取剪贴板文本错误: {e}")
        return ""

def set_clipboard_text(text):
    """设置剪贴板文本内容"""
    try:
        pyperclip.copy(text)
        return True
    except Exception as e:
        print(f"设置剪贴板文本错误: {e}")
        return False

def get_clipboard_image():
    """获取剪贴板中的图像内容"""
    try:
        clipboard = QApplication.clipboard()
        mime_data = clipboard.mimeData()
        
        if mime_data.hasImage():
            image = QImage(mime_data.imageData())
            return image
        return None
    except Exception as e:
        print(f"获取剪贴板图像错误: {e}")
        return None 