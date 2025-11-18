import os
import sys
import json
import threading
import time
import random
import string
import traceback
import logging
import webbrowser
import urllib.parse
from PyQt5.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, 
    QPushButton, QTableWidget, QTableWidgetItem, QHeaderView, QTextEdit, 
    QTabWidget, QSplitter, QListWidget, QListWidgetItem, QAbstractItemView,
    QMessageBox, QFileDialog, QDialog, QStyledItemDelegate, QStatusBar,
    QApplication, QMenu, QAction
)
from PyQt5.QtCore import (QTimer, QThread, QThreadPool, pyqtSignal, Qt, QObject, QEvent,
                         QRunnable, pyqtSlot, QSize, QSettings, QUrl, QDateTime)
from PyQt5.QtGui import (QBrush, QColor, QPalette, QPainter, QIcon, QTextOption,
                        QImage, QPixmap, QTextCursor, QKeyEvent)

from ..database.db_manager import DatabaseManager
from ..utils.screenshot import take_screenshot, ocr_image
from ..utils.clipboard import get_clipboard_text
from ..websocket.ws_client import WebSocketClient  # 修改导入路径

# 导入管理器类
from ..managers.question_manager import QuestionManager
from ..managers.answer_finder import AnswerFinder
from ..managers.identity_manager import IdentityManager
from ..managers.data_manager import DataManager

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] [MainWindow] %(message)s',
    handlers=[
        logging.FileHandler('main_window.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger('main_window')

# 添加自定义信号类，用于线程间通信
class UploadSignals(QObject):
    upload_finished = pyqtSignal(int, str)  # id_text_id, image_path
    upload_error = pyqtSignal(str)  # error_message

class ImageLabel(QLabel):
    """自定义图像标签，用于显示截图"""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAlignment(Qt.AlignCenter)
        self.setStyleSheet("border: 1px solid #cccccc;")
        self.setMinimumSize(200, 150)
        self.setScaledContents(True)
    
    def set_image(self, image_path):
        """设置图像"""
        if image_path and os.path.exists(image_path):
            # 使用QImage先加载并转换图像以避免libpng警告
            image = QImage(image_path)
            pixmap = QPixmap.fromImage(image)
            # 保持宽高比例
            self.setPixmap(pixmap.scaled(self.width(), self.height(), Qt.KeepAspectRatio))
        else:
            self.clear()


class QATableWidget(QTableWidget):
    """自定义表格控件，用于显示问题答案对"""
    delete_row_signal = pyqtSignal(int)  # 删除行信号
    
    def __init__(self, parent=None):
        super().__init__(0, 2, parent)
        self.setHorizontalHeaderLabels(["题目内容", "答案"])
        
        # 设置两列均自适应填充剩余宽度
        self.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        
        self.verticalHeader().setVisible(False)
        self.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.setEditTriggers(QAbstractItemView.DoubleClicked | QAbstractItemView.EditKeyPressed)
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.customContextMenuRequested.connect(self.show_context_menu)
        self.cellClicked.connect(self.on_cell_clicked)
        self.cellDoubleClicked.connect(self.on_cell_double_clicked)
        self.image_paths = {}  # 存储题号对应的图片路径
        
        # 设置行高
        self.verticalHeader().setDefaultSectionSize(80)  # 设置默认行高为80像素
        
        # 保存图片窗口的引用，防止被垃圾回收
        self.image_window = None
        
        # 设置文本自动换行
        self.setWordWrap(True)
        
        # 当前正在编辑的单元格
        self.current_editor = None
        
        # 自定义单元格编辑器
        self.setItemDelegate(QAItemDelegate(self))
    
    def keyPressEvent(self, event):
        """处理键盘事件"""
        if event.key() == Qt.Key_Delete:
            selected_rows = set(index.row() for index in self.selectedIndexes())
            for row in sorted(selected_rows, reverse=True):
                self.delete_row_signal.emit(row)
        else:
            super().keyPressEvent(event)
    
    def show_context_menu(self, pos):
        """显示右键菜单"""
        menu = QMenu(self)
        delete_action = QAction("删除", self)
        menu.addAction(delete_action)
        
        # 获取点击位置的行
        item = self.itemAt(pos)
        if item is not None:
            row = item.row()
            delete_action.triggered.connect(lambda: self.delete_row_signal.emit(row))
            menu.exec_(self.mapToGlobal(pos))
    
    def on_cell_clicked(self, row, column):
        """单元格点击事件"""
        pass  # 保留方法但不执行任何操作
    
    def on_cell_double_clicked(self, row, column):
        """单元格双击事件"""
        if column in [0, 1]:  # 只处理第一列（识别文字）和第二列（答案）
            # 监控编辑器的创建
            QTimer.singleShot(10, self.connect_to_editor)
    
    def connect_to_editor(self):
        """连接到当前的单元格编辑器"""
        # 获取当前的编辑器
        editor = self.findChild(QTextEdit)
        if editor:
            self.current_editor = editor
            # 设置编辑器属性
            editor.setWordWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
            editor.setAcceptRichText(False)
            editor.setLineWrapMode(QTextEdit.WidgetWidth)
            
            # 清除当前选择
            cursor = editor.textCursor()
            cursor.clearSelection()
            
            # 将光标移动到文本末尾
            cursor.movePosition(QTextCursor.End)
            editor.setTextCursor(cursor)
            
            # 使用QTimer延迟执行，确保在编辑器完全初始化后执行
            QTimer.singleShot(10, lambda: self.ensure_cursor_at_end(editor))
    
    def ensure_cursor_at_end(self, editor):
        """确保光标在文本末尾且没有选中内容"""
        if editor:
            cursor = editor.textCursor()
            cursor.clearSelection()
            cursor.movePosition(QTextCursor.End)
            editor.setTextCursor(cursor)
    
    def show_image_fullscreen(self, image_path):
        """全屏显示图片"""
        # 如果已经有窗口打开，先关闭它
        if self.image_window is not None:
            self.image_window.close()
        
        # 创建一个新窗口
        self.image_window = QWidget()
        self.image_window.setWindowTitle("截图全图")
        self.image_window.setWindowFlags(Qt.Window | Qt.WindowStaysOnTopHint)
        
        # 创建布局
        layout = QVBoxLayout(self.image_window)
        
        # 创建图像标签
        image_label = QLabel()
        image_label.setAlignment(Qt.AlignCenter)
        
        # 加载图片 - 使用QImage避免libpng警告
        image = QImage(image_path)
        pixmap = QPixmap.fromImage(image)
        
        # 使用图片的自然大小
        image_label.setPixmap(pixmap)
        
        # 添加关闭按钮
        close_btn = QPushButton("关闭")
        close_btn.clicked.connect(self.image_window.close)
        
        # 添加到布局
        layout.addWidget(image_label)
        layout.addWidget(close_btn)
        
        # 显示窗口
        self.image_window.setLayout(layout)
        self.image_window.resize(pixmap.width() + 50, pixmap.height() + 80)  # 添加一些边距
        self.image_window.show()



class QAItemDelegate(QStyledItemDelegate):
    """自定义单元格代理，用于处理编辑行为"""
    def __init__(self, parent=None):
        super().__init__(parent)
    
    def createEditor(self, parent, option, index):
        """创建编辑器"""
        if index.column() in [0, 1]:  # 只为识别文字和答案列创建文本编辑器
            editor = QTextEdit(parent)
            editor.setWordWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
            editor.setAcceptRichText(False)
            editor.setLineWrapMode(QTextEdit.WidgetWidth)
            return editor
        return super().createEditor(parent, option, index)
    
    def setEditorData(self, editor, index):
        """设置编辑器数据"""
        if index.column() in [0, 1] and isinstance(editor, QTextEdit):
            value = index.model().data(index, Qt.EditRole)
            editor.setText(value)
            # 将光标移动到文本末尾
            cursor = editor.textCursor()
            cursor.movePosition(QTextCursor.End)
            editor.setTextCursor(cursor)
        else:
            super().setEditorData(editor, index)
    
    def setModelData(self, editor, model, index):
        """将编辑器数据设置到模型"""
        if index.column() in [0, 1] and isinstance(editor, QTextEdit):
            model.setData(index, editor.toPlainText(), Qt.EditRole)
        else:
            super().setModelData(editor, model, index)


class MainWindow(QMainWindow):
    """主窗口"""
    def __init__(self):
        """初始化主窗口"""
        super().__init__()
        
        # 初始化数据成员
        self.db_manager = DatabaseManager()
        self.current_id_card = ""  # 当前选中的身份证号
        self.qa_data = {}  # 当前问题答案数据
        self.temp_qa_data = {}  # 临时数据（尚未保存到数据库的）
        self.last_update_time = QDateTime.currentDateTime()  # 记录最后更新时间
        
        # 初始化WebSocket客户端
        self.websocket_client = WebSocketClient(url='ws://116.62.132.252:9000')  # 使用本地服务器地址
        self.websocket_client.thread.connected.connect(self.on_websocket_connected)
        self.websocket_client.thread.disconnected.connect(self.on_websocket_disconnected)
        self.websocket_client.thread.message_received.connect(self.on_websocket_message)
        self.websocket_client.thread.error_occurred.connect(self.on_websocket_error)
        
        # 设置UI - 先初始化UI，确保UI组件已创建
        self.init_ui()
        
        # 创建管理器实例 - UI初始化后再创建管理器
        self.question_manager = QuestionManager(self, self.db_manager)
        self.answer_finder = AnswerFinder(self, self.db_manager)
        self.identity_manager = IdentityManager(self, self.db_manager)
        self.data_manager = DataManager(self, self.db_manager)
        
        # 设置管理器的WebSocket客户端
        if hasattr(self.question_manager, 'set_websocket_client'):
            self.question_manager.set_websocket_client(self.websocket_client)
        
        # 管理器初始化后再连接信号
        self.setup_connections()
        
        # 加载身份证列表
        self.identity_manager.load_all()
        
        # 启动WebSocket客户端
        self.websocket_client.start()
        
        # 自动检查更新的定时器（每30秒检查一次）
        self.update_timer = QTimer(self)
        self.update_timer.timeout.connect(self.data_manager.check_updates)
        self.update_timer.start(30000)  # 30000毫秒 = 30秒
    
    def init_ui(self):
        """初始化用户界面"""
        self.setWindowTitle("身份证信息管理系统")
        self.setMinimumSize(1050, 600)  # 确保最小宽度能容纳左侧750像素+右侧250像素+窗口边框
        self.resize(1050, 700)  # 设置初始窗口大小
        
        # 创建主布局
        central_widget = QWidget()
        main_layout = QHBoxLayout(central_widget)
        
        # 左侧面板 - 问题答案管理
        left_panel = QWidget()
        left_layout = QVBoxLayout(left_panel)
        
        # 功能按钮区域
        function_layout = QHBoxLayout()
        self.screenshot_btn = QPushButton("截图 (F1)")
        self.add_question_btn = QPushButton("添加题目")
        self.clear_btn = QPushButton("删除全部")
        self.save_btn = QPushButton("保存题目")
        self.settings_btn = QPushButton("设置")
        self.baidu_search_btn = QPushButton("百度搜索所有API题目")
        function_layout.addWidget(self.screenshot_btn)
        function_layout.addWidget(self.add_question_btn)
        function_layout.addWidget(self.clear_btn)
        function_layout.addWidget(self.save_btn)
        function_layout.addWidget(self.settings_btn)
        function_layout.addWidget(self.baidu_search_btn)
        
        # 问题答案表格
        self.qa_table = QATableWidget()
        
        # 添加到左侧布局
        left_layout.addLayout(function_layout)
        left_layout.addWidget(self.qa_table)
        
        # 右侧面板 - 身份证管理
        right_panel = QWidget()
        right_layout = QVBoxLayout(right_panel)
        
        # 身份证号输入区域
        id_input_layout = QHBoxLayout()
        id_label = QLabel("身份证号:")
        self.id_input = QLineEdit()
        self.id_input.textChanged.connect(self.on_id_card_changed)
        id_input_layout.addWidget(id_label)
        id_input_layout.addWidget(self.id_input)
        
        # 按钮区域
        button_layout = QHBoxLayout()
        self.search_btn = QPushButton("查找")
        self.add_btn = QPushButton("新增")
        self.delete_btn = QPushButton("删除")
        self.refresh_btn = QPushButton("刷新")
        button_layout.addWidget(self.search_btn)
        button_layout.addWidget(self.add_btn)
        button_layout.addWidget(self.delete_btn)
        button_layout.addWidget(self.refresh_btn)
        
        # 身份证列表
        self.id_table = QTableWidget(0, 1)
        self.id_table.setHorizontalHeaderLabels(["身份证号码"])
        self.id_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.id_table.verticalHeader().setVisible(False)
        self.id_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.id_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.id_table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.id_table.customContextMenuRequested.connect(self.show_id_context_menu)
        
        # 添加到右侧布局
        right_layout.addLayout(id_input_layout)
        right_layout.addLayout(button_layout)
        right_layout.addWidget(self.id_table)
        
        # 创建分割器
        splitter = QSplitter(Qt.Horizontal)
        splitter.addWidget(left_panel)
        splitter.addWidget(right_panel)
        
        # 设置左侧面板(答题区)宽度为750像素，右侧面板(身份证区)宽度为250像素
        splitter.setSizes([750, 250])  # 固定像素宽度，左侧750像素，右侧250像素
        
        # 添加到主布局
        main_layout.addWidget(splitter)
        
        self.setCentralWidget(central_widget)
        
        # 安装事件过滤器，用于捕获F1快捷键
        self.installEventFilter(self)
    
    def eventFilter(self, obj, event):
        """事件过滤器，用于捕获F1快捷键"""
        if event.type() == QEvent.KeyPress:
            key_event = QKeyEvent(event)
            if key_event.key() == Qt.Key_F1:
                self.question_manager.take_screenshot()
                return True
        return super().eventFilter(obj, event)
    
    def update_answer(self, row, column):
        """更新答案和问题内容
        
        Args:
            row: 行索引
            column: 列索引
        """
        # 获取单元格组件
        question_item = self.qa_table.item(row, 0)
        answer_item = self.qa_table.item(row, 1)
        
        if not question_item or not answer_item:
            return
            
        qa_id = question_item.data(Qt.UserRole)  # 从第一列（题目内容）获取ID
        
        # 如果是问题列（第一列）
        if column == 0:
            question = question_item.text()
            logger.debug(f"检测到问题变更: row={row}, column={column}, qa_id={qa_id}, question_length={len(question)}")
            
            # 如果qa_id有效，更新数据库
            if qa_id is not None and qa_id > 0:
                # 获取原始问题
                old_question = ""
                if qa_id in self.qa_data:
                    old_question = self.qa_data[qa_id].get('question', '')
                
                # 只有问题有变化时才更新
                if question != old_question:
                    logger.info(f"用户修改了问题: ID={qa_id}, 旧问题长度={len(old_question)}, 新问题长度={len(question)}")
                    
                    # 更新数据库
                    update_success = self.db_manager.update_id_text_question(qa_id, question)
                    
                    if update_success:
                        logger.info(f"数据库更新成功: ID={qa_id}")
                        
                        # 更新本地数据
                        if qa_id in self.qa_data:
                            self.qa_data[qa_id]['question'] = question
                        
                        # 通过WebSocket广播更新
                        if self.websocket_client and self.websocket_client.is_connected() and self.current_id_card:
                            logger.info(f"广播更新问题: ID={qa_id}, 身份证号={self.current_id_card}")
                            try:
                                logger.debug(f"向WebSocket服务器发送update_question消息: qa_id={qa_id}, 问题长度={len(question)}")
                                self.websocket_client.update_question(
                                    self.current_id_card,
                                    qa_id,
                                    question
                                )
                                logger.debug(f"update_question消息已发送到WebSocket客户端队列")
                            except Exception as e:
                                logger.error(f"发送update_question消息失败: {e}")
                        else:
                            logger.warning(f"WebSocket客户端未连接，无法广播更新问题: ID={qa_id}")
                    else:
                        logger.error(f"数据库更新失败: ID={qa_id}")
                else:
                    logger.debug(f"问题未变更，跳过更新: ID={qa_id}")
            
            # 如果是临时数据，更新临时数据
            elif qa_id == -1 and self.current_id_card in self.temp_qa_data:
                # TODO: 处理临时数据的问题更新
                pass
                
        # 如果是答案列（第二列）
        elif column == 1:
            answer = answer_item.text()
            question = question_item.text()  # 从第一列获取问题内容
            
            logger.debug(f"检测到答案变更: row={row}, column={column}, qa_id={qa_id}, answer_length={len(answer)}")
            
            # 如果qa_id有效，更新数据库
            if qa_id is not None and qa_id > 0:
                # 获取原始答案
                old_answer = ""
                if qa_id in self.qa_data:
                    old_answer = self.qa_data[qa_id].get('answer', '')
                
                # 只有答案有变化时才更新
                if answer != old_answer:
                    logger.info(f"用户修改了答案: ID={qa_id}, 旧答案长度={len(old_answer)}, 新答案长度={len(answer)}")
                    
                    # 更新数据库 - 将from_api参数设置为True，以同时更新jietu_liebiao表
                    update_success = self.db_manager.update_qa_answer(qa_id, answer, from_api=True)
                    
                    if update_success:
                        logger.info(f"数据库更新成功: ID={qa_id}")
                        
                        # 更新本地数据
                        if qa_id in self.qa_data:
                            self.qa_data[qa_id]['answer'] = answer
                        
                        # 通过WebSocket广播更新
                        if self.websocket_client and self.websocket_client.is_connected() and self.current_id_card:
                            logger.info(f"广播更新答案: ID={qa_id}, 身份证号={self.current_id_card}")
                            try:
                                logger.debug(f"向WebSocket服务器发送update_answer消息: qa_id={qa_id}, 答案长度={len(answer)}")
                                self.websocket_client.update_answer(
                                    self.current_id_card,
                                    qa_id,
                                    answer
                                )
                                logger.debug(f"update_answer消息已发送到WebSocket客户端队列")
                            except Exception as e:
                                logger.error(f"发送update_answer消息失败: {e}")
                        else:
                            logger.warning(f"WebSocket客户端未连接，无法广播更新答案: ID={qa_id}")
                    else:
                        logger.error(f"数据库更新失败: ID={qa_id}")
                else:
                    logger.debug(f"答案未变更，跳过更新: ID={qa_id}")
            
            # 如果是临时数据，更新临时数据
            elif qa_id == -1 and self.current_id_card in self.temp_qa_data:
                # 更新临时数据
                for i, (id, q, a, img_path) in enumerate(self.temp_qa_data[self.current_id_card]['data']):
                    if q == question:
                        logger.info(f"更新临时数据: question={q[:20]}..., 旧答案长度={len(a)}, 新答案长度={len(answer)}")
                        self.temp_qa_data[self.current_id_card]['data'][i] = (id, q, answer, img_path)
                        break
    
    def closeEvent(self, event):
        """关闭窗口事件"""
        try:
            logger.info("开始处理窗口关闭事件")
            
            # 使用QTimer保存临时数据，避免卡顿UI
            def save_data_and_cleanup():
                try:
                    # 保存临时数据
                    logger.info("保存临时数据...")
                    self.data_manager.save_temp_qa_data()
                    logger.info("临时数据已保存")
                    
                    # 如果当前有选中的身份证号，发送取消选择消息
                    if self.current_id_card and self.websocket_client and self.websocket_client.is_connected():
                        try:
                            logger.info(f"发送取消选择身份证消息: {self.current_id_card}")
                            self.websocket_client.unselect_id_card(self.current_id_card)
                            logger.info(f"已向WebSocket服务器发送取消选择身份证: {self.current_id_card}")
                        except Exception as e:
                            logger.error(f"向WebSocket服务器发送取消选择身份证失败: {e}")
                    
                    # 关闭WebSocket客户端
                    if self.websocket_client:
                        logger.info("正在关闭WebSocket客户端...")
                        # 设置最大等待时间为500毫秒
                        self.websocket_client.stop()
                        # 释放WebSocket客户端资源
                        self.websocket_client = None
                        logger.info("WebSocket客户端已关闭")
                    
                except Exception as e:
                    logger.error(f"关闭过程中出错: {e}", exc_info=True)
                finally:
                    # 确保应用程序正常退出
                    logger.info("应用程序将在1秒后退出")
                    QTimer.singleShot(1000, lambda: QApplication.quit())
            
            # 在后台执行清理工作
            QTimer.singleShot(0, save_data_and_cleanup)
            
            # 立即接受关闭事件，不等待清理完成
            event.accept()
            logger.info("窗口关闭事件已接受")
            
        except Exception as e:
            logger.error(f"处理窗口关闭事件时出错: {e}", exc_info=True)
            event.accept()  # 确保窗口能关闭
    
    def show_settings(self):
        """显示设置对话框"""
        menu = QMenu(self)
        
        # 显示菜单
        menu.exec_(self.settings_btn.mapToGlobal(self.settings_btn.rect().bottomLeft()))
    
    def show_id_context_menu(self, pos):
        """显示身份证号码右键菜单"""
        selected_items = self.id_table.selectedItems()
        if not selected_items:
            return
            
        menu = QMenu(self)
        
        # 获取选中的身份证号码
        id_number = selected_items[0].text()
        
        # 添加删除选项
        delete_action = QAction("删除", self)
        delete_action.triggered.connect(self.identity_manager.delete)
        menu.addAction(delete_action)
        
        # 添加清除所有问题选项
        clear_all_action = QAction("清除所有问题", self)
        clear_all_action.triggered.connect(self.data_manager.clear_all_questions)
        menu.addAction(clear_all_action)
        
        menu.exec_(self.id_table.mapToGlobal(pos))
    
    def on_websocket_connected(self, client_id: str):
        """WebSocket连接成功回调"""
        logger.info(f"WebSocket连接成功，客户端ID: {client_id}")
        self.set_status_message("WebSocket服务器连接成功", 5000)
        
        # 如果当前有选中的身份证号，发送选择消息
        if self.current_id_card:
            try:
                self.websocket_client.select_id_card(self.current_id_card)
                logger.info(f"已向WebSocket服务器发送当前身份证: {self.current_id_card}")
            except Exception as e:
                logger.error(f"向WebSocket服务器发送身份证失败: {e}")
            
    def on_websocket_disconnected(self):
        """WebSocket断开连接回调"""
        logger.info("WebSocket连接已断开")
        self.set_status_message("WebSocket服务器连接已断开", 5000)
        
    def on_websocket_message(self, message_type: str, message_data: dict):
        """处理WebSocket消息"""
        logger.debug(f"收到WebSocket消息: type={message_type}, data={str(message_data)[:100]}...")
        
        try:
            if message_type == 'add_question':
                self.question_manager.handle_add_question_message(message_data)
            elif message_type == 'delete_question':
                self.question_manager.handle_delete_question_message(message_data)
            elif message_type == 'update_answer':
                self.question_manager.handle_update_answer_message(message_data)
            elif message_type == 'update_question':
                self.question_manager.handle_update_question_message(message_data)
            elif message_type == 'clear_all':
                logger.info(f"收到clear_all消息: {message_data}")
                self.question_manager.handle_clear_all_message(message_data)
        except Exception as e:
            logger.error(f"处理WebSocket消息时出错: {e}", exc_info=True)
            
    def on_websocket_error(self, error_message: str):
        """处理WebSocket错误"""
        logger.error(f"WebSocket错误: {error_message}")
        self.set_status_message(f"WebSocket错误: {error_message}", 5000)
        
    def set_status_message(self, message: str, timeout: int = 0):
        """设置状态栏消息"""
        self.statusBar().showMessage(message, timeout)

    def on_id_card_changed(self, text):
        """处理身份证号变化"""
        self.question_manager.set_id_card(text)

    def setup_connections(self):
        """设置信号连接"""
        # 连接身份证管理按钮
        self.search_btn.clicked.connect(self.identity_manager.search)
        self.add_btn.clicked.connect(self.identity_manager.add)
        self.delete_btn.clicked.connect(self.identity_manager.delete)
        self.refresh_btn.clicked.connect(self.identity_manager.refresh)  # 连接刷新按钮
        
        # 连接身份证表格选择事件
        self.id_table.itemClicked.connect(self.identity_manager.select)
        
        self.screenshot_btn.clicked.connect(self.question_manager.take_screenshot)
        self.add_question_btn.clicked.connect(self.question_manager.add_from_clipboard)
        self.clear_btn.clicked.connect(self.data_manager.clear)
        self.save_btn.clicked.connect(self.data_manager.save)
        self.settings_btn.clicked.connect(self.show_settings)
        self.baidu_search_btn.clicked.connect(self.search_api_questions_in_baidu)  # 连接百度搜索按钮
        
        self.qa_table.delete_row_signal.connect(self.data_manager.delete_selected)
        self.qa_table.cellChanged.connect(self.update_answer)
        
        # 设置IdentityManager的连接
        self.identity_manager.setup_connections()

    def search_api_questions_in_baidu(self):
        """在百度中搜索当前身份证下通过API获取的所有题目"""
        if not self.current_id_card:
            QMessageBox.warning(self, "警告", "请先选择一个身份证号码")
            return
            
        if not self.qa_data:
            QMessageBox.warning(self, "警告", "当前身份证下没有题目")
            return
            
        # 获取当前身份证下的所有题目
        try:
            # 从数据库中获取当前身份证下的所有题目，带from_api标记
            api_questions = self.db_manager.get_api_questions_by_id(self.current_id_card)
            
            if not api_questions:
                QMessageBox.information(self, "提示", "当前身份证下没有通过API获取答案的题目")
                return
                
            logger.info(f"找到{len(api_questions)}个通过API获取答案的题目")
            
            # 在百度中搜索每个题目
            for question_id, question, answer in api_questions:
                # 去除题目中的换行符和多余空格，以便搜索
                search_question = question.strip().replace('\n', ' ').replace('\r', '')
                
                # 构建百度搜索URL
                search_url = f"https://www.baidu.com/s?wd={urllib.parse.quote(search_question)}"
                
                # 使用系统默认浏览器打开搜索URL
                webbrowser.open_new_tab(search_url)
            
            QMessageBox.information(self, "搜索完成", f"已在浏览器中打开{len(api_questions)}个标签页进行搜索")
            
        except Exception as e:
            logger.error(f"搜索API题目时出错: {e}", exc_info=True)
            QMessageBox.critical(self, "错误", f"搜索API题目时出错: {e}")