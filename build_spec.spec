# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec文件 - 用于打包身份证信息管理系统
import os
import sys
from PyInstaller.utils.hooks import collect_all

block_cipher = None

# 项目信息
app_name = "身份证信息管理系统"
main_script = "run.py"
project_root = os.path.abspath(os.path.dirname(__file__))

# 收集所有需要的数据文件
datas = []
binaries = []

# 收集模块依赖
for module in ['PyQt5', 'pymysql', 'websockets', 'PIL', 'requests', 'paramiko', 'cryptography', 'psutil']:
    try:
        data, bin, hiddenimports = collect_all(module)
        datas.extend(data)
        binaries.extend(bin)
    except Exception as e:
        print(f"警告：无法收集模块 {module} 依赖: {e}")

# 添加源代码目录
datas.append(('src', 'src'))

# 添加需要的资源文件（如果存在）
if os.path.exists(os.path.join(project_root, 'config.json')):
    datas.append(('config.json', '.'))

# 创建screenshots目录
if not os.path.exists('screenshots'):
    os.makedirs('screenshots')
datas.append(('screenshots', 'screenshots'))

# 定义隐式导入
hiddenimports = [
    'pymysql', 
    'websockets', 
    'PIL.Image', 
    'PyQt5.QtCore', 
    'PyQt5.QtWidgets', 
    'PyQt5.QtGui',
    'websockets.legacy',
    'websockets.legacy.auth',
    'websockets.legacy.client',
    'websockets.legacy.server',
    'logging.handlers',
    'json',
    'asyncio',
    'uuid',
    'concurrent.futures',
    're'
]

a = Analysis(
    [main_script],
    pathex=[project_root],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name=app_name,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon='src/ui/resources/icon.ico' if os.path.exists('src/ui/resources/icon.ico') else None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name=app_name,
) 