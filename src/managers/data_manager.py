from PyQt5.QtWidgets import QTableWidgetItem, QMessageBox
from PyQt5.QtCore import QDateTime, Qt, QTimer
from PyQt5.QtGui import QColor
import time
import os
import json
import shutil
import logging

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] [DataManager] %(message)s',
    handlers=[
        logging.FileHandler('data_manager.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger('data_manager')

class DataManager:
    """数据管理类，负责清除、保存、删除和加载问题答案数据"""
    
    def __init__(self, main_window, db_manager):
        """初始化数据管理器
        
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
        
        # 检查是哪种类型的WebSocket客户端
        client_class_name = websocket_client.__class__.__name__
        
        # 对于PyQt实现的WebSocket客户端
        if hasattr(websocket_client, "message_received_signal"):
            logger.info("设置PyQt WebSocket客户端，连接message_received_signal信号")
            # 连接消息接收信号
            websocket_client.message_received_signal.connect(self.handle_websocket_message)
    
    def handle_websocket_message(self, message_type, message_data, sender_id):
        """处理来自WebSocket的消息
        
        Args:
            message_type: 消息类型
            message_data: 消息数据
            sender_id: 发送者ID
        """
        # 目前数据管理器不需要处理特定的WebSocket消息
        pass
    
    def on_remote_answer_updated(self, id_text_id, answer):
        """远程更新答案回调
        
        Args:
            id_text_id: 问题ID
            answer: 新的答案内容
        """
        logger.info(f"收到远程更新答案: ID={id_text_id}")
        
        # 更新内存中的数据
        if id_text_id in self.main_window.qa_data:
            self.main_window.qa_data[id_text_id]['answer'] = answer
            
            # 更新表格中的显示
            for row in range(self.main_window.qa_table.rowCount()):
                item = self.main_window.qa_table.item(row, 0)
                if item and item.data(Qt.UserRole) == id_text_id:
                    # 更新答案
                    answer_item = self.main_window.qa_table.item(row, 1)
                    if answer_item:
                        answer_item.setText(answer)
                    
                    # 更新状态栏消息
                    self.main_window.statusBar().showMessage("答案已被更新", 3000)
                    return
    
    def clear(self):
        """清除所有题目（默认选中全部，不需要确认）"""
        if not self.main_window.current_id_card:
            QMessageBox.warning(self.main_window, "警告", "请先选择一个身份证号码")
            return
            
        # 获取所有行（而不是当前选中的行）
        total_rows = self.main_window.qa_table.rowCount()
        if total_rows == 0:
            # 没有题目，不需要操作
            return
        
        # 获取所有行的索引
        rows = list(range(total_rows))
        
        try:
            success = True
            # 从后向前删除，避免索引变化问题
            for row in sorted(rows, reverse=True):
                # 不使用确认对话框，直接删除
                row_success = self.delete_selected(row, skip_confirm=True)
                success = success and row_success
            
            if success:
                # 更新状态栏
                self.main_window.statusBar().showMessage(f"{total_rows} 个问题已成功删除", 3000)
            else:
                QMessageBox.critical(self.main_window, "错误", "删除部分或全部问题失败")
        except Exception as e:
            logger.error(f"清除所有问题时出错: {e}", exc_info=True)
            QMessageBox.critical(self.main_window, "错误", f"清除所有问题时出错: {e}")
    
    def delete_row(self, row_index):
        """删除一行数据

        Args:
            row_index: 表格行索引
        """
        try:
            # 获取ID
            id_item = self.main_window.qa_table.item(row_index, 0)
            if id_item:
                text_id = int(id_item.text())
                
                # 从数据库中删除
                success = self.db_manager.delete_id_text(text_id)
                
                if success:
                    # 从表格中删除
                    self.main_window.qa_table.removeRow(row_index)
                    
                    # 通过WebSocket广播删除操作
                    if self.websocket_client:
                        try:
                            logger.info(f"广播删除问题: ID={text_id}")
                            # 检查是哪种类型的WebSocket客户端
                            if hasattr(self.websocket_client, "send_delete_question"):
                                # PyQt WebSocket客户端
                                self.websocket_client.send_delete_question({
                                    "id_text_id": text_id,
                                    "id_number": self.main_window.current_id_card
                                })
                            elif hasattr(self.websocket_client, "signals"):
                                # 另一种实现的WebSocket客户端
                                self.websocket_client.delete_question(
                                    self.main_window.current_id_card,
                                    text_id
                                )
                        except Exception as e:
                            logger.error(f"广播删除问题失败: {e}", exc_info=True)
                    
                    return True
                else:
                    QMessageBox.critical(self.main_window, "错误", "删除失败")
                    return False
            else:
                QMessageBox.warning(self.main_window, "警告", "无法获取ID")
                return False
        except Exception as e:
            logger.error(f"删除行时出错: {e}", exc_info=True)
            QMessageBox.critical(self.main_window, "错误", f"删除行时出错: {e}")
            return False
    
    def save(self):
        """保存当前身份证下的所有问题和答案到文件"""
        if not self.main_window.current_id_card:
            QMessageBox.warning(self.main_window, "警告", "请先选择一个身份证号码")
            return
            
        # 检查目录是否存在，不存在则创建
        if not os.path.exists("backup"):
            os.makedirs("backup")
            
        # 构建文件名，使用身份证号码和当前时间
        timestamp = time.strftime("%Y%m%d%H%M%S")
        filename = f"backup/{self.main_window.current_id_card}_{timestamp}.json"
        
        # 先保存临时显示的数据
        self.save_temp_qa_data()
        
        # 从数据库中获取所有问题和答案
        qa_data = self.db_manager.get_qa_pairs_by_id(self.main_window.current_id_card)
        
        try:
            with open(filename, "w", encoding="utf-8") as f:
                json.dump(qa_data, f, ensure_ascii=False, indent=2)
            QMessageBox.information(self.main_window, "提示", f"保存成功，文件名：{filename}")
        except Exception as e:
            QMessageBox.warning(self.main_window, "警告", f"保存失败：{str(e)}")
    
    def delete_selected(self, row, skip_confirm=False):
        """删除选中的问题
        
        Args:
            row: 选中的行索引
            skip_confirm: 是否跳过确认对话框
        """
        try:
            logger.info(f"删除选中的问题: 行索引={row}")
            # 获取ID
            id_item = self.main_window.qa_table.item(row, 0)
            if not id_item:
                logger.warning(f"无法删除问题: 行 {row} 的ID项为空")
                return
            
            # 从UserRole获取ID
            id_text_id = id_item.data(Qt.UserRole)
            if id_text_id is None:
                logger.warning(f"无法删除问题: 行 {row} 的ID为空")
                return
            
            # 确认删除
            if not skip_confirm:
                reply = QMessageBox.question(
                    self.main_window, "确认", f"确定要删除选中的问题吗？",
                    QMessageBox.Yes | QMessageBox.No, QMessageBox.No
                )
                
                if reply == QMessageBox.No:
                    return False
            
            # 调用QuestionManager的delete_question方法
            success = self.main_window.question_manager.delete_question(row)
            if success:
                logger.info(f"问题已成功删除: ID={id_text_id}")
            else:
                logger.warning(f"删除问题失败: ID={id_text_id}")
            return success
        except Exception as e:
            logger.error(f"删除选中问题时出错: {e}", exc_info=True)
            QMessageBox.critical(self.main_window, "错误", f"删除问题时出错: {e}")
            return False
    
    def save_temp_qa_data(self):
        """保存临时显示的数据"""
        if not self.main_window.current_id_card:
            return
            
        # 遍历表格，更新qa_data中的答案
        for row in range(self.main_window.qa_table.rowCount()):
            text_id = self.main_window.qa_table.item(row, 0).data(Qt.UserRole)  # 从第一列的UserRole获取ID
            answer_item = self.main_window.qa_table.item(row, 1)  # 第二列是答案
            if answer_item and answer_item.text():
                answer = answer_item.text()
                # 获取之前的答案
                old_answer = ""
                if text_id in self.main_window.qa_data:
                    old_answer = self.main_window.qa_data[text_id].get('answer', '')
                
                # 只有答案发生变化时才更新
                if answer != old_answer:
                    # 更新内存中的数据
                    if text_id in self.main_window.qa_data:
                        self.main_window.qa_data[text_id]['answer'] = answer
                        # 更新数据库
                        update_success = self.db_manager.update_qa_answer(text_id, answer, from_api=True)
                        
                        # 确保数据库更新成功后再广播
                        if update_success:
                            # 通过WebSocket广播更新操作
                            if self.websocket_client and self.websocket_client.is_connected():
                                logger.info(f"广播更新答案: ID={text_id}, 身份证号={self.main_window.current_id_card}")
                                try:
                                    # 添加消息发送日志
                                    logger.debug(f"向WebSocket服务器发送update_answer消息: text_id={text_id}, 答案长度={len(answer)}")
                                    self.websocket_client.update_answer(
                                        self.main_window.current_id_card,
                                        text_id,
                                        answer
                                    )
                                    logger.debug(f"update_answer消息已发送到WebSocket客户端队列")
                                except Exception as e:
                                    logger.error(f"发送update_answer消息失败: {e}")
                            else:
                                logger.warning(f"WebSocket客户端未连接，无法广播更新答案: ID={text_id}")
                        else:
                            logger.warning(f"数据库更新失败，跳过WebSocket广播: ID={text_id}")
                    
        # 更新最后更新时间
        self.main_window.last_update_time = QDateTime.currentDateTime()
        self.main_window.temp_qa_data[self.main_window.current_id_card] = self.main_window.qa_data.copy()
    
    def load_qa_data(self):
        """加载当前身份证号码的问题答案数据"""
        if not self.main_window.current_id_card:
            return
            
        # 清空表格
        self.main_window.qa_table.setRowCount(0)
        
        # 如果有缓存的临时数据，使用缓存
        if self.main_window.current_id_card in self.main_window.temp_qa_data:
            logger.info(f"从临时数据加载身份证 {self.main_window.current_id_card} 的问题答案")
            temp_data = self.main_window.temp_qa_data[self.main_window.current_id_card]
            
            # 检查临时数据的格式 - 可能是旧格式或新格式
            if isinstance(temp_data, dict) and not any(isinstance(v, dict) for v in temp_data.values()):
                # 旧格式: 直接使用
                self.main_window.qa_data = temp_data.copy()
            else:
                # 新格式: 转换到qa_data格式
                self.main_window.qa_data = temp_data.copy()
        else:
            # 从数据库加载数据
            logger.info(f"从数据库加载身份证 {self.main_window.current_id_card} 的问题答案")
            qa_pairs = self.db_manager.get_qa_pairs_by_id(self.main_window.current_id_card)
            
            # 转换为字典格式
            qa_dict = {}
            for id_text_id, question, answer, image_path in qa_pairs:
                qa_dict[id_text_id] = {
                    'question': question,
                    'answer': answer,
                    'image_path': image_path,
                    'type': "选择题" if len(question.split('\n')[0]) > 12 else "名词解释"
                }
            self.main_window.qa_data = qa_dict
            
        # 将数据加载到表格
        for text_id, item in self.main_window.qa_data.items():
            row = self.main_window.qa_table.rowCount()
            self.main_window.qa_table.insertRow(row)
            
            # 设置题目内容（第一列）
            question_item = QTableWidgetItem(item['question'])
            question_item.setTextAlignment(Qt.AlignTop | Qt.AlignLeft)  # 文字顶部左对齐
            question_item.setData(Qt.UserRole, text_id)  # 存储QA ID在用户数据中（不显示）
            self.main_window.qa_table.setItem(row, 0, question_item)
            
            # 设置答案（第二列）
            answer_item = QTableWidgetItem(item['answer'] if item['answer'] else "")
            answer_item.setTextAlignment(Qt.AlignTop | Qt.AlignLeft)  # 文字顶部左对齐
            self.main_window.qa_table.setItem(row, 1, answer_item)
            
        logger.info(f"已加载 {len(self.main_window.qa_data)} 条问题答案到表格")
    
    def check_updates(self):
        """检查并更新表格中的答案"""
        if not self.main_window.current_id_card or not self.main_window.qa_data:
            return
            
        # 获取当前身份证的所有问题答案数据
        qa_pairs = self.db_manager.get_qa_pairs_by_id(self.main_window.current_id_card)
        
        # 建立ID与答案的映射
        updated_data = {}
        for id_text_id, question, answer, image_path in qa_pairs:
            # 只收集有答案的数据
            if answer and answer.strip():
                updated_data[id_text_id] = {
                    'question': question,
                    'answer': answer,
                    'image_path': image_path
                }
        
        if updated_data:
            # 检查更新并更新表格
            for text_id, item in updated_data.items():
                # 检查内存中的数据是否需要更新
                if text_id in self.main_window.qa_data:
                    # 如果答案不同，则更新
                    if self.main_window.qa_data[text_id]['answer'] != item['answer']:
                        # 更新内存中的数据
                        self.main_window.qa_data[text_id]['answer'] = item['answer']
                        
                        # 在表格中查找对应的行
                        for row in range(self.main_window.qa_table.rowCount()):
                            row_id = self.main_window.qa_table.item(row, 0).data(Qt.UserRole)  # 从UserRole获取ID
                            if row_id == text_id:
                                # 更新表格中的答案（第二列）
                                answer_item = self.main_window.qa_table.item(row, 1)
                                if answer_item:
                                    answer_item.setText(item['answer'])
                                break
            
        # 更新最后更新时间
        self.main_window.last_update_time = QDateTime.currentDateTime()
    
    def export_data(self):
        """导出所有数据到文件"""
        # 检查目录是否存在，不存在则创建
        if not os.path.exists("export"):
            os.makedirs("export")
            
        # 构建文件名，使用当前时间
        timestamp = time.strftime("%Y%m%d%H%M%S")
        filename = f"export/all_data_{timestamp}.json"
        
        try:
            # 先保存临时显示的数据
            if self.main_window.current_id_card:
                self.save_temp_qa_data()
                
            # 从数据库中获取所有数据
            all_data = self.db_manager.export_all_data()
            
            with open(filename, "w", encoding="utf-8") as f:
                json.dump(all_data, f, ensure_ascii=False, indent=2)
                
            QMessageBox.information(self.main_window, "提示", f"导出成功，文件名：{filename}")
        except Exception as e:
            QMessageBox.warning(self.main_window, "警告", f"导出失败：{str(e)}")
        
    def import_data(self, filename=None):
        """从文件导入数据"""
        if not filename:
            QMessageBox.warning(self.main_window, "警告", "请提供导入文件的路径")
            return
            
        try:
            with open(filename, "r", encoding="utf-8") as f:
                data = json.load(f)
                
            # 导入数据到数据库
            result = self.db_manager.import_data(data)
            
            if result:
                # 重新加载身份证号码列表
                self.main_window.identity_manager.load_all()
                
                # 如果当前有选中的身份证号码，重新加载数据
                if self.main_window.current_id_card:
                    self.load_qa_data()
                    
                QMessageBox.information(self.main_window, "提示", "导入成功")
            else:
                QMessageBox.warning(self.main_window, "警告", "导入失败")
        except Exception as e:
            QMessageBox.warning(self.main_window, "警告", f"导入失败：{str(e)}")

    def update_cell(self, row, column, new_text):
        """更新单元格内容

        Args:
            row: 行索引
            column: 列索引
            new_text: 新内容
        """
        try:
            # 获取ID
            id_item = self.main_window.qa_table.item(row, 0)
            if not id_item:
                logger.warning(f"无法更新单元格: 行 {row} 的ID为空")
                return False
                
            id_text_id = id_item.data(Qt.UserRole)
            if id_text_id is None:
                logger.warning(f"无法更新单元格: 行 {row} 的UserRole中没有有效ID")
                return False
            
            # 更新数据库
            if column == 0:  # 问题列
                # 获取答案
                answer_item = self.main_window.qa_table.item(row, 1)
                answer = answer_item.text() if answer_item else ""
                
                # 更新数据库
                success = self.db_manager.update_id_text_question(id_text_id, new_text)
                
                if success:
                    # 通过WebSocket广播更新操作
                    if self.websocket_client:
                        try:
                            logger.info(f"广播更新问题: ID={id_text_id}")
                            # 检查是哪种类型的WebSocket客户端
                            if hasattr(self.websocket_client, "send_update_question"):
                                # PyQt WebSocket客户端
                                self.websocket_client.send_update_question({
                                    "id_text_id": id_text_id,
                                    "id_number": self.main_window.current_id_card,
                                    "question": new_text
                                })
                            elif hasattr(self.websocket_client, "signals"):
                                # 另一种实现的WebSocket客户端
                                if hasattr(self.websocket_client, "update_question"):
                                    self.websocket_client.update_question(
                                        self.main_window.current_id_card,
                                        id_text_id,
                                        new_text
                                    )
                                else:
                                    logger.error("WebSocket客户端缺少update_question方法")
                        except Exception as e:
                            logger.error(f"广播更新问题失败: {e}", exc_info=True)
                    
                    return True
            elif column == 1:  # 答案列
                # 获取问题
                question_item = self.main_window.qa_table.item(row, 0)
                question = question_item.text() if question_item else ""
                
                # 更新数据库 - 使用update_qa_answer替代update_id_text_answer
                success = self.db_manager.update_qa_answer(id_text_id, new_text, from_api=True)
                
                if success:
                    # 通过WebSocket广播更新操作
                    if self.websocket_client and self.websocket_client.is_connected():
                        logger.info(f"广播更新答案: ID={id_text_id}")
                        self.websocket_client.update_answer(
                            self.main_window.current_id_card,
                            id_text_id,
                            new_text
                        )
                    
                    return True
            
            return False
        except Exception as e:
            logger.error(f"更新单元格时出错: {e}", exc_info=True)
            QMessageBox.critical(self.main_window, "错误", f"更新单元格时出错: {e}")
            return False

    def clear_all_questions(self):
        """清除当前身份证下的所有问题"""
        if not self.main_window.current_id_card:
            QMessageBox.warning(self.main_window, "警告", "请先选择一个身份证号码")
            return
            
        # 确认对话框
        reply = QMessageBox.question(self.main_window, "确认", f"确定要删除身份证 {self.main_window.current_id_card} 的所有问题吗？",
                                    QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
                                    
        if reply == QMessageBox.Yes:
            try:
                # 从数据库中删除所有问题
                success = self.db_manager.clear_qa_pairs_by_id(self.main_window.current_id_card)
                
                if success:
                    # 清空表格
                    self.main_window.qa_table.setRowCount(0)
                    
                    # 清空本地数据
                    self.main_window.qa_data = {}
                    if self.main_window.current_id_card in self.main_window.temp_qa_data:
                        del self.main_window.temp_qa_data[self.main_window.current_id_card]
                    
                    # 通过WebSocket广播清除操作
                    if self.websocket_client and self.websocket_client.is_connected():
                        try:
                            logger.info(f"广播清除操作: 身份证={self.main_window.current_id_card}")
                            # 使用专用方法发送clear_all消息
                            self.websocket_client.clear_all_questions(self.main_window.current_id_card)
                            logger.debug(f"clear_all消息已发送: id_number={self.main_window.current_id_card}")
                        except Exception as e:
                            logger.error(f"广播清除操作失败: {e}", exc_info=True)
                    
                    # 更新状态栏
                    self.main_window.statusBar().showMessage(f"已清除身份证 {self.main_window.current_id_card} 的所有问题", 3000)
                    QMessageBox.information(self.main_window, "成功", "所有问题已删除")
                else:
                    QMessageBox.critical(self.main_window, "错误", "删除问题失败")
            except Exception as e:
                logger.error(f"清除所有问题时出错: {e}", exc_info=True)
                QMessageBox.critical(self.main_window, "错误", f"清除所有问题时出错: {e}") 