#!/usr/bin/env python
# -*- coding: utf-8 -*-

"""
身份证信息管理系统启动脚本
"""

import os
import sys
import json
import logging

# 获取项目根目录的绝对路径
project_root = os.path.dirname(os.path.abspath(__file__))

# 将项目根目录添加到 Python 路径
sys.path.append(project_root)

from src.main import main

def setup_logging():
    """配置日志"""
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s [%(levelname)s] %(message)s',
        handlers=[
            logging.FileHandler('app.log'),
            logging.StreamHandler()
        ]
    )

def create_default_config():
    """创建默认配置文件"""
    config_path = "config.json"
    if not os.path.exists(config_path):
        try:
            default_config = {
                "websocket": {
                    "host": "wsws.iepose.cn",
                    "port": 80,
                    "reconnect_interval": 5000,
                    "ping_interval": 30000
                },
                "logging": {
                    "level": "INFO",
                    "file": {
                        "enabled": True,
                        "websocket_client": "websocket_client.log",
                        "main_window": "main_window.log"
                    },
                    "console": {
                        "enabled": True
                    }
                },
                "ui": {
                    "status_messages": {
                        "timeout": 5000
                    }
                }
            }
            with open(config_path, 'w', encoding='utf-8') as f:
                json.dump(default_config, f, indent=4, ensure_ascii=False)
            logging.info(f"已创建默认配置文件: {config_path}")
        except Exception as e:
            logging.error(f"创建默认配置文件失败: {e}")

def main():
    """主函数"""
    try:
        # 配置日志
        setup_logging()
        logging.info("正在启动应用...")
        
        # 创建screenshots文件夹
        if not os.path.exists("screenshots"):
            os.makedirs("screenshots")
            logging.info("创建screenshots文件夹")
            
        # 创建默认配置文件
        create_default_config()
        
        # 启动主程序
        from src.ui.main_window import MainWindow
        from PyQt5.QtWidgets import QApplication

        app = QApplication(sys.argv)
        window = MainWindow()
        window.show()
        
        sys.exit(app.exec_())
        
    except Exception as e:
        logging.error(f"启动应用时出错: {e}")
        raise

if __name__ == "__main__":
    main()


