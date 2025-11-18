import os
import sys
import uuid
import re
import requests
import base64
import hashlib
import time
import json
from PIL import Image, ImageGrab, ImageEnhance, ImageFilter
from PyQt5.QtWidgets import QApplication, QWidget, QLabel, QVBoxLayout, QPushButton, QMessageBox
from PyQt5.QtCore import Qt, QRect, QPoint, QEventLoop
from PyQt5.QtGui import QPainter, QPen, QColor, QGuiApplication, QPixmap, QCursor

from .ftp_utils import FTPManager

# 有道智云OCR API配置
YOUDAO_URL = 'https://openapi.youdao.com/ocrapi'
APP_KEY = '367ff842c0d3eec5'
APP_SECRET = '39vEaajt5eqwnZNyx6lBZg1S4yvsLOMo'

# 检查网络连接是否可用
NETWORK_AVAILABLE = True
try:
    # 简单测试网络连接
    requests.get("https://www.baidu.com", timeout=3)
except Exception as e:
    NETWORK_AVAILABLE = False
    print(f"网络连接不可用: {e}")

def truncate(q):
    """截断字符串，用于有道API签名"""
    if q is None:
        return None
    size = len(q)
    return q if size <= 20 else q[0:10] + str(size) + q[size - 10:size]

def encrypt(signStr):
    """加密签名字符串"""
    hash_algorithm = hashlib.sha256()
    hash_algorithm.update(signStr.encode('utf-8'))
    return hash_algorithm.hexdigest()

def do_request(data):
    """发送请求到有道API"""
    headers = {'Content-Type': 'application/x-www-form-urlencoded'}
    return requests.post(YOUDAO_URL, data=data, headers=headers)

class ScreenshotTool(QWidget):
    def __init__(self, parent=None, on_save_callback=None):
        super().__init__(parent, Qt.Window | Qt.FramelessWindowHint)
        
        # 设置窗口属性
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        
        # 初始化变量
        self.begin = QPoint()
        self.end = QPoint()
        self.is_drawing = False
        self.rubberBand = None
        self.screenshot = None
        self.screenshot_path = None  # 初始化为None
        self.on_save_callback = on_save_callback
        self.remote_url = None
        self.additional_text = ""
        
        # 事件循环
        self.eventLoop = QEventLoop()
        
        # 确保保存目录存在
        self.screenshot_dir = os.path.join(os.path.expanduser("~"), "screenshots")
        os.makedirs(self.screenshot_dir, exist_ok=True)
        
        # 获取屏幕尺寸
        screen = QApplication.primaryScreen()
        self.screen_pixmap = screen.grabWindow(0)
        self.setGeometry(screen.geometry())
        
        # 显示十字光标
        self.setCursor(Qt.CrossCursor)
        
        # 显示窗口
        self.showFullScreen()
    
    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.begin = event.pos()
            self.end = event.pos()
            self.is_drawing = True
            self.update()
    
    def mouseMoveEvent(self, event):
        if self.is_drawing:
            self.end = event.pos()
            self.update()
    
    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self.is_drawing:
            self.end = event.pos()
            self.is_drawing = False
            self.take_screenshot()
            self.hide()
            self.eventLoop.quit()
    
    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.hide()
            self.eventLoop.quit()
    
    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        
        # 绘制屏幕背景
        painter.drawPixmap(self.rect(), self.screen_pixmap)
        
        # 绘制半透明遮罩
        painter.fillRect(self.rect(), QColor(0, 0, 0, 100))
        
        if self.is_drawing:
            # 绘制选择框
            rect = QRect(self.begin, self.end)
            
            # 清除选择区域的半透明背景，显示原始屏幕内容
            painter.setCompositionMode(QPainter.CompositionMode_Source)
            painter.drawPixmap(rect, self.screen_pixmap, rect)
            
            # 绘制红色边框
            painter.setCompositionMode(QPainter.CompositionMode_SourceOver)
            painter.setPen(QPen(QColor(255, 0, 0), 2))
            painter.drawRect(rect)
    
    def take_screenshot(self):
        """捕获屏幕上选定区域的截图"""
        if self.begin == self.end:
            return
        
        # 确保begin是左上角，end是右下角
        x1, y1 = min(self.begin.x(), self.end.x()), min(self.begin.y(), self.end.y())
        x2, y2 = max(self.begin.x(), self.end.x()), max(self.begin.y(), self.end.y())
        
        # 从已捕获的屏幕截取选定区域
        self.screenshot = self.screen_pixmap.copy(x1, y1, x2-x1, y2-y1)
        
        # 保存截图到本地
        filename = f"{uuid.uuid4()}.png"
        self.screenshot_path = os.path.join(self.screenshot_dir, filename)
        self.screenshot.save(self.screenshot_path, 'png')
    
    def get_screenshot_path(self):
        """返回截图的本地路径"""
        # 确保即使截图未完成也返回None而不是抛出异常
        return self.screenshot_path if hasattr(self, 'screenshot_path') else None
    
    def exec_(self):
        """执行截图工具的事件循环"""
        self.show()
        self.eventLoop.exec_()
        # 返回本地路径，如果没有截图则返回None
        return self.get_screenshot_path()

def take_screenshot():
    """截取屏幕区域并返回图片路径或URL"""
    # 创建截图工具
    app = QApplication.instance() or QApplication(sys.argv)
    screenshot_tool = ScreenshotTool()
    
    # 执行截图
    image_path = screenshot_tool.exec_()
    
    # 检查是否获取到有效的截图路径
    if image_path is None:
        print("截图已取消或发生错误")
        return None
    
    return image_path

def get_screenshot_dir():
    """返回截图保存目录的路径"""
    screenshots_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), 'screenshots')
    os.makedirs(screenshots_dir, exist_ok=True)
    return screenshots_dir

def preprocess_image(image):
    """预处理图像以提高OCR识别率"""
    # 转换为灰度图
    gray_image = image.convert('L')
    
    # 增强对比度
    enhancer = ImageEnhance.Contrast(gray_image)
    enhanced_image = enhancer.enhance(2.0)  # 增强对比度2倍
    
    # 二值化处理
    threshold = 150
    binary_image = enhanced_image.point(lambda x: 0 if x < threshold else 255, '1')
    
    # 轻微模糊处理，减少噪点
    smoothed_image = binary_image.filter(ImageFilter.SMOOTH)
    
    return smoothed_image

def clean_text(text):
    """清理OCR识别结果，移除非中文字符和乱码"""
    if not text:
        return ""
    
    # 保留中文、数字、英文字母、常用标点符号
    pattern = r'[^\u4e00-\u9fa5a-zA-Z0-9.,，。、；：''""《》？！（）]+'
    cleaned_text = re.sub(pattern, ' ', text)
    
    # 移除多余空格
    cleaned_text = re.sub(r'\s+', ' ', cleaned_text).strip()
    
    return cleaned_text

def ocr_image(image_path):
    """OCR识别图片中的文字"""
    try:
        # 检查图片路径是否有效
        if not image_path:
            print("图片路径为空")
            return ""
            
        # 检查是否是远程URL
        if image_path and (image_path.startswith('http') or image_path.startswith('ftp') or image_path.startswith('sftp')):
            # 如果是远程URL，我们需要先下载图片
            import requests
            import tempfile
            
            try:
                # 对于HTTP URL
                if image_path.startswith('http'):
                    response = requests.get(image_path, stream=True, timeout=10)
                    if response.status_code == 200:
                        # 创建临时文件
                        with tempfile.NamedTemporaryFile(delete=False, suffix='.png') as temp_file:
                            temp_path = temp_file.name
                            # 写入图片数据
                            for chunk in response.iter_content(1024):
                                temp_file.write(chunk)
                        
                        # 使用临时文件进行OCR
                        try:
                            from .youdao_ocr import recognize_text
                            result = recognize_text(temp_path)
                            if result:
                                # 删除临时文件
                                try:
                                    os.unlink(temp_path)
                                except:
                                    pass
                                return result
                        except Exception as e:
                            print(f"有道OCR识别失败: {str(e)}")
                            
                            # 删除临时文件
                            try:
                                os.unlink(temp_path)
                            except:
                                pass
                # 对于FTP URL
                elif image_path.startswith('ftp'):
                    # 使用youdao_ocr中的函数处理FTP URL
                    try:
                        from .youdao_ocr import recognize_text
                        result = recognize_text(image_path)
                        if result:
                            return result
                    except Exception as e:
                        print(f"处理FTP URL时出错: {str(e)}")
                        return ""
                # 对于SFTP URL
                elif image_path.startswith('sftp'):
                    print("SFTP下载功能已禁用")
                    return ""
            except Exception as e:
                print(f"下载远程图片失败: {str(e)}")
        
        # 如果是本地文件路径，直接处理
        if os.path.exists(image_path):
            # 尝试使用有道OCR
            try:
                from .youdao_ocr import recognize_text
                result = recognize_text(image_path)
                if result:
                    return result
            except Exception as e:
                print(f"有道OCR识别失败: {str(e)}")
                return ""
        else:
            print(f"图片文件不存在: {image_path}")
        
        # 如果所有OCR方法都失败，返回空字符串
        print("所有OCR方法都失败，返回空字符串")
        return ""
    except Exception as e:
        print(f"OCR识别错误: {str(e)}")
        return "" 