import asyncio
import websockets
import json
import logging
from PyQt5.QtCore import QObject, pyqtSignal, QThread
from typing import Optional, Dict, Any, Callable

# 配置日志
logging.basicConfig(
    level=logging.DEBUG,  # 使用更详细的日志级别
    format='%(asctime)s [%(levelname)s] [WebSocketClient] %(message)s',
    handlers=[
        logging.FileHandler('websocket_client.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger('websocket_client')

class WebSocketClientThread(QThread):
    """WebSocket客户端线程"""
    connected = pyqtSignal(str)  # 发送客户端ID
    disconnected = pyqtSignal()
    message_received = pyqtSignal(str, dict)  # 消息类型, 消息数据
    error_occurred = pyqtSignal(str)  # 错误信息
    
    def __init__(self, url: str = 'ws://116.62.132.252:9000'):
        super().__init__()
        self.url = url
        self.websocket: Optional[websockets.WebSocketClientProtocol] = None
        self.client_id: Optional[str] = None
        self.running = False
        self.message_queue = asyncio.Queue()
        self._loop = None
        self._started = False
        logger.info(f"初始化WebSocket客户端线程，连接地址: {url}")
        
    def get_loop(self) -> Optional[asyncio.AbstractEventLoop]:
        """安全地获取事件循环"""
        return self._loop if self._started else None
        
    async def connect(self):
        """连接到WebSocket服务器"""
        try:
            # 使用正确的连接参数
            self.websocket = await websockets.connect(
                self.url,
                ping_interval=20,
                ping_timeout=20,
                close_timeout=20,
                max_size=2**20,  # 1MB 最大消息大小
                compression=None  # 禁用压缩以提高性能
            )
            logger.info(f"已连接到WebSocket服务器: {self.url}")
            
            # 等待服务器发送客户端ID
            message = await self.websocket.recv()
            data = json.loads(message)
            if data['type'] == 'client_id':
                self.client_id = data['data']['client_id']
                self.connected.emit(self.client_id)
                logger.info(f"收到客户端ID: {self.client_id}")
                return True
        except websockets.exceptions.InvalidStatusCode as e:
            error_msg = f"连接状态码错误: {e}"
            self.error_occurred.emit(error_msg)
            logger.error(error_msg)
            return False
        except websockets.exceptions.InvalidUpgrade as e:
            error_msg = f"WebSocket升级协议错误: {e}"
            self.error_occurred.emit(error_msg)
            logger.error(error_msg)
            return False
        except websockets.exceptions.InvalidHandshake as e:
            error_msg = f"WebSocket握手错误: {e}"
            self.error_occurred.emit(error_msg)
            logger.error(error_msg)
            return False
        except Exception as e:
            error_msg = f"连接WebSocket服务器失败: {e}"
            self.error_occurred.emit(error_msg)
            logger.error(error_msg)
            return False
            
    async def disconnect(self):
        """断开与WebSocket服务器的连接"""
        if self.websocket:
            await self.websocket.close()
            self.websocket = None
            self.client_id = None
            self.disconnected.emit()
            logger.info("已断开与WebSocket服务器的连接")
            
    async def send_message(self, message_type: str, message_data: dict):
        """发送消息到消息队列"""
        message = {
            'type': message_type,
            'data': message_data
        }
        logger.debug(f"将消息加入队列: {message}")
        await self.message_queue.put(json.dumps(message))
        
    async def _send_message(self, message: str):
        """实际发送消息到服务器"""
        if self.websocket:
            try:
                await self.websocket.send(message)
                logger.debug(f"已发送消息: {message}")
            except Exception as e:
                error_msg = f"发送消息失败: {e}"
                self.error_occurred.emit(error_msg)
                logger.error(error_msg)
                
    async def _receive_messages(self):
        """接收服务器消息"""
        while self.running and self.websocket:
            try:
                message = await self.websocket.recv()
                data = json.loads(message)
                message_type = data.get('type')
                message_data = data.get('data', {})
                
                if message_type != 'client_id':  # 忽略客户端ID消息，因为已经在connect中处理过
                    self.message_received.emit(message_type, message_data)
                    logger.debug(f"收到消息: type={message_type}, data={str(message_data)[:100]}...")
            except websockets.exceptions.ConnectionClosed:
                logger.info("WebSocket连接已关闭")
                break
            except Exception as e:
                self.error_occurred.emit(f"接收消息时出错: {e}")
                logger.error(f"接收消息时出错: {e}")
                break
                
    async def _process_message_queue(self):
        """处理消息队列"""
        while self.running:
            try:
                # 使用get_nowait()避免阻塞
                try:
                    message = self.message_queue.get_nowait()
                    await self._send_message(message)
                except asyncio.QueueEmpty:
                    await asyncio.sleep(0.1)  # 队列为空时短暂休眠
            except Exception as e:
                logger.error(f"处理消息队列时出错: {e}")
                await asyncio.sleep(1)  # 发生错误时等待较长时间
                
    async def run_async(self):
        """异步运行WebSocket客户端"""
        self.running = True
        while self.running:
            if not self.websocket:
                if await self.connect():
                    # 创建接收消息和处理消息队列的任务
                    receive_task = asyncio.create_task(self._receive_messages())
                    queue_task = asyncio.create_task(self._process_message_queue())
                    
                    # 等待任务完成
                    await asyncio.gather(receive_task, queue_task)
                else:
                    # 连接失败，等待后重试
                    await asyncio.sleep(5)
            else:
                await asyncio.sleep(0.1)
                
        await self.disconnect()
        
    def run(self):
        """运行WebSocket客户端（在新线程中）"""
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        self._started = True
        try:
            self._loop.run_until_complete(self.run_async())
        finally:
            self._started = False
            self._loop.close()
            self._loop = None
        
    def stop(self):
        """停止WebSocket客户端线程"""
        logger.info("正在停止WebSocket客户端线程...")
        self.running = False
        
        # 如果线程已经停止了，就不需要再等待
        if not self._started or not self.isRunning():
            logger.info("WebSocket客户端线程已经停止，无需等待")
            return
            
        # 获取当前的event loop
        loop = self.get_loop()
        if loop and self.websocket:
            try:
                # 异步关闭websocket连接
                logger.debug("异步关闭WebSocket连接")
                asyncio.run_coroutine_threadsafe(self.websocket.close(), loop)
            except Exception as e:
                logger.error(f"关闭WebSocket连接时出错: {e}")
                
        # 设置关闭标志后，给eventloop一点时间来处理
        logger.debug("等待WebSocket线程自行退出...")
        self.wait(500)  # 最多等待500毫秒
        
        # 如果线程仍在运行，强制终止
        if self.isRunning():
            logger.warning("WebSocket线程未在时限内自行退出，将被强制终止")
            self.terminate()
            self.wait(100)  # 再等待100毫秒确保完全终止
            
        logger.info("WebSocket客户端线程已停止")
        
class WebSocketClient(QObject):
    """WebSocket客户端包装类"""
    # 定义信号
    question_added = pyqtSignal(str, int, str, str, str)  # id_number, id_text_id, question, answer, image_path
    question_deleted = pyqtSignal(str, int)  # id_number, id_text_id
    answer_updated = pyqtSignal(str, int, str)  # id_number, id_text_id, answer
    question_updated = pyqtSignal(str, int, str)  # id_number, id_text_id, question
    client_count_updated = pyqtSignal(str, int)  # id_number, count
    all_questions_cleared = pyqtSignal(str)  # id_number
    id_card_added = pyqtSignal(str)  # id_number - 新增身份证号信号
    id_card_deleted = pyqtSignal(str)  # id_number - 删除身份证号信号
    
    def __init__(self, url: str = 'ws://116.62.132.252:9000'):
        super().__init__()
        self.thread = WebSocketClientThread(url)
        self.setup_connections()
        logger.info(f"初始化WebSocket客户端，连接地址: {url}")
        
    def setup_connections(self):
        """设置信号连接"""
        self.thread.connected.connect(self.on_connected)
        self.thread.disconnected.connect(self.on_disconnected)
        self.thread.message_received.connect(self.on_message_received)
        self.thread.error_occurred.connect(self.on_error)
        logger.info("WebSocket 客户端信号连接已设置")
        
    def start(self):
        """启动WebSocket客户端"""
        if not self.thread.isRunning():
            logger.info("正在启动 WebSocket 客户端...")
            self.thread.start()
        else:
            logger.warning("WebSocket 客户端已经在运行")
        
    def stop(self):
        """停止WebSocket客户端"""
        logger.info("正在停止 WebSocket 客户端...")
        
        # 只有在客户端线程已启动且正在运行时才尝试停止
        if hasattr(self, 'thread') and self.thread and self.thread.isRunning():
            try:
                # 先取消所有信号连接，防止在关闭过程中触发
                try:
                    self.thread.connected.disconnect()
                    self.thread.disconnected.disconnect()
                    self.thread.message_received.disconnect()
                    self.thread.error_occurred.disconnect()
                    logger.debug("已断开WebSocket客户端的所有信号连接")
                except Exception as e:
                    logger.warning(f"断开WebSocket客户端信号连接时出错: {e}")
                
                # 停止客户端线程
                self.thread.stop()
                logger.debug("WebSocket客户端线程已停止")
                
                # 清理资源
                self.thread.deleteLater()
                self.thread = None
            except Exception as e:
                logger.error(f"停止WebSocket客户端时出错: {e}", exc_info=True)
        else:
            logger.debug("WebSocket客户端线程未运行，无需停止")
            
        logger.info("WebSocket 客户端已停止")
        
    def is_connected(self) -> bool:
        """检查是否已连接"""
        connected = self.thread.websocket is not None
        logger.debug(f"WebSocket 连接状态: {'已连接' if connected else '未连接'}")
        return connected
        
    def send_message(self, message_type: str, message_data: dict):
        """发送消息到服务器"""
        if not self.is_connected():
            logger.warning("尝试发送消息但 WebSocket 未连接")
            return
            
        try:
            logger.debug(f"准备发送消息: type={message_type}, data={str(message_data)[:100]}...")
            message = {
                'type': message_type,
                'data': message_data
            }
            # 获取WebSocketClientThread的事件循环
            loop = self.thread.get_loop()
            if loop and loop.is_running():
                future = asyncio.run_coroutine_threadsafe(
                    self.thread.send_message(message_type, message_data),
                    loop
                )
                try:
                    future.result(timeout=5)  # 等待消息发送完成，超时5秒
                    logger.debug(f"消息已成功加入队列: {json.dumps(message)}")
                except TimeoutError:
                    logger.error("发送消息超时")
                except Exception as e:
                    logger.error(f"等待消息发送完成时出错: {e}")
            else:
                logger.error("WebSocket客户端线程未启动或事件循环未运行")
        except Exception as e:
            logger.error(f"发送消息时出错: {e}")
            
    def select_id_card(self, id_number: str):
        """选择身份证号码"""
        logger.info(f"选择身份证号: {id_number}")
        self.send_message('select_id_card', {'id_number': id_number})
        
    def unselect_id_card(self, id_number: str):
        """取消选择身份证号码"""
        logger.info(f"取消选择身份证号: {id_number}")
        self.send_message('unselect_id_card', {'id_number': id_number})
        
    def add_question(self, id_number, id_text_id=None, question="", answer="", image_path=""):
        """添加问题
        
        Args:
            id_number (str): 身份证号码
            id_text_id (int, optional): 问题ID。如果是整数则使用给定ID，否则服务器会生成新ID
            question (str): 问题内容
            answer (str): 答案内容
            image_path (str): 图片路径
        """
        try:
            # 确保参数类型正确
            if id_text_id is not None:
                try:
                    id_text_id = int(id_text_id)
                except (ValueError, TypeError):
                    logger.warning(f"无效的id_text_id: {id_text_id}，将使用服务器生成的ID")
                    id_text_id = None
                    
            logger.info(f"添加问题: id_number={id_number}, id_text_id={id_text_id}")
            logger.debug(f"问题内容: {question[:50]}{'...' if len(question) > 50 else ''}")
            logger.debug(f"答案内容: {answer[:50]}{'...' if len(answer) > 50 else ''}")
            
            # 构建消息数据
            message_data = {
                'id_number': id_number,
                'question': question,
                'answer': answer,
                'image_path': image_path
            }
            
            # 添加id_text_id（如果有）
            if id_text_id is not None:
                message_data['id_text_id'] = id_text_id
                
            self.send_message('add_question', message_data)
            logger.debug(f"add_question消息已发送到服务器")
        except Exception as e:
            logger.error(f"发送add_question消息时出错: {e}", exc_info=True)
        
    def delete_question(self, id_number: str, id_text_id: int):
        """删除问题"""
        try:
            # 确保id_text_id是整数
            id_text_id = int(id_text_id)
            logger.info(f"删除问题: id_number={id_number}, id_text_id={id_text_id}")
            self.send_message('delete_question', {
                'id_number': id_number,
                'id_text_id': id_text_id
            })
            logger.debug(f"delete_question消息已发送到服务器")
        except Exception as e:
            logger.error(f"发送delete_question消息时出错: {e}", exc_info=True)
        
    def update_answer(self, id_number: str, id_text_id: int, answer: str):
        """更新答案"""
        logger.info(f"更新答案: id_number={id_number}, id_text_id={id_text_id}")
        logger.debug(f"答案内容: {answer}")
        self.send_message('update_answer', {
            'id_number': id_number,
            'id_text_id': id_text_id,
            'answer': answer
        })
        
    def update_question(self, id_number: str, id_text_id: int, question: str):
        """更新问题"""
        logger.info(f"更新问题: id_number={id_number}, id_text_id={id_text_id}")
        logger.debug(f"问题内容: {question}")
        self.send_message('update_question', {
            'id_number': id_number,
            'id_text_id': id_text_id,
            'question': question
        })
        
    def on_connected(self, client_id: str):
        """连接成功处理函数"""
        logger.info(f"WebSocket 客户端已连接，ID: {client_id}")
        
    def on_disconnected(self):
        """断开连接处理函数"""
        logger.info("WebSocket 客户端已断开连接")
        
    def on_message_received(self, message_type: str, message_data: dict):
        """消息接收处理函数"""
        try:
            logger.debug(f"收到消息: type={message_type}, data={str(message_data)[:100]}...")
            
            # 检查是否是自己发送的消息
            sender_id = message_data.get('sender_id')
            if sender_id and sender_id == self.thread.client_id:
                logger.debug(f"忽略自己发送的消息: {message_type}")
                return
                
            # 获取身份证号
            id_number = message_data.get('id_number')
            if not id_number and message_type not in ['add_id_card', 'delete_id_card']:
                logger.warning(f"消息缺少id_number字段: {message_data}")
                return
                
            # 根据消息类型发出相应的信号
            if message_type == 'add_question':
                try:
                    id_text_id = int(message_data.get('id_text_id'))
                    question = message_data.get('question', '')
                    answer = message_data.get('answer', '')
                    image_path = message_data.get('image_path', '')
                    logger.info(f"收到add_question消息，发出question_added信号: id_number={id_number}, id_text_id={id_text_id}")
                    self.question_added.emit(id_number, id_text_id, question, answer, image_path)
                except (TypeError, ValueError) as e:
                    logger.error(f"处理add_question消息时出错: {e}, 消息数据: {message_data}")
                
            elif message_type == 'delete_question':
                try:
                    id_text_id = int(message_data.get('id_text_id'))
                    logger.info(f"收到delete_question消息，发出question_deleted信号: id_number={id_number}, id_text_id={id_text_id}")
                    self.question_deleted.emit(id_number, id_text_id)
                except (TypeError, ValueError) as e:
                    logger.error(f"处理delete_question消息时出错: {e}, 消息数据: {message_data}")
                
            elif message_type == 'update_answer':
                try:
                    id_text_id = int(message_data.get('id_text_id'))
                    answer = message_data.get('answer', '')
                    logger.info(f"收到update_answer消息，发出answer_updated信号: id_number={id_number}, id_text_id={id_text_id}")
                    self.answer_updated.emit(id_number, id_text_id, answer)
                except (TypeError, ValueError) as e:
                    logger.error(f"处理update_answer消息时出错: {e}, 消息数据: {message_data}")
                
            elif message_type == 'update_question':
                try:
                    id_text_id = int(message_data.get('id_text_id'))
                    question = message_data.get('question', '')
                    logger.info(f"收到update_question消息，发出question_updated信号: id_number={id_number}, id_text_id={id_text_id}")
                    self.question_updated.emit(id_number, id_text_id, question)
                except (TypeError, ValueError) as e:
                    logger.error(f"处理update_question消息时出错: {e}, 消息数据: {message_data}")
                
            elif message_type == 'clear_all':
                try:
                    logger.info(f"收到clear_all消息，发出all_questions_cleared信号: id_number={id_number}")
                    self.all_questions_cleared.emit(id_number)
                except Exception as e:
                    logger.error(f"处理clear_all消息时出错: {e}, 消息数据: {message_data}")
                
            elif message_type == 'client_count':
                try:
                    count = int(message_data.get('count', 0))
                    logger.info(f"收到client_count消息，发出client_count_updated信号: id_number={id_number}, count={count}")
                    self.client_count_updated.emit(id_number, count)
                except (TypeError, ValueError) as e:
                    logger.error(f"处理client_count消息时出错: {e}, 消息数据: {message_data}")
                
            elif message_type == 'add_id_card':
                try:
                    id_number = message_data.get('id_number')
                    if id_number:
                        logger.info(f"收到add_id_card消息，发出id_card_added信号: id_number={id_number}")
                        self.id_card_added.emit(id_number)
                    else:
                        logger.warning(f"收到的add_id_card消息缺少id_number字段: {message_data}")
                except Exception as e:
                    logger.error(f"处理add_id_card消息时出错: {e}, 消息数据: {message_data}")
                    
            elif message_type == 'delete_id_card':
                try:
                    id_number = message_data.get('id_number')
                    if id_number:
                        logger.info(f"收到delete_id_card消息，发出id_card_deleted信号: id_number={id_number}")
                        self.id_card_deleted.emit(id_number)
                    else:
                        logger.warning(f"收到的delete_id_card消息缺少id_number字段: {message_data}")
                except Exception as e:
                    logger.error(f"处理delete_id_card消息时出错: {e}, 消息数据: {message_data}")
                
        except Exception as e:
            logger.error(f"处理接收到的消息时出错: {e}", exc_info=True)
            logger.error(f"消息内容: type={message_type}, data={message_data}")
        
    def on_error(self, error_message: str):
        """错误处理函数"""
        logger.error(f"WebSocket 错误: {error_message}")
        
    def clear_all_questions(self, id_number: str):
        """清除所有问题"""
        try:
            logger.info(f"发送清除所有问题请求: id_number={id_number}")
            self.send_message('clear_all', {
                'id_number': id_number
            })
            logger.debug(f"clear_all消息已发送到服务器")
        except Exception as e:
            logger.error(f"发送clear_all消息时出错: {e}", exc_info=True)
        
    def add_id_card(self, id_number: str):
        """发送添加身份证号消息"""
        try:
            logger.info(f"发送添加身份证号请求: id_number={id_number}")
            self.send_message('add_id_card', {
                'id_number': id_number
            })
            logger.debug(f"add_id_card消息已发送到服务器")
        except Exception as e:
            logger.error(f"发送add_id_card消息时出错: {e}", exc_info=True)
            
    def delete_id_card(self, id_number: str):
        """发送删除身份证号消息"""
        try:
            logger.info(f"发送删除身份证号请求: id_number={id_number}")
            self.send_message('delete_id_card', {
                'id_number': id_number
            })
            logger.debug(f"delete_id_card消息已发送到服务器")
        except Exception as e:
            logger.error(f"发送delete_id_card消息时出错: {e}", exc_info=True) 