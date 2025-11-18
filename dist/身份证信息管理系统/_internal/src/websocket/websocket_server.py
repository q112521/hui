import asyncio
import websockets
import json
import logging
import uuid
import os
from typing import Dict, Set, Optional
from datetime import datetime
from websockets.exceptions import InvalidUpgrade, ConnectionClosed
from websockets.server import serve

# 确保日志目录存在
log_dir = 'logs'
if not os.path.exists(log_dir):
    os.makedirs(log_dir)

# 配置日志
logging.basicConfig(
    level=logging.DEBUG,  # 使用更详细的日志级别
    format='%(asctime)s [%(levelname)s] [WebSocketServer] %(message)s',
    handlers=[
        logging.FileHandler(os.path.join(log_dir, 'websocket_server.log')),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger('websocket_server')

class WebSocketServer:
    """WebSocket服务器类"""
    def __init__(self, host: str = 'localhost', port: int = 9000):
        self.host = host
        self.port = port
        self.clients: Dict[str, websockets.WebSocketServerProtocol] = {}
        self.client_id_cards: Dict[str, str] = {}
        self.id_card_clients: Dict[str, Set[str]] = {}
        logger.info(f"初始化 WebSocket 服务器: {host}:{port}")
        
    async def register_client(self, websocket: websockets.WebSocketServerProtocol) -> str:
        """注册新客户端"""
        client_id = str(uuid.uuid4())
        self.clients[client_id] = websocket
        logger.info(f"新客户端注册: {client_id}")
        return client_id
        
    async def unregister_client(self, client_id: str):
        """注销客户端"""
        if client_id in self.clients:
            if client_id in self.client_id_cards:
                id_number = self.client_id_cards[client_id]
                if id_number in self.id_card_clients:
                    self.id_card_clients[id_number].remove(client_id)
                    if not self.id_card_clients[id_number]:
                        del self.id_card_clients[id_number]
                del self.client_id_cards[client_id]
            
            try:
                await self.clients[client_id].close()
            except Exception as e:
                logger.error(f"关闭客户端连接时出错: {e}")
            
            del self.clients[client_id]
            logger.info(f"客户端注销: {client_id}")
            
    async def handle_client(self, websocket: websockets.WebSocketServerProtocol, path: str):
        """处理客户端连接"""
        client_id = None
        try:
            client_id = await self.register_client(websocket)
            
            # 发送客户端ID
            try:
                await websocket.send(json.dumps({
                    'type': 'client_id',
                    'data': {'client_id': client_id}
                }))
                logger.info(f"已发送客户端ID: {client_id}")
            except Exception as e:
                logger.error(f"发送客户端ID失败: {e}")
                return
            
            # 处理客户端消息
            async for message in websocket:
                try:
                    data = json.loads(message)
                    message_type = data.get('type')
                    message_data = data.get('data', {})
                    
                    await self.handle_message(client_id, message_type, message_data)
                except json.JSONDecodeError as e:
                    logger.error(f"无效的JSON消息: {message}, 错误: {e}")
                except Exception as e:
                    logger.error(f"处理消息时出错: {e}")
                    
        except ConnectionClosed:
            logger.info(f"客户端连接关闭: {client_id}")
        except InvalidUpgrade as e:
            logger.error(f"无效的WebSocket升级请求: {e}")
        except Exception as e:
            logger.error(f"处理客户端时出错: {e}")
        finally:
            if client_id:
                await self.unregister_client(client_id)
            
    async def handle_message(self, client_id: str, message_type: str, message_data: dict):
        """处理客户端消息"""
        try:
            logger.info(f"收到客户端 {client_id} 的消息: type={message_type}")
            logger.debug(f"消息内容: {message_data}")
            logger.debug(f"当前客户端状态: client_id_cards={self.client_id_cards}, id_card_clients={self.id_card_clients}")
            
            # 统一处理身份证号字段
            id_number = message_data.get('id_number')
            if not id_number and message_type not in ['client_id', 'add_id_card', 'delete_id_card']:
                logger.warning(f"消息中缺少id_number字段: {message_data}")
                return
                
            if message_type == 'select_id_card':
                await self.handle_select_id_card(client_id, message_data)
            elif message_type == 'unselect_id_card':
                await self.handle_unselect_id_card(client_id, message_data)
            elif message_type == 'add_id_card':
                await self.handle_add_id_card(client_id, message_data)
            elif message_type == 'delete_id_card':
                await self.handle_delete_id_card(client_id, message_data)
            elif message_type in ['add_question', 'delete_question', 'update_answer', 'update_question', 'clear_all']:
                # 确保客户端已选择身份证号
                if client_id not in self.client_id_cards:
                    logger.warning(f"客户端 {client_id} 尚未选择身份证号")
                    return
                    
                # 确保消息中的身份证号与客户端选择的一致
                client_id_number = self.client_id_cards[client_id]
                if id_number != client_id_number:
                    logger.warning(f"消息中的身份证号 {id_number} 与客户端选择的身份证号 {client_id_number} 不一致")
                    return
                    
                # 注意：为了避免向发送者自己广播消息导致无限循环，需要在message_data中添加sender_id
                message_data['sender_id'] = client_id
                
                if message_type == 'add_question':
                    await self.handle_add_question(client_id, message_data)
                elif message_type == 'delete_question':
                    await self.handle_delete_question(client_id, message_data)
                elif message_type == 'update_answer':
                    await self.handle_update_answer(client_id, message_data)
                elif message_type == 'update_question':
                    await self.handle_update_question(client_id, message_data)
                elif message_type == 'clear_all':
                    await self.handle_clear_all(client_id, message_data)
            else:
                logger.warning(f"未知的消息类型: {message_type}")
        except Exception as e:
            logger.error(f"处理消息时出错: {e}")
            logger.exception("详细错误信息：")
            
    async def handle_select_id_card(self, client_id: str, message_data: dict):
        """处理选择身份证号消息"""
        logger.info(f"处理选择身份证号消息: {message_data}")
        
        # 统一使用id_number字段
        id_number = message_data.get('id_number')
        if not id_number:
            logger.warning(f"选择身份证号消息缺少id_number字段: {message_data}")
            return
            
        # 更新映射关系
        self.client_id_cards[client_id] = id_number
        if id_number not in self.id_card_clients:
            self.id_card_clients[id_number] = set()
        self.id_card_clients[id_number].add(client_id)
        
        logger.info(f"客户端 {client_id} 选择身份证号: {id_number}")
        logger.debug(f"当前映射关系: client_id_cards={self.client_id_cards}, id_card_clients={self.id_card_clients}")
        
    async def handle_unselect_id_card(self, client_id: str, message_data: dict):
        """处理取消选择身份证号消息"""
        if client_id in self.client_id_cards:
            id_number = self.client_id_cards[client_id]
            if id_number in self.id_card_clients:
                self.id_card_clients[id_number].remove(client_id)
                if not self.id_card_clients[id_number]:
                    del self.id_card_clients[id_number]
            del self.client_id_cards[client_id]
            logger.info(f"客户端 {client_id} 取消选择身份证号: {id_number}")
            logger.debug(f"当前映射关系: client_id_cards={self.client_id_cards}, id_card_clients={self.id_card_clients}")
            
    async def broadcast_to_id_card(self, id_number: str, message_type: str, message_data: dict):
        """向指定身份证号的所有客户端广播消息"""
        if id_number in self.id_card_clients:
            message = json.dumps({
                'type': message_type,
                'data': message_data
            })
            
            client_count = len(self.id_card_clients[id_number])
            client_list = ", ".join(list(self.id_card_clients[id_number]))
            logger.info(f"开始广播[{message_type}]消息到身份证号 {id_number} 的 {client_count} 个客户端: [{client_list}]")
            logger.debug(f"广播消息内容: {message}")
            
            broadcast_count = 0
            error_count = 0
            for client_id in list(self.id_card_clients[id_number]):
                if client_id in self.clients:
                    try:
                        await self.clients[client_id].send(message)
                        broadcast_count += 1
                        logger.debug(f"成功发送[{message_type}]消息到客户端 {client_id}")
                    except Exception as e:
                        error_count += 1
                        logger.error(f"向客户端 {client_id} 发送消息失败: {e}")
                else:
                    logger.warning(f"客户端 {client_id} 不存在或已断开连接")
            
            logger.info(f"广播[{message_type}]消息完成: 成功={broadcast_count}, 失败={error_count}, 总计={client_count}")
            
            # 发送客户端计数更新消息
            try:
                count_message = json.dumps({
                    'type': 'client_count',
                    'data': {
                        'id_number': id_number,
                        'count': len(self.id_card_clients[id_number])
                    }
                })
                
                for client_id in list(self.id_card_clients[id_number]):
                    if client_id in self.clients:
                        await self.clients[client_id].send(count_message)
            except Exception as e:
                logger.error(f"发送客户端计数更新消息失败: {e}")
        else:
            logger.warning(f"身份证号 {id_number} 没有关联的客户端，无法广播消息")
        
    async def handle_add_question(self, client_id: str, message_data: dict):
        """处理添加问题消息"""
        id_number = message_data.get('id_number')
        if not id_number:
            logger.warning(f"添加问题消息缺少身份证号: {message_data}")
            return
            
        logger.info(f"处理添加问题消息: client_id={client_id}, id_number={id_number}")
        await self.broadcast_to_id_card(id_number, 'add_question', message_data)
        logger.info(f"广播添加问题消息完成: {id_number}")
        
    async def handle_delete_question(self, client_id: str, message_data: dict):
        """处理删除问题消息"""
        id_number = message_data.get('id_number')
        if not id_number:
            logger.warning(f"删除问题消息缺少身份证号: {message_data}")
            return
            
        logger.info(f"处理删除问题消息: client_id={client_id}, id_number={id_number}")
        await self.broadcast_to_id_card(id_number, 'delete_question', message_data)
        logger.info(f"广播删除问题消息完成: {id_number}")
        
    async def handle_update_answer(self, client_id: str, message_data: dict):
        """处理更新答案消息"""
        id_number = message_data.get('id_number')
        if not id_number:
            logger.warning(f"更新答案消息缺少身份证号: {message_data}")
            return
            
        logger.info(f"处理更新答案消息: client_id={client_id}, id_number={id_number}")
        await self.broadcast_to_id_card(id_number, 'update_answer', message_data)
        logger.info(f"广播更新答案消息完成: {id_number}")
        
    async def handle_update_question(self, client_id: str, message_data: dict):
        """处理更新问题消息"""
        id_number = message_data.get('id_number')
        if not id_number:
            logger.warning(f"更新问题消息缺少身份证号: {message_data}")
            return
            
        logger.info(f"处理更新问题消息: client_id={client_id}, id_number={id_number}")
        await self.broadcast_to_id_card(id_number, 'update_question', message_data)
        logger.info(f"广播更新问题消息完成: {id_number}")
        
    async def handle_clear_all(self, client_id: str, message_data: dict):
        """处理清除所有问题消息"""
        logger.info(f"处理清除所有问题消息: {message_data}")
        id_number = message_data.get('id_number')
        if not id_number:
            logger.warning(f"清除所有问题消息缺少id_number字段: {message_data}")
            return
            
        # 向使用相同身份证号的其他客户端广播消息
        await self.broadcast_to_id_card(id_number, 'clear_all', message_data)
        logger.info(f"已广播清除所有问题消息到身份证号 {id_number} 的客户端")
        
    async def handle_add_id_card(self, client_id: str, message_data: dict):
        """处理添加身份证号消息"""
        logger.info(f"处理添加身份证号消息: {message_data}")
        
        # 获取身份证号
        id_number = message_data.get('id_number')
        if not id_number:
            logger.warning(f"添加身份证号消息缺少id_number字段: {message_data}")
            return
            
        # 向所有客户端广播新增的身份证号
        message_data['sender_id'] = client_id
        success_count = 0
        error_count = 0
        
        logger.info(f"开始广播新增身份证号 {id_number} 消息到所有客户端，当前客户端数量: {len(self.clients)}")
        
        for client_id, client in list(self.clients.items()):
            try:
                message = json.dumps({
                    'type': 'add_id_card',
                    'data': message_data
                })
                await client.send(message)
                success_count += 1
                logger.debug(f"成功向客户端 {client_id} 发送新增身份证号 {id_number} 消息")
            except Exception as e:
                error_count += 1
                logger.error(f"向客户端 {client_id} 广播新增身份证号消息失败: {e}")
                
        logger.info(f"已完成新增身份证号 {id_number} 的广播: 成功={success_count}, 失败={error_count}, 总计={len(self.clients)}")
        
    async def handle_delete_id_card(self, client_id: str, message_data: dict):
        """处理删除身份证号消息"""
        logger.info(f"处理删除身份证号消息: {message_data}")
        
        # 获取身份证号
        id_number = message_data.get('id_number')
        if not id_number:
            logger.warning(f"删除身份证号消息缺少id_number字段: {message_data}")
            return
            
        # 向所有客户端广播删除的身份证号
        message_data['sender_id'] = client_id
        success_count = 0
        error_count = 0
        
        logger.info(f"开始广播删除身份证号 {id_number} 消息到所有客户端，当前客户端数量: {len(self.clients)}")
        
        for client_id, client in list(self.clients.items()):
            try:
                message = json.dumps({
                    'type': 'delete_id_card',
                    'data': message_data
                })
                await client.send(message)
                success_count += 1
                logger.debug(f"成功向客户端 {client_id} 发送删除身份证号 {id_number} 消息")
            except Exception as e:
                error_count += 1
                logger.error(f"向客户端 {client_id} 广播删除身份证号消息失败: {e}")
                
        logger.info(f"已完成删除身份证号 {id_number} 的广播: 成功={success_count}, 失败={error_count}, 总计={len(self.clients)}")
        
    async def start(self):
        """启动WebSocket服务器"""
        try:
            logger.info("正在启动 WebSocket 服务器...")
            
            # 检查日志目录
            if not os.path.exists('logs'):
                os.makedirs('logs')
                logger.info("创建日志目录: logs/")
            
            # 创建服务器
            server = await serve(
                self.handle_client,  # 直接使用处理函数，不需要ws_handler参数
                self.host,
                self.port,
                ping_interval=20,
                ping_timeout=20,
                close_timeout=20,
                max_size=2**20,
                compression=None
            )
            
            logger.info(f"WebSocket 服务器启动成功: ws://{self.host}:{self.port}")
            
            # 保持服务器运行
            await asyncio.Future()
        except OSError as e:
            if e.errno == 10048:  # 端口已被占用
                logger.error(f"端口 {self.port} 已被占用，请确保没有其他服务器正在运行")
            else:
                logger.error(f"启动 WebSocket 服务器失败: {str(e)}")
            raise
        except Exception as e:
            logger.error(f"启动 WebSocket 服务器时发生未知错误: {str(e)}")
            logger.error(f"错误类型: {type(e).__name__}")
            raise

async def main():
    """主函数"""
    try:
        server = WebSocketServer()
        await server.start()
    except Exception as e:
        logger.error(f"运行WebSocket服务器时出错: {e}")
        raise

if __name__ == '__main__':
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("服务器被用户中断")
    except Exception as e:
        logger.error(f"服务器异常退出: {e}") 