from PyQt5.QtWidgets import QApplication, QMessageBox, QStatusBar, QTableWidgetItem
from PyQt5.QtGui import QColor
from PyQt5.QtCore import QTimer, Qt
import os
import traceback
import logging
import re
from src.utils.screenshot import take_screenshot as utils_take_screenshot, ocr_image
from src.utils.clipboard import get_clipboard_text

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] [QuestionManager] %(message)s',
    handlers=[
        logging.FileHandler('question_manager.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger('question_manager')

class QuestionManager:
    """题目管理类，负责添加题目的相关功能"""
    
    def __init__(self, main_window, db_manager):
        """初始化题目管理器
        
        Args:
            main_window: 主窗口引用
            db_manager: 数据库管理器引用
        """
        self.main_window = main_window
        self.db_manager = db_manager
        self.websocket_client = None  # WebSocket客户端
    
    def set_websocket_client(self, websocket_client):
        """设置WebSocket客户端

        Args:
            websocket_client: WebSocket客户端实例
        """
        self.websocket_client = websocket_client
        
        # 连接WebSocket客户端的信号
        self.websocket_client.question_added.connect(self.on_remote_question_added)
        self.websocket_client.question_deleted.connect(self.on_remote_question_deleted)
        self.websocket_client.answer_updated.connect(self.on_remote_answer_updated)
        self.websocket_client.question_updated.connect(self.on_remote_question_updated)
        self.websocket_client.all_questions_cleared.connect(self.on_remote_clear_all)
        logger.info("已连接WebSocket客户端信号")
    
    def handle_websocket_message(self, message_type, message_data, sender_id):
        """处理来自WebSocket的消息
        
        Args:
            message_type: 消息类型
            message_data: 消息数据
            sender_id: 发送者ID
        """
        # 忽略自己发送的消息
        if sender_id and sender_id == self.websocket_client.client_id:
            logger.info(f"忽略自己发送的消息: {message_type}")
            return
            
        logger.info(f"处理WebSocket消息: {message_type}")
        
        try:
            # 处理添加问题消息
            if message_type == "add_question":
                self.handle_add_question_message(message_data)
            # 处理删除问题消息
            elif message_type == "delete_question":
                self.handle_delete_question_message(message_data)
            # 处理更新答案消息
            elif message_type == "update_answer":
                self.handle_update_answer_message(message_data)
            # 处理更新问题消息
            elif message_type == "update_question":
                self.handle_update_question_message(message_data)
            # 处理清除所有问题消息
            elif message_type == "clear_all":
                self.handle_clear_all_message(message_data)
        except Exception as e:
            logger.error(f"处理WebSocket消息出错: {e}", exc_info=True)
    
    def handle_add_question_message(self, message_data):
        """处理添加问题消息
        
        Args:
            message_data: 消息数据
        """
        try:
            id_text_id = message_data.get("id_text_id")
            id_number = message_data.get("id_number")
            question = message_data.get("question", "")
            answer = message_data.get("answer", "")
            img_path = message_data.get("img_path", "")
            
            # 移除当前身份证号检查，允许接收所有题目更新
            logger.info(f"远程添加问题: ID={id_text_id}, 身份证号={id_number}, 问题={question[:30]}...")
            
            # 检查内存中是否已有该身份证号的数据
            if id_number not in self.main_window.temp_qa_data:
                # 初始化该身份证号的临时数据
                self.main_window.temp_qa_data[id_number] = {}
            
            # 将新题目添加到临时数据中
            if isinstance(self.main_window.temp_qa_data[id_number], dict):
                self.main_window.temp_qa_data[id_number][id_text_id] = {
                    'question': question,
                    'answer': answer,
                    'image_path': img_path,
                    'type': "选择题" if len(question.split('\n')[0]) > 12 else "名词解释"
                }
            
            # 如果当前选中的身份证号与消息中的身份证号相同，则更新显示
            if id_number == self.main_window.current_id_card:
                # 添加到QA表格
                self.add_question_to_table(id_text_id, question, answer, img_path)
            else:
                logger.info(f"收到非当前身份证 ({id_number}) 的添加问题消息，已保存到临时数据")
        except Exception as e:
            logger.error(f"处理添加问题消息出错: {e}", exc_info=True)
    
    def handle_delete_question_message(self, message_data):
        """处理删除问题消息
        
        Args:
            message_data: 消息数据
        """
        try:
            id_text_id = message_data.get("id_text_id")
            id_number = message_data.get("id_number")
            
            # 移除当前身份证号检查，允许接收所有删除更新
            logger.info(f"远程删除问题: ID={id_text_id}, 身份证号={id_number}")
            
            # 检查内存中是否有该身份证号的数据
            if id_number in self.main_window.temp_qa_data and isinstance(self.main_window.temp_qa_data[id_number], dict):
                # 从临时数据中删除该题目
                if id_text_id in self.main_window.temp_qa_data[id_number]:
                    del self.main_window.temp_qa_data[id_number][id_text_id]
                    logger.info(f"从临时数据中删除题目: 身份证号={id_number}, ID={id_text_id}")
            
            # 如果当前选中的身份证号与消息中的身份证号相同，则更新显示
            if id_number == self.main_window.current_id_card:
                # 从QA表格中删除
                self.delete_question_from_table(id_text_id)
            else:
                logger.info(f"收到非当前身份证 ({id_number}) 的删除问题消息，已更新临时数据")
        except Exception as e:
            logger.error(f"处理删除问题消息出错: {e}", exc_info=True)
    
    def handle_update_answer_message(self, message_data):
        """处理更新答案消息
        
        Args:
            message_data: 消息数据
        """
        try:
            id_text_id = message_data.get("id_text_id")
            id_number = message_data.get("id_number")
            answer = message_data.get("answer", "")
            
            # 移除当前身份证号检查，允许接收所有答案更新
            logger.info(f"远程更新答案: ID={id_text_id}, 身份证号={id_number}, 答案={answer[:30]}...")
            
            # 检查内存中是否有该身份证号的数据
            if id_number in self.main_window.temp_qa_data and isinstance(self.main_window.temp_qa_data[id_number], dict):
                # 更新临时数据中的答案
                if id_text_id in self.main_window.temp_qa_data[id_number]:
                    self.main_window.temp_qa_data[id_number][id_text_id]['answer'] = answer
                    logger.info(f"更新临时数据中的答案: 身份证号={id_number}, ID={id_text_id}")
            
            # 如果当前选中的身份证号与消息中的身份证号相同，则更新显示
            if id_number == self.main_window.current_id_card:
                # 更新QA表格中的答案
                self.update_answer_in_table(id_text_id, answer)
            else:
                logger.info(f"收到非当前身份证 ({id_number}) 的更新答案消息，已更新临时数据")
        except Exception as e:
            logger.error(f"处理更新答案消息出错: {e}", exc_info=True)
            
    def handle_update_question_message(self, message_data):
        """处理更新问题消息
        
        Args:
            message_data: 消息数据
        """
        try:
            id_text_id = message_data.get("id_text_id")
            id_number = message_data.get("id_number")
            question = message_data.get("question", "")
            
            # 移除当前身份证号检查，允许接收所有问题更新
            logger.info(f"远程更新问题: ID={id_text_id}, 身份证号={id_number}, 问题={question[:30]}...")
            
            # 检查内存中是否有该身份证号的数据
            if id_number in self.main_window.temp_qa_data and isinstance(self.main_window.temp_qa_data[id_number], dict):
                # 更新临时数据中的问题
                if id_text_id in self.main_window.temp_qa_data[id_number]:
                    self.main_window.temp_qa_data[id_number][id_text_id]['question'] = question
                    logger.info(f"更新临时数据中的问题: 身份证号={id_number}, ID={id_text_id}")
            
            # 如果当前选中的身份证号与消息中的身份证号相同，则更新显示
            if id_number == self.main_window.current_id_card:
                # 更新QA表格中的问题
                self.update_question_in_table(id_text_id, question)
            else:
                logger.info(f"收到非当前身份证 ({id_number}) 的更新问题消息，已更新临时数据")
        except Exception as e:
            logger.error(f"处理更新问题消息出错: {e}", exc_info=True)
    
    def on_remote_question_added(self, id_number: str, id_text_id: int, question: str, answer: str, image_path: str):
        """处理远程添加问题的消息"""
        logger.info(f"收到远程添加问题: id_number={id_number}, id_text_id={id_text_id}")
        try:
            # 检查是否是当前选中的身份证号
            if id_number == self.main_window.current_id_card:
                # 检查问题是否已存在
                for row in range(self.main_window.qa_table.rowCount()):
                    item = self.main_window.qa_table.item(row, 0)
                    if item and item.data(Qt.UserRole) == id_text_id:
                        logger.info(f"问题ID={id_text_id}已存在，不重复添加")
                        return
                
                # 添加到UI表格
                self.add_question_to_table(id_text_id, question, answer, image_path)
                
                # 添加到本地数据
                # 根据文本长度确定问题类型（仅在后台记录）
                lines = question.split('\n')
                first_line = lines[0].strip() if lines else question
                question_type = "名词解释" if len(first_line) <= 12 else "选择题"
                
                self.main_window.qa_data[id_text_id] = {
                    'question': question,
                    'answer': answer,
                    'image_path': image_path,
                    'type': question_type
                }
                
                # 更新状态栏
                self.main_window.statusBar().showMessage(f"收到新问题: {first_line[:30]}...", 3000)
                logger.info("已更新UI显示新问题")
        except Exception as e:
            logger.error(f"处理远程添加问题时出错: {e}", exc_info=True)
    
    def on_remote_question_deleted(self, id_number: str, id_text_id: int):
        """处理远程删除问题的消息"""
        logger.info(f"收到远程删除问题: id_number={id_number}, id_text_id={id_text_id}")
        try:
            # 检查是否是当前选中的身份证号
            if id_number == self.main_window.current_id_card:
                # 查找并删除对应的行
                for row in range(self.main_window.qa_table.rowCount()):
                    item = self.main_window.qa_table.item(row, 0)
                    if item and item.data(Qt.UserRole) == id_text_id:
                        logger.info(f"从UI中删除问题行: {row}")
                        self.main_window.qa_table.removeRow(row)
                        
                        # 从本地数据中移除
                        if id_text_id in self.main_window.qa_data:
                            del self.main_window.qa_data[id_text_id]
                        
                        # 更新状态栏
                        self.main_window.statusBar().showMessage(f"问题ID={id_text_id}已被删除", 3000)
                        logger.info("已从UI中删除问题")
                        return
                
                logger.warning(f"未找到要删除的问题ID={id_text_id}")
        except Exception as e:
            logger.error(f"处理远程删除问题时出错: {e}", exc_info=True)
    
    def on_remote_answer_updated(self, id_number: str, id_text_id: int, answer: str):
        """处理远程更新答案的消息"""
        logger.info(f"收到远程更新答案: id_number={id_number}, id_text_id={id_text_id}")
        try:
            # 检查是否是当前选中的身份证号
            if id_number == self.main_window.current_id_card:
                # 更新UI表格中的答案
                updated = self.update_answer_in_table(id_text_id, answer)
                
                if updated:
                    # 更新本地数据
                    if id_text_id in self.main_window.qa_data:
                        self.main_window.qa_data[id_text_id]['answer'] = answer
                    
                    # 更新状态栏
                    self.main_window.statusBar().showMessage(f"问题ID={id_text_id}的答案已更新", 3000)
                    logger.info("已更新UI中的答案")
                else:
                    logger.warning(f"未找到要更新答案的问题ID={id_text_id}")
        except Exception as e:
            logger.error(f"处理远程更新答案时出错: {e}", exc_info=True)
    
    def on_remote_question_updated(self, id_number: str, id_text_id: int, question: str):
        """处理远程更新问题的消息"""
        logger.info(f"收到远程更新问题: id_number={id_number}, id_text_id={id_text_id}")
        try:
            # 检查是否是当前选中的身份证号
            if id_number == self.main_window.current_id_card:
                # 更新UI表格中的问题
                updated = self.update_question_in_table(id_text_id, question)
                
                if updated:
                    # 更新本地数据
                    if id_text_id in self.main_window.qa_data:
                        self.main_window.qa_data[id_text_id]['question'] = question
                    
                    # 更新状态栏
                    lines = question.split('\n')
                    first_line = lines[0].strip() if lines else question
                    self.main_window.statusBar().showMessage(f"问题ID={id_text_id}已更新: {first_line[:30]}...", 3000)
                    logger.info("已更新UI中的问题")
                else:
                    logger.warning(f"未找到要更新的问题ID={id_text_id}")
        except Exception as e:
            logger.error(f"处理远程更新问题时出错: {e}", exc_info=True)
    
    def on_remote_clear_all(self, id_number: str):
        """处理远程清除所有问题消息"""
        logger.info(f"收到远程清除所有问题消息: id_number={id_number}, 类型={type(id_number)}")
        try:
            # 记录当前身份证号，包括类型信息
            current_id = self.main_window.current_id_card
            logger.info(f"当前身份证号: {current_id}, 类型={type(current_id)}")
            
            # 检查是否是当前选中的身份证号，确保类型一致
            if str(id_number) == str(current_id):
                logger.info(f"身份证号匹配成功，开始清除数据")
                # 清空表格
                self.main_window.qa_table.setRowCount(0)
                
                # 清空本地数据
                self.main_window.qa_data = {}
                if id_number in self.main_window.temp_qa_data:
                    del self.main_window.temp_qa_data[id_number]
                
                # 更新状态栏
                self.main_window.statusBar().showMessage(f"所有问题已被远程清除", 3000)
                logger.info("已清空表格和本地数据")
            else:
                logger.warning(f"身份证号不匹配: 消息中={id_number}, 当前选中={current_id}")
        except Exception as e:
            logger.error(f"处理远程清除所有问题消息时出错: {e}", exc_info=True)
    
    def handle_clear_all_message(self, message_data):
        """处理清除所有问题消息
        
        Args:
            message_data: 消息数据
        """
        try:
            id_number = message_data.get("id_number")
            
            # 移除当前身份证号检查，允许接收所有清空消息
            logger.info(f"远程清空所有问题: 身份证号={id_number}")
            
            # 检查内存中是否有该身份证号的数据
            if id_number in self.main_window.temp_qa_data:
                # 清空临时数据
                self.main_window.temp_qa_data[id_number] = {}
                logger.info(f"清空临时数据: 身份证号={id_number}")
            
            # 如果当前选中的身份证号与消息中的身份证号相同，则更新显示
            if id_number == self.main_window.current_id_card:
                # 清空表格
                self.main_window.qa_table.setRowCount(0)
                # 清空当前数据
                self.main_window.qa_data = {}
                # 更新状态栏消息
                self.main_window.statusBar().showMessage("远程操作: 所有问题已被清空", 3000)
            else:
                logger.info(f"收到非当前身份证 ({id_number}) 的清空问题消息，已更新临时数据")
        except Exception as e:
            logger.error(f"处理清空所有问题消息出错: {e}", exc_info=True)
    
    def remove_question_numbers(self, text):
        """去除题目前面的序号（1-50）和横线
        
        支持的序号格式：
        - 数字 + 点号：1. 2. 3. ... 50.
        - 数字 + 顿号：1、2、3、... 50、
        - 数字 + 空格：1 2 3 ... 50
        - 数字 + 其他符号：1) 2) 3) ... 50)
        
        支持的横线格式：
        - 长破折号：— (em dash, U+2014)
        - 短横线：- (hyphen, U+002D)
        - 横线前后可能有空格
        
        Args:
            text (str): 原始文本
            
        Returns:
            str: 去除序号和横线后的文本
        """
        if not text:
            return text
        
        lines = text.split('\n')
        cleaned_lines = []
        
        for line in lines:
            cleaned_line = line
            
            # 先去除行首的横线（— 或 -），横线前后可能有空格
            # 匹配：可选空白 + 横线（— 或 -）+ 可选空白
            dash_pattern = r'^[\s]*[—\-]+\s*'
            cleaned_line = re.sub(dash_pattern, '', cleaned_line)
            
            # 再去除行首的序号模式（1-50）
            # 匹配格式：可选空白 + 数字(1-50) + 分隔符(点号/顿号/空格/括号等) + 可选空白
            # 分隔符包括：. 、。，, ) ）] 】空格等
            number_pattern = r'^[\s]*([1-9]|[1-4][0-9]|50)[\.、。，,)\）\]】\s]+\s*'
            cleaned_line = re.sub(number_pattern, '', cleaned_line)
            
            cleaned_lines.append(cleaned_line)
        
        return '\n'.join(cleaned_lines)
    
    def take_screenshot(self):
        """截图并OCR识别题目"""
        if not self.main_window.current_id_card:
            QMessageBox.warning(self.main_window, "警告", "请先选择一个身份证号码")
            return
        
        # 使用简单的方式隐藏窗口
        self.main_window.hide()
        QApplication.processEvents()  # 确保UI更新
        
        # 截图
        image_path = utils_take_screenshot()
        
        # 立即恢复窗口
        self.main_window.show()
        QApplication.processEvents()  # 确保UI更新
        
        if not image_path:
            logger.warning("截图被取消或截图过程中出现错误")
            return
        
        # 直接在主线程中处理OCR和数据保存，避免线程问题
        try:
            # OCR识别
            text = ""
            try:
                # 先进行OCR识别，将结果存储到question变量
                text = ocr_image(image_path) or ""
                logger.info(f"OCR识别结果: '{text[:50]}...'")
            except Exception as e:
                logger.error(f"OCR识别出错: {str(e)}")
                QMessageBox.warning(self.main_window, "警告", f"OCR识别出错: {str(e)}\n将继续保存截图但没有文字识别")
            
            # 存储识别结果到question变量
            question = text.strip()
            
            # 去除题目前面的序号（1-50）
            question = self.remove_question_numbers(question)
            logger.info(f"去除序号后的题目: '{question[:50]}...'")
            
            # 根据文本长度确定问题类型 (≤12字符为名词解释，>12为选择题)
            lines = question.split('\n')
            first_line = lines[0].strip() if lines else question
            question_type = "名词解释" if len(first_line) <= 12 else "选择题"
            logger.info(f"根据文本长度({len(first_line)})确定问题类型为: {question_type}")
            
            # 先不查找答案，直接保存到数据库，答案留空
            answer = ""
            
            # 保存到数据库
            id_text_id = self.db_manager.add_qa_pair(self.main_window.current_id_card, question, answer, "", question_type)
            
            # 如果保存失败
            if id_text_id is None:
                QMessageBox.warning(self.main_window, "警告", "保存数据时发生错误")
                return
            
            # 优先更新UI，让用户立即看到结果
            row = self.update_ui_after_add(id_text_id, question, answer, image_path)
            
            # 使用状态栏显示消息，而不是弹出对话框
            status_bar = self.main_window.statusBar()
            if not status_bar:
                self.main_window.setStatusBar(QStatusBar())
                status_bar = self.main_window.statusBar()
            
            status_bar.showMessage("截图已成功保存", 3000)  # 显示3秒
            
            # 通过WebSocket广播新问题
            if self.websocket_client and self.websocket_client.is_connected():
                logger.info(f"广播新问题: ID={id_text_id}")
                self.websocket_client.add_question(
                    self.main_window.current_id_card,
                    id_text_id,
                    question,
                    answer,
                    image_path
                )
            
            # 直接查找答案并更新UI
            if row >= 0 and question:
                logger.info(f"开始为截图题目查找答案")
                # 确保即使数据库中没有找到答案，也会尝试使用API
                answer = self.main_window.answer_finder.find_answer(row, id_text_id, question)
                logger.info(f"截图题目答案查找结果: {'找到答案' if answer else '未找到答案'}")
                if answer:
                    logger.info(f"成功为截图题目找到答案：{answer[:30]}...")
            
        except Exception as e:
            logger.error(f"处理截图时出错: {e}", exc_info=True)
            QMessageBox.warning(self.main_window, "错误", f"处理截图时出错: {str(e)}")
    
    def add_from_clipboard(self):
        """从剪贴板添加题目"""
        if not self.main_window.current_id_card:
            QMessageBox.warning(self.main_window, "警告", "请先选择一个身份证号码")
            return
        
        # 从剪贴板获取文本
        question = get_clipboard_text()
        if not question.strip():
            QMessageBox.warning(self.main_window, "警告", "剪贴板中没有文本内容")
            return

        # 去除题目前面的序号（1-50）
        question = self.remove_question_numbers(question.strip())
        logger.info(f"去除序号后的题目: '{question[:50]}...'")

        # 根据文本长度确定问题类型 (≤12字符为名词解释，>12为选择题)
        lines = question.split('\n')
        first_line = lines[0].strip() if lines else question
        question_type = "名词解释" if len(first_line) <= 12 else "选择题"
        logger.info(f"根据文本长度({len(first_line)})确定问题类型为: {question_type}")
        
        # 先不查找答案，直接保存到数据库，答案留空
        answer = ""
        
        # 保存到数据库
        id_text_id = self.db_manager.add_qa_pair(self.main_window.current_id_card, question, answer, "", question_type)
        
        # 如果保存失败
        if id_text_id is None:
            QMessageBox.warning(self.main_window, "警告", "保存数据时发生错误")
            return
        
        # 更新UI，但跳过WebSocket广播，稍后手动广播
        row = self.update_ui_after_add(id_text_id, question, answer, "", skip_broadcast=True)
        
        # 使用状态栏显示消息，而不是弹出对话框
        status_bar = self.main_window.statusBar()
        if not status_bar:
            self.main_window.setStatusBar(QStatusBar())
            status_bar = self.main_window.statusBar()
        
        status_bar.showMessage("题目已成功添加", 3000)  # 显示3秒
        
        # 直接查找答案并更新UI
        if question:
            logger.info(f"开始为题目查找答案")
            # 确保即使数据库中没有找到答案，也会尝试使用API
            answer = self.main_window.answer_finder.find_answer(row, id_text_id, question)
            logger.info(f"题目答案查找结果: {'找到答案' if answer else '未找到答案'}")
            if answer:
                logger.info(f"成功为题目找到答案：{answer[:30]}...")
                
                # 通过WebSocket广播题目和答案 - 一次性广播完整信息，避免重复广播
                if self.websocket_client and self.websocket_client.is_connected():
                    try:
                        logger.info(f"广播添加题目及答案: ID={id_text_id}")
                        # 使用add_question广播完整信息（包含答案）
                        self.websocket_client.add_question(
                            self.main_window.current_id_card,
                            id_text_id,
                            question,
                            answer,
                            ""
                        )
                        logger.debug(f"add_question消息(含答案)已发送: id_number={self.main_window.current_id_card}, id_text_id={id_text_id}")
                    except Exception as e:
                        logger.error(f"广播新题目及答案失败: {e}", exc_info=True)
                else:
                    logger.warning(f"WebSocket客户端未连接，无法广播新题目及答案: ID={id_text_id}")
            else:
                # 如果没找到答案，只广播题目信息
                if self.websocket_client and self.websocket_client.is_connected():
                    try:
                        logger.info(f"广播新问题: ID={id_text_id}")
                        self.websocket_client.add_question(
                            self.main_window.current_id_card,
                            id_text_id,
                            question,
                            "",
                            ""
                        )
                        logger.debug(f"add_question消息已发送: id_number={self.main_window.current_id_card}, id_text_id={id_text_id}")
                    except Exception as e:
                        logger.error(f"广播新问题失败: {e}", exc_info=True)
    
    def update_ui_after_add(self, id_text_id, question, answer, image_path, skip_broadcast=False):
        """添加题目后更新UI界面

        Args:
            id_text_id (int): 数据库中的ID
            question (str): 问题文本
            answer (str): 答案文本
            image_path (str): 图片路径
            skip_broadcast (bool): 是否跳过WebSocket广播

        Returns:
            int: 添加的行号，如果添加失败则返回-1
        """
        try:
            # 添加一行
            row = self.main_window.qa_table.rowCount()
            self.main_window.qa_table.insertRow(row)
            
            # 根据文本长度确定问题类型（仅在后台记录，不显示）
            lines = question.split('\n')
            first_line = lines[0].strip() if lines else question
            question_type = "名词解释" if len(first_line) <= 12 else "选择题"
            
            # 添加题目内容（第一列）
            question_item = QTableWidgetItem(question)
            question_item.setTextAlignment(Qt.AlignTop | Qt.AlignLeft)  # 文字顶部左对齐
            question_item.setData(Qt.UserRole, id_text_id)  # 存储QA ID在用户数据中（不显示）
            self.main_window.qa_table.setItem(row, 0, question_item)
            
            # 添加答案（第二列）
            answer_item = QTableWidgetItem(answer)
            answer_item.setTextAlignment(Qt.AlignTop | Qt.AlignLeft)  # 文字顶部左对齐
            self.main_window.qa_table.setItem(row, 1, answer_item)
            
            # 调整行高以适应内容
            self.main_window.qa_table.resizeRowToContents(row)
            
            # 滚动到新添加的行
            self.main_window.qa_table.scrollToItem(self.main_window.qa_table.item(row, 0))
            
            # 确保UI立即更新
            QApplication.processEvents()
            
            # 更新本地数据 - 使用字典格式
            self.main_window.qa_data[id_text_id] = {
                'question': question,
                'answer': answer,
                'image_path': image_path,
                'type': question_type
            }
            
            # 通过WebSocket广播新问题 - 只有当skip_broadcast为False时才广播
            if not skip_broadcast and self.websocket_client and self.websocket_client.is_connected():
                try:
                    logger.info(f"广播新问题: ID={id_text_id}")
                    self.websocket_client.add_question(
                        self.main_window.current_id_card,
                        id_text_id,
                        question,
                        answer,
                        image_path
                    )
                    logger.debug("add_question消息已发送")
                except Exception as e:
                    logger.error(f"广播新问题失败: {e}", exc_info=True)
            
            return row
        except Exception as e:
            logger.error(f"更新UI时出错: {e}", exc_info=True)
            return -1

    def add_question(self):
        """添加问题"""
        try:
            # 检查是否选择了身份证
            if not self.main_window.current_id_card:
                QMessageBox.warning(self.main_window, "警告", "请先选择身份证")
                return
                
            # 设置默认的问题和答案
            question = ""
            answer = ""
            
            # 添加问题到数据库
            id_text_id = self.db_manager.add_id_text(self.main_window.current_id_card, question, answer)
            
            if id_text_id:
                # 添加到QA表格
                self.add_question_to_table(id_text_id, question, answer, "")
                
                # 通过WebSocket广播新问题
                if self.websocket_client:
                    try:
                        logger.info(f"广播新问题: ID={id_text_id}")
                        # 检查是哪种类型的WebSocket客户端
                        if hasattr(self.websocket_client, "send_add_question"):
                            # PyQt WebSocket客户端
                            self.websocket_client.send_add_question({
                                "id_text_id": id_text_id,
                                "id_number": self.main_window.current_id_card,
                                "question": question,
                                "answer": answer,
                                "img_path": ""
                            })
                        elif hasattr(self.websocket_client, "signals"):
                            # 另一种实现的WebSocket客户端
                            self.websocket_client.add_question(
                                self.main_window.current_id_card,
                                id_text_id,
                                question,
                                answer,
                                ""
                            )
                    except Exception as e:
                        logger.error(f"广播新问题失败: {e}", exc_info=True)
                        
                return id_text_id
        except Exception as e:
            logger.error(f"添加问题时出错: {e}", exc_info=True)
            QMessageBox.critical(self.main_window, "错误", f"添加问题时出错: {e}")
        
        return None
        
    def delete_question(self, row_index):
        """删除问题

        Args:
            row_index: 表格行索引
        """
        try:
            # 获取ID
            id_item = self.main_window.qa_table.item(row_index, 0)
            if not id_item:
                logger.warning(f"无法删除问题: 行 {row_index} 的ID项为空")
                return False
                
            # 从UserRole获取ID，而不是从text中获取
            id_text_id = id_item.data(Qt.UserRole)
            if id_text_id is None:
                logger.warning(f"无法删除问题: 行 {row_index} 的ID为空")
                return False
                
            logger.info(f"删除问题: ID={id_text_id}, 行索引={row_index}")
            
            # 从数据库中删除 - 使用正确的方法名
            success = self.db_manager.delete_qa_pair(id_text_id)
            
            if success:
                # 从表格中删除
                self.main_window.qa_table.removeRow(row_index)
                
                # 从本地数据中移除
                if id_text_id in self.main_window.qa_data:
                    del self.main_window.qa_data[id_text_id]
                
                # 通过WebSocket广播删除操作
                if self.websocket_client and self.websocket_client.is_connected():
                    try:
                        logger.info(f"广播删除问题: ID={id_text_id}")
                        # 简化WebSocket调用，直接使用标准方法
                        self.websocket_client.delete_question(
                            self.main_window.current_id_card,
                            id_text_id
                        )
                        logger.debug(f"delete_question消息已发送: id_number={self.main_window.current_id_card}, id_text_id={id_text_id}")
                    except Exception as e:
                        logger.error(f"广播删除问题失败: {e}", exc_info=True)
                else:
                    logger.warning(f"WebSocket客户端未连接，无法广播删除问题: ID={id_text_id}")
                
                # 更新状态栏
                self.main_window.statusBar().showMessage(f"问题ID={id_text_id}已删除", 3000)
                return True
                
            logger.warning(f"从数据库删除问题失败: ID={id_text_id}")
            return False
        except Exception as e:
            logger.error(f"删除问题时出错: {e}", exc_info=True)
            QMessageBox.critical(self.main_window, "错误", f"删除问题时出错: {e}")
            return False
            
    def update_answer_in_table(self, id_text_id, answer):
        """更新表格中的答案
        
        Args:
            id_text_id: 问题ID
            answer: 新答案
        """
        # 查找表格中对应ID的行
        for row in range(self.main_window.qa_table.rowCount()):
            item = self.main_window.qa_table.item(row, 0)
            if item and item.data(Qt.UserRole) == id_text_id:
                # 更新答案列（第二列）
                answer_item = self.main_window.qa_table.item(row, 1)
                if answer_item:
                    # 更新显示
                    answer_item.setText(answer)
                    
                    # 更新内存中的数据
                    if id_text_id in self.main_window.qa_data:
                        self.main_window.qa_data[id_text_id]['answer'] = answer
                    
                    # 更新数据库
                    self.db_manager.update_qa_answer(id_text_id, answer, from_api=True)
                    
                    # 更新状态栏
                    self.main_window.statusBar().showMessage(f"问题ID={id_text_id}的答案已更新", 3000)
                return True
                
        logger.warning(f"未找到ID={id_text_id}的问题，无法更新答案")
        return False
    
    def update_question_in_table(self, id_text_id, question):
        """更新表格中的问题
        
        Args:
            id_text_id: 问题ID
            question: 新问题内容
        """
        # 查找表格中对应ID的行
        for row in range(self.main_window.qa_table.rowCount()):
            item = self.main_window.qa_table.item(row, 0)
            if item and item.data(Qt.UserRole) == id_text_id:
                # 更新问题内容（第一列）
                item.setText(question)
                
                # 更新内存中的数据
                if id_text_id in self.main_window.qa_data:
                    self.main_window.qa_data[id_text_id]['question'] = question
                
                # 更新数据库
                self.db_manager.update_id_text_question(id_text_id, question)
                
                # 更新状态栏
                self.main_window.statusBar().showMessage(f"问题ID={id_text_id}的内容已更新", 3000)
                return True
                
        logger.warning(f"未找到ID={id_text_id}的问题，无法更新问题内容")
        return False
    
    def delete_question_from_table(self, id_text_id):
        """从QA表格中删除问题
        
        Args:
            id_text_id: 问题ID
        """
        logger.info(f"收到远程删除问题: ID={id_text_id}")
        
        # 查找并删除对应的行
        for row in range(self.main_window.qa_table.rowCount()):
            item = self.main_window.qa_table.item(row, 0)
            if item and item.data(Qt.UserRole) == id_text_id:
                logger.info(f"删除问题行: {row}")
                self.main_window.qa_table.removeRow(row)
                
                # 从本地数据中移除
                if id_text_id in self.main_window.qa_data:
                    del self.main_window.qa_data[id_text_id]
                
                # 更新状态栏消息
                self.main_window.statusBar().showMessage("问题已被删除", 3000)
                return
    
    def add_question_to_table(self, id_text_id, question, answer, image_path):
        """将问题添加到QA表格中
        
        Args:
            id_text_id: 问题ID
            question: 问题内容
            answer: 答案内容
            image_path: 图片路径
        """
        # 检查问题是否已存在
        for row in range(self.main_window.qa_table.rowCount()):
            item = self.main_window.qa_table.item(row, 0)
            if item and item.data(Qt.UserRole) == id_text_id:
                logger.info(f"问题 ID={id_text_id} 已存在，不重复添加")
                return
        
        # 添加到表格，但禁止WebSocket广播，因为我们会在需要时手动广播
        row = self.update_ui_after_add(id_text_id, question, answer, image_path, skip_broadcast=True)
        
        # 只有在答案为空时才查询API，避免重复请求
        if row >= 0 and question and (not answer or answer.strip() == ""):
            logger.info(f"答案为空，开始为题目查找答案")
            # 确保即使数据库中没有找到答案，也会尝试使用API
            new_answer = self.main_window.answer_finder.find_answer(row, id_text_id, question)
            logger.info(f"题目答案查找结果: {'找到答案' if new_answer else '未找到答案'}")
            if new_answer:
                logger.info(f"成功为题目找到答案：{new_answer[:30]}...")
                
                # 通过WebSocket广播答案更新
                if self.websocket_client and self.websocket_client.is_connected():
                    try:
                        logger.info(f"广播题目答案更新: ID={id_text_id}")
                        self.websocket_client.update_answer(
                            self.main_window.current_id_card,
                            id_text_id,
                            new_answer
                        )
                        logger.debug(f"update_answer消息已发送: id_number={self.main_window.current_id_card}, id_text_id={id_text_id}")
                    except Exception as e:
                        logger.error(f"广播题目答案更新失败: {e}", exc_info=True)
                else:
                    logger.warning(f"WebSocket客户端未连接，无法广播题目答案更新: ID={id_text_id}")
        else:
            logger.info(f"题目已有答案，长度={len(answer) if answer else 0}，跳过API查询")

    def set_id_card(self, id_number):
        """设置当前身份证号码
        
        Args:
            id_number: 身份证号码
        """
        logger.info(f"设置当前身份证号码: {id_number}")
        
        # 如果有WebSocket客户端，通知服务器
        if self.websocket_client and self.websocket_client.is_connected():
            try:
                # 发送选择身份证号消息
                self.websocket_client.select_id_card(id_number)
                logger.info(f"已向WebSocket服务器发送选择身份证号: {id_number}")
            except Exception as e:
                logger.error(f"向WebSocket服务器发送选择身份证号失败: {e}", exc_info=True) 