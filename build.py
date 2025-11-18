#!/usr/bin/env python
# -*- coding: utf-8 -*-

"""
身份证信息管理系统打包脚本
这个脚本使用PyInstaller将身份证信息管理系统打包为Windows可执行程序
"""

import os
import sys
import shutil
import platform
import subprocess
import logging
import zipfile
import datetime

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler('build.log', 'w', encoding='utf-8')
    ]
)
logger = logging.getLogger(__name__)

# 项目信息
APP_NAME = "身份证信息管理系统"
APP_VERSION = "1.0.0"
MAIN_SCRIPT = "run.py"
PROJECT_ROOT = os.path.abspath(os.path.dirname(__file__))
BUILD_DIR = os.path.join(PROJECT_ROOT, 'build')
DIST_DIR = os.path.join(PROJECT_ROOT, 'dist')
APP_DIST_DIR = os.path.join(DIST_DIR, APP_NAME)

# PyInstaller选项
HIDDEN_IMPORTS = [
    'pymysql', 
    'websockets', 
    'websockets.legacy',
    'websockets.legacy.auth',
    'websockets.legacy.client',
    'websockets.legacy.server',
    'PIL.Image', 
    'PyQt5.QtCore', 
    'PyQt5.QtWidgets', 
    'PyQt5.QtGui',
    'logging.handlers',
    'json',
    'asyncio',
    'uuid',
    'concurrent.futures',
    're'
]

# 清理之前的构建
def clean_previous_build():
    """清理之前的构建文件和目录"""
    logger.info("清理之前的构建...")
    paths_to_remove = [
        BUILD_DIR,
        DIST_DIR,
        os.path.join(PROJECT_ROOT, f"{APP_NAME}.spec")
    ]
    
    for path in paths_to_remove:
        try:
            if os.path.isdir(path):
                shutil.rmtree(path)
                logger.info(f"已删除目录: {path}")
            elif os.path.isfile(path):
                os.remove(path)
                logger.info(f"已删除文件: {path}")
        except Exception as e:
            logger.warning(f"无法删除 {path}: {e}")

# 复制额外文件
def copy_additional_files():
    """复制额外的文件到打包目录"""
    logger.info("复制额外文件...")
    
    # 创建screenshots目录
    screenshots_dir = os.path.join(APP_DIST_DIR, 'screenshots')
    os.makedirs(screenshots_dir, exist_ok=True)
    logger.info(f"创建目录: {screenshots_dir}")
    
    # 复制config.json (如果存在)
    config_path = os.path.join(PROJECT_ROOT, 'config.json')
    if os.path.exists(config_path):
        shutil.copy2(config_path, APP_DIST_DIR)
        logger.info(f"已复制配置文件: {config_path}")
    else:
        logger.warning(f"配置文件不存在: {config_path}")
    
    # 创建README文件
    readme_path = os.path.join(APP_DIST_DIR, 'README.txt')
    with open(readme_path, 'w', encoding='utf-8') as f:
        f.write(f"{APP_NAME} v{APP_VERSION}\n")
        f.write("=".ljust(len(APP_NAME) + len(APP_VERSION) + 2, "=") + "\n\n")
        f.write("使用说明:\n")
        f.write(f"1. 双击运行{APP_NAME}.exe启动程序\n")
        f.write("2. 程序首次运行会自动创建必要的目录和文件\n")
        f.write("3. 如需修改配置，请编辑config.json文件\n")
        f.write("4. 日志文件保存在程序目录下\n\n")
        f.write("注意事项:\n")
        f.write("- 使用过程中会自动连接到数据库服务器\n")
        f.write("- 截图功能会自动保存图片到screenshots目录\n")
        f.write("\n打包日期: " + datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    
    logger.info(f"已创建README文件: {readme_path}")

# 构建可执行文件
def build_executable():
    """使用PyInstaller构建可执行文件"""
    logger.info("开始构建可执行文件...")
    
    # 检查图标文件
    icon_path = os.path.join(PROJECT_ROOT, 'src', 'ui', 'resources', 'icon.ico')
    icon_param = []
    if os.path.exists(icon_path):
        icon_param = ['--icon', icon_path]
        logger.info(f"使用图标: {icon_path}")
    else:
        logger.warning(f"图标文件不存在: {icon_path}")
    
    # 构建PyInstaller命令
    command = [
        'pyinstaller',
        '--noconfirm',
        '--onedir',
        '--windowed',
        '--name', APP_NAME,
        '--add-data', f'src{os.pathsep}src',
    ]
    
    # 添加隐式导入
    for module in HIDDEN_IMPORTS:
        command.extend(['--hidden-import', module])
    
    # 添加图标
    command.extend(icon_param)
    
    # 添加主脚本
    command.append(MAIN_SCRIPT)
    
    # 执行命令
    try:
        logger.info(f"执行命令: {' '.join(command)}")
        subprocess.run(command, check=True)
        logger.info("PyInstaller构建完成")
        return True
    except subprocess.CalledProcessError as e:
        logger.error(f"PyInstaller构建失败: {e}")
        return False

# 创建ZIP归档
def create_zip_archive():
    """创建打包程序的ZIP归档"""
    logger.info("创建ZIP归档...")
    
    timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    zip_filename = f"{APP_NAME}_v{APP_VERSION}_{timestamp}.zip"
    zip_path = os.path.join(PROJECT_ROOT, zip_filename)
    
    try:
        with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as zipf:
            for root, _, files in os.walk(APP_DIST_DIR):
                for file in files:
                    file_path = os.path.join(root, file)
                    arcname = os.path.relpath(file_path, DIST_DIR)
                    zipf.write(file_path, arcname)
        
        logger.info(f"ZIP归档已创建: {zip_path}")
        return True
    except Exception as e:
        logger.error(f"创建ZIP归档失败: {e}")
        return False

# 主函数
def main():
    """主函数"""
    try:
        # 显示欢迎信息
        logger.info(f"=== {APP_NAME} v{APP_VERSION} 打包程序 ===")
        logger.info(f"平台: {platform.system()} {platform.release()}")
        logger.info(f"Python版本: {platform.python_version()}")
        
        # 清理之前的构建
        clean_previous_build()
        
        # 构建可执行文件
        if not build_executable():
            logger.error("构建失败，退出")
            return 1
        
        # 复制额外文件
        copy_additional_files()
        
        # 创建ZIP归档
        create_zip_archive()
        
        # 显示成功信息
        logger.info(f"打包完成! 可执行文件位于: {os.path.join(APP_DIST_DIR, APP_NAME + '.exe')}")
        return 0
        
    except Exception as e:
        logger.exception(f"打包过程中出现错误: {e}")
        return 1

if __name__ == "__main__":
    sys.exit(main()) 