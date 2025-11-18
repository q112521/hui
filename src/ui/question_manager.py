import uuid
import logging
from PyQt5.QtWidgets import QMessageBox

# 配置日志
logging.basicConfig(
    level=logging.DEBUG,  # 使用更详细的日志级别
    format='%(asctime)s [%(levelname)s] [QuestionManager] %(message)s',
    handlers=[
        logging.FileHandler('question_manager.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger('question_manager')

class QuestionManager:
    def __init__(self, parent=None):
        self.questions = []
        self.current_id_card = None
        self.websocket_client = None
        self.parent = parent
        logger.info("QuestionManager 初始化完成")
        
    def set_websocket_client(self, client):
        """设置 WebSocket 客户端"""
        self.websocket_client = client
        if self.websocket_client:
            self.websocket_client.start()  # 确保 WebSocket 客户端启动
            logger.info("WebSocket 客户端已设置并启动")
        else:
            logger.warning("设置了空的 WebSocket 客户端")
        
    def set_id_card(self, id_card):
        """设置当前身份证号"""
        self.current_id_card = id_card
        logger.info(f"设置当前身份证号: {id_card}")
        
        # 发送选择身份证号消息
        if self.websocket_client and self.current_id_card:
            try:
                self.websocket_client.select_id_card(self.current_id_card)
                logger.info(f"已发送选择身份证号消息: {self.current_id_card}")
            except Exception as e:
                logger.error(f"发送选择身份证号消息失败: {e}")
                self._show_error_message("发送选择身份证号消息失败")
        
    def add_question(self, question_data):
        """添加新问题"""
        try:
            # 确保问题数据包含必要字段
            if not isinstance(question_data, dict) or 'question' not in question_data:
                logger.error("问题数据格式错误")
                return
                
            # 如果没有 ID，生成一个新的
            if 'id' not in question_data:
                question_data['id'] = str(uuid.uuid4())
                
            # 如果没有答案，添加空答案
            if 'answer' not in question_data:
                question_data['answer'] = ""
                
            self.questions.append(question_data)
            logger.info(f"本地添加问题成功: {question_data['id']}")
            
            # 发送添加问题消息到服务器
            if self.websocket_client and self.current_id_card:
                try:
                    self.websocket_client.add_question(
                        id_number=self.current_id_card,
                        question=question_data['question'],
                        answer=question_data.get('answer', ''),
                        image_path=question_data.get('image_path', '')
                    )
                    logger.info(f"已发送添加问题消息: {question_data['id']}")
                except Exception as e:
                    logger.error(f"发送添加问题消息失败: {e}")
                    self._show_error_message("发送添加问题消息失败")
            else:
                logger.warning("WebSocket 客户端未就绪或未设置身份证号，无法发送添加问题消息")
        except Exception as e:
            logger.error(f"添加问题时出错: {e}")
            self._show_error_message("添加问题失败")
            
    def delete_question(self, question_id):
        """删除问题"""
        try:
            # 从本地列表中删除问题
            self.questions = [q for q in self.questions if q['id'] != question_id]
            logger.info(f"本地删除问题成功: {question_id}")
            
            # 发送删除问题消息到服务器
            if self.websocket_client and self.current_id_card:
                try:
                    self.websocket_client.delete_question(
                        id_number=self.current_id_card,
                        id_text_id=question_id
                    )
                    logger.info(f"已发送删除问题消息: {question_id}")
                except Exception as e:
                    logger.error(f"发送删除问题消息失败: {e}")
                    self._show_error_message("发送删除问题消息失败")
            else:
                logger.warning("WebSocket 客户端未就绪或未设置身份证号，无法发送删除问题消息")
        except Exception as e:
            logger.error(f"删除问题时出错: {e}")
            self._show_error_message("删除问题失败")
            
    def update_answer(self, question_id, answer):
        """更新答案"""
        try:
            # 更新本地答案
            for q in self.questions:
                if q['id'] == question_id:
                    q['answer'] = answer
                    logger.info(f"本地更新答案成功: {question_id}")
                    
                    # 发送更新答案消息到服务器
                    if self.websocket_client and self.current_id_card:
                        try:
                            self.websocket_client.update_answer(
                                id_number=self.current_id_card,
                                id_text_id=question_id,
                                answer=answer
                            )
                            logger.info(f"已发送更新答案消息: {question_id}")
                        except Exception as e:
                            logger.error(f"发送更新答案消息失败: {e}")
                            self._show_error_message("发送更新答案消息失败")
                    else:
                        logger.warning("WebSocket 客户端未就绪或未设置身份证号，无法发送更新答案消息")
                    break
        except Exception as e:
            logger.error(f"更新答案时出错: {e}")
            self._show_error_message("更新答案失败")
                
    def update_question(self, question_id, question_data):
        """更新问题内容"""
        try:
            # 更新本地问题
            for q in self.questions:
                if q['id'] == question_id:
                    q.update(question_data)
                    logger.info(f"本地更新问题成功: {question_id}")
                    
                    # 发送更新问题消息到服务器
                    if self.websocket_client and self.current_id_card:
                        try:
                            self.websocket_client.update_question(
                                id_number=self.current_id_card,
                                id_text_id=question_id,
                                question=question_data.get('question', '')
                            )
                            logger.info(f"已发送更新问题消息: {question_id}")
                        except Exception as e:
                            logger.error(f"发送更新问题消息失败: {e}")
                            self._show_error_message("发送更新问题消息失败")
                    else:
                        logger.warning("WebSocket 客户端未就绪或未设置身份证号，无法发送更新问题消息")
                    break
        except Exception as e:
            logger.error(f"更新问题时出错: {e}")
            self._show_error_message("更新问题失败")
                
    def get_questions(self):
        """获取所有问题"""
        return self.questions

    def get_question(self, question_id):
        """获取单个问题"""
        for q in self.questions:
            if q['id'] == question_id:
                return q
        return None

    def handle_add_question_message(self, message_data):
        """处理添加问题消息"""
        try:
            question = message_data.get('question')
            if question:
                # 检查问题是否已存在
                existing_question = next((q for q in self.questions if q['id'] == question['id']), None)
                if not existing_question:
                    self.questions.append(question)
                    if self.parent:
                        self.parent.update_question_list()
                    logger.info(f"已处理添加问题消息: {question['id']}")
                else:
                    logger.warning(f"收到重复的问题添加消息: {question['id']}")
        except Exception as e:
            logger.error(f"处理添加问题消息失败: {e}")

    def handle_delete_question_message(self, message_data):
        """处理删除问题消息"""
        try:
            question_id = message_data.get('question_id')
            if question_id:
                self.questions = [q for q in self.questions if q['id'] != question_id]
                if self.parent:
                    self.parent.update_question_list()
                logger.info(f"已处理删除问题消息: {question_id}")
        except Exception as e:
            logger.error(f"处理删除问题消息失败: {e}")

    def handle_update_answer_message(self, message_data):
        """处理更新答案消息"""
        try:
            question_id = message_data.get('question_id')
            answer = message_data.get('answer')
            if question_id and answer is not None:  # 允许空答案
                for q in self.questions:
                    if q['id'] == question_id:
                        q['answer'] = answer
                        if self.parent:
                            self.parent.update_question_list()
                        logger.info(f"已处理更新答案消息: {question_id}")
                        break
        except Exception as e:
            logger.error(f"处理更新答案消息失败: {e}")

    def handle_update_question_message(self, message_data):
        """处理更新问题消息"""
        try:
            question_id = message_data.get('question_id')
            question_data = message_data.get('question')
            if question_id and question_data:
                for q in self.questions:
                    if q['id'] == question_id:
                        q.update(question_data)
                        if self.parent:
                            self.parent.update_question_list()
                        logger.info(f"已处理更新问题消息: {question_id}")
                        break
        except Exception as e:
            logger.error(f"处理更新问题消息失败: {e}")
            
    def _show_error_message(self, message):
        """显示错误消息"""
        if self.parent:
            QMessageBox.warning(self.parent, "错误", message)