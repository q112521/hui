import asyncio
import websockets
import json
import logging
import sys
import os
import socket
import psutil # type: ignore

# 添加项目根目录到 Python 路径
sys.path.append(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from src.websocket.websocket_server import WebSocketServer

# 确保日志目录存在
log_dir = 'logs'
if not os.path.exists(log_dir):
    os.makedirs(log_dir)

# 配置日志
logging.basicConfig(
    level=logging.DEBUG,
    format='%(asctime)s [%(levelname)s] [LocalServer] %(message)s',
    handlers=[
        logging.FileHandler(os.path.join(log_dir, 'local_websocket_server.log')),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger('local_server')

def check_port(port: int) -> bool:
    """检查端口是否被占用"""
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(1)
        result = sock.connect_ex(('localhost', port))
        sock.close()
        return result != 0  # 如果端口未被占用，返回True
    except Exception as e:
        logger.error(f"检查端口时出错: {e}")
        return False

def kill_process_on_port(port: int) -> bool:
    """结束占用指定端口的进程"""
    try:
        for proc in psutil.process_iter(['pid', 'name', 'connections']):
            try:
                for conn in proc.connections(kind='inet'):
                    if conn.laddr.port == port:
                        logger.info(f"发现占用端口 {port} 的进程: {proc.pid} ({proc.name()})")
                        proc.terminate()
                        try:
                            proc.wait(timeout=5)
                            logger.info(f"成功终止进程 {proc.pid}")
                            return True
                        except psutil.TimeoutExpired:
                            logger.warning(f"终止进程 {proc.pid} 超时，尝试强制结束")
                            proc.kill()
                            return True
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
    except Exception as e:
        logger.error(f"结束进程时出错: {e}")
    return False

async def main():
    """启动本地 WebSocket 服务器"""
    port = 9000
    max_retries = 3
    retry_count = 0
    
    while retry_count < max_retries:
        try:
            # 检查端口是否被占用
            if not check_port(port):
                logger.warning(f"端口 {port} 已被占用，尝试结束占用进程")
                if kill_process_on_port(port):
                    logger.info(f"成功释放端口 {port}")
                    # 等待端口完全释放
                    await asyncio.sleep(2)
                else:
                    logger.error(f"无法释放端口 {port}")
                    retry_count += 1
                    continue
            
            # 创建并启动服务器
            server = WebSocketServer(host='0.0.0.0', port=port)
            logger.info(f"正在启动本地 WebSocket 服务器 ws://0.0.0.0:{port}")
            await server.start()
            break
        except Exception as e:
            logger.error(f"启动服务器时出错: {e}")
            retry_count += 1
            if retry_count < max_retries:
                logger.info(f"等待 5 秒后重试 ({retry_count}/{max_retries})")
                await asyncio.sleep(5)
            else:
                raise

if __name__ == '__main__':
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("服务器被用户中断")
    except Exception as e:
        logger.error(f"服务器异常退出: {e}")
        sys.exit(1) 