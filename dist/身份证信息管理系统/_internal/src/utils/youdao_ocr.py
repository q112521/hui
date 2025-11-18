import os
import uuid
import time
import base64
import hashlib
import requests
import tempfile
import urllib.parse
from .ftp_utils import FTPManager  # 导入更新后的FTPManager类

# 有道智云OCR API配置
APP_KEY = '367ff842c0d3eec5'
APP_SECRET = '39vEaajt5eqwnZNyx6lBZg1S4yvsLOMo'
API_URL = 'https://openapi.youdao.com/ocrapi'

def encrypt(signStr):
    """计算签名"""
    hash_algorithm = hashlib.sha256()
    hash_algorithm.update(signStr.encode('utf-8'))
    return hash_algorithm.hexdigest()

def truncate(q):
    """截断长文本"""
    if q is None:
        return None
    size = len(q)
    return q if size <= 20 else q[0:10] + str(size) + q[size - 10:size]

def do_request(data):
    """发送请求到有道智云API"""
    headers = {'Content-Type': 'application/x-www-form-urlencoded'}
    return requests.post(API_URL, data=data, headers=headers)

def download_remote_file(url):
    """从远程服务器(FTP/SFTP)下载文件到临时目录"""
    try:
        # 解析URL
        parsed_url = urllib.parse.urlparse(url)
        protocol = parsed_url.scheme
        host = parsed_url.netloc
        path = parsed_url.path
        
        # 创建临时文件
        with tempfile.NamedTemporaryFile(delete=False, suffix='.png') as temp_file:
            temp_path = temp_file.name
        
        # 根据协议选择不同的下载方式
        if protocol == 'ftp':
            # 使用FTPManager下载FTP文件
            ftp_manager = FTPManager(
                host=host,
                port=21,
                username='newsoft',
                password='wang112521',
                use_sftp=False
            )
            
            if not ftp_manager.connect():
                print("连接FTP服务器失败")
                return None
            
            # 下载文件
            with open(temp_path, 'wb') as f:
                ftp_manager.ftp.retrbinary(f'RETR {path}', f.write)
            
            # 断开连接
            ftp_manager.disconnect()
            
        elif protocol == 'sftp':
            """SFTP下载功能已禁用
            # 使用FTPManager下载SFTP文件
            ftp_manager = FTPManager(
                host=host,
                port=22022,
                username='q112521',
                password='wang112521',
                use_sftp=True
            )
            
            if not ftp_manager.connect():
                print("连接SFTP服务器失败")
                return None
            
            # 下载文件
            ftp_manager.sftp.get(path, temp_path)
            
            # 断开连接
            ftp_manager.disconnect()
            """
            print("SFTP下载功能已禁用")
            return None
        else:
            print(f"不支持的协议: {protocol}")
            return None
        
        return temp_path
    except Exception as e:
        print(f"从远程服务器下载文件失败: {e}")
        return None

def recognize_text(image_path):
    """使用有道智云OCR API识别图像中的文字"""
    if not image_path:
        return ""
    
    temp_files = []  # 跟踪需要清理的临时文件
    
    # 处理本地文件或远程URL
    local_image_path = image_path
    
    # 如果是远程URL，需要先下载
    if image_path.startswith('http'):
        try:
            response = requests.get(image_path, stream=True)
            if response.status_code == 200:
                with tempfile.NamedTemporaryFile(delete=False, suffix='.png') as temp_file:
                    temp_path = temp_file.name
                    for chunk in response.iter_content(1024):
                        temp_file.write(chunk)
                local_image_path = temp_path
                temp_files.append(temp_path)
            else:
                print(f"下载远程图片失败: {response.status_code}")
                return ""
        except Exception as e:
            print(f"处理远程图片时出错: {e}")
            return ""
    # 处理FTP或SFTP URL
    elif image_path.startswith('ftp') or image_path.startswith('sftp'):
        try:
            if image_path.startswith('sftp'):
                print("SFTP下载功能已禁用")
                return ""
            # 仅处理FTP下载
            temp_path = download_remote_file(image_path)
            if temp_path:
                local_image_path = temp_path
                temp_files.append(temp_path)
            else:
                print(f"从{image_path.split('://')[0].upper()}下载文件失败")
                return ""
        except Exception as e:
            print(f"处理{image_path.split('://')[0].upper()}图片时出错: {e}")
            return ""
    
    if not os.path.exists(local_image_path):
        print(f"图片不存在: {local_image_path}")
        return ""
    
    try:
        # 读取图像文件并转换为base64编码
        with open(local_image_path, 'rb') as f:
            img_content = f.read()
            q = base64.b64encode(img_content).decode('utf-8')
        
        # 准备请求数据
        data = {}
        data['detectType'] = '10012'  # 通用文字识别
        data['imageType'] = '1'  # 图片类型，1：图片数据为base64编码
        data['langType'] = 'zh-CHS'  # 中文简体
        data['img'] = q
        data['docType'] = 'json'
        data['signType'] = 'v3'
        curtime = str(int(time.time()))
        data['curtime'] = curtime
        salt = str(uuid.uuid1())
        signStr = APP_KEY + truncate(q) + salt + curtime + APP_SECRET
        sign = encrypt(signStr)
        data['appKey'] = APP_KEY
        data['salt'] = salt
        data['sign'] = sign
        
        # 发送请求
        response = do_request(data)
        
        # 解析响应
        if response.status_code == 200:
            result = response.json()
            print(f"有道OCR响应: {result}")
            
            # 检查是否成功
            if result.get('errorCode') == '0':
                # 提取识别的文本
                text = ""
                if 'Result' in result:
                    regions = result['Result'].get('regions', [])
                    for region in regions:
                        lines = region.get('lines', [])
                        for line in lines:
                            text += line.get('text', '') + "\n"
                
                # 清理文本
                text = text.strip()
                print(f"OCR识别结果: {text}")
                return text
            else:
                error_msg = f"OCR识别失败: {result.get('errorCode')} - {result.get('msg', '未知错误')}"
                print(error_msg)
                return ""
        else:
            print(f"请求失败，状态码: {response.status_code}")
            return ""
    except Exception as e:
        print(f"OCR识别错误: {e}")
        return ""
    finally:
        # 清理所有临时文件
        for temp_file in temp_files:
            try:
                if os.path.exists(temp_file):
                    os.unlink(temp_file)
            except Exception as e:
                print(f"删除临时文件失败: {e}") 