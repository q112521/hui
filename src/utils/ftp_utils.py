import os
import ftplib
from datetime import datetime
import uuid
import time
import paramiko  # 添加paramiko库用于SFTP连接

class FTPManager:
    """FTP/SFTP管理器，用于上传文件到FTP/SFTP服务器"""
    
    def __init__(self, host='116.62.132.252', port=21, username='newsoft', password='wang112521', use_sftp=False):
        self.host = host
        self.port = port
        self.username = username
        self.password = password
        self.use_sftp = use_sftp
        self.ftp = None
        self.sftp = None
        self.sftp_client = None
        
        # 根据协议设置基础URL
        if use_sftp:
            self.base_url = f"sftp://{host}"
            if port != 22:
                self.port = port  # SFTP默认端口是22
        else:
            self.base_url = f"ftp://{host}"
            
        self.timeout = 30  # 增加连接超时时间到30秒
        self.max_retries = 3  # 最大重试次数
    
    def connect(self):
        """连接到FTP/SFTP服务器，带有重试机制"""
        for attempt in range(self.max_retries):
            try:
                if self.use_sftp:
                    # 使用SFTP连接
                    transport = paramiko.Transport((self.host, self.port))
                    transport.connect(username=self.username, password=self.password)
                    self.sftp_client = transport
                    self.sftp = paramiko.SFTPClient.from_transport(transport)
                    print(f"成功连接到SFTP服务器: {self.host}")
                else:
                    # 使用FTP连接
                    self.ftp = ftplib.FTP()
                    self.ftp.connect(self.host, self.port, timeout=self.timeout)
                    self.ftp.login(self.username, self.password)
                    print(f"成功连接到FTP服务器: {self.host}")
                return True
            except Exception as e:
                protocol = "SFTP" if self.use_sftp else "FTP"
                print(f"连接{protocol}服务器失败 (尝试 {attempt+1}/{self.max_retries}): {e}")
                if attempt < self.max_retries - 1:
                    # 等待一段时间后重试
                    time.sleep(2)
                    continue
                else:
                    print("已达到最大重试次数，放弃连接")
                    return False
    
    def disconnect(self):
        """断开FTP/SFTP连接"""
        if self.ftp:
            try:
                self.ftp.quit()
            except:
                self.ftp.close()
            self.ftp = None
        
        if self.sftp:
            try:
                self.sftp.close()
            except:
                pass
            self.sftp = None
            
        if self.sftp_client:
            try:
                self.sftp_client.close()
            except:
                pass
            self.sftp_client = None
    
    def upload_file(self, local_file_path, remote_dir='/screenshots'):
        """上传文件到FTP/SFTP服务器
        
        Args:
            local_file_path: 本地文件路径
            remote_dir: 远程目录路径
            
        Returns:
            成功返回远程文件URL，失败返回None
        """
        if not os.path.exists(local_file_path):
            print(f"本地文件不存在: {local_file_path}")
            return None
        
        # 生成唯一的文件名，避免冲突
        file_ext = os.path.splitext(local_file_path)[1]
        remote_filename = f"{datetime.now().strftime('%Y%m%d%H%M%S')}_{uuid.uuid4().hex[:8]}{file_ext}"
        remote_path = f"{remote_dir}/{remote_filename}"
        
        # 重试上传
        for attempt in range(self.max_retries):
            try:
                # 连接服务器
                if not self.connect():
                    if attempt < self.max_retries - 1:
                        print(f"连接失败，将在2秒后重试 (尝试 {attempt+1}/{self.max_retries})")
                        time.sleep(2)
                        continue
                    else:
                        print("已达到最大重试次数，放弃上传")
                        return None
                
                if self.use_sftp:
                    # SFTP上传
                    try:
                        # 检查远程目录是否存在，不存在则创建
                        try:
                            self.sftp.stat(remote_dir)
                        except IOError:
                            # 目录不存在，创建它
                            self.sftp.mkdir(remote_dir)
                        
                        # 上传文件
                        self.sftp.put(local_file_path, remote_path)
                        print(f"文件上传成功: {remote_path}")
                    except Exception as e:
                        print(f"SFTP上传文件失败: {e}")
                        self.disconnect()
                        if attempt < self.max_retries - 1:
                            print(f"将在2秒后重试")
                            time.sleep(2)
                            continue
                        else:
                            print("已达到最大重试次数，放弃上传")
                            return None
                else:
                    # FTP上传
                    try:
                        # 检查远程目录是否存在，不存在则创建
                        try:
                            self.ftp.cwd(remote_dir)
                        except ftplib.error_perm:
                            try:
                                self.ftp.mkd(remote_dir)
                                self.ftp.cwd(remote_dir)
                            except ftplib.error_perm as e:
                                print(f"无法创建远程目录: {e}")
                                self.disconnect()
                                if attempt < self.max_retries - 1:
                                    print(f"将在2秒后重试 (尝试 {attempt+1}/{self.max_retries})")
                                    time.sleep(2)
                                    continue
                                else:
                                    return None
                        
                        # 上传文件
                        with open(local_file_path, 'rb') as file:
                            self.ftp.storbinary(f'STOR {remote_filename}', file, blocksize=8192)
                        
                        print(f"文件上传成功: {remote_path}")
                    except Exception as e:
                        print(f"FTP上传文件失败: {e}")
                        self.disconnect()
                        if attempt < self.max_retries - 1:
                            print(f"将在2秒后重试")
                            time.sleep(2)
                            continue
                        else:
                            print("已达到最大重试次数，放弃上传")
                            return None
                
                # 构建可访问的URL
                remote_url = f"{self.base_url}{remote_path}"
                
                # 断开连接
                self.disconnect()
                
                return remote_url
            except Exception as e:
                protocol = "SFTP" if self.use_sftp else "FTP"
                print(f"上传文件到{protocol}服务器失败 (尝试 {attempt+1}/{self.max_retries}): {e}")
                self.disconnect()
                
                if attempt < self.max_retries - 1:
                    # 等待一段时间后重试
                    print(f"将在2秒后重试")
                    time.sleep(2)
                else:
                    print("已达到最大重试次数，放弃上传")
                    return None
    
    def __del__(self):
        """析构函数，确保断开连接"""
        self.disconnect()


# 测试代码
if __name__ == "__main__":
    ftp_manager = FTPManager()
    # 测试上传文件
    result = ftp_manager.upload_file("test.png")
    print(f"上传结果: {result}") 