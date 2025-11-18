from PyQt5.QtWidgets import QTableWidgetItem, QMessageBox, QLabel
from PyQt5.QtGui import QColor
from PyQt5.QtCore import Qt
import logging

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] [IdentityManager] %(message)s',
    handlers=[
        logging.FileHandler('identity_manager.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger('identity_manager')

class IdentityManager:
    """身份证号码管理类，负责添加、删除、查找和选择身份证号码"""
    
    def __init__(self, main_window, db_manager):
        """初始化身份证号码管理器
        
        Args:
            main_window: 主窗口引用
            db_manager: 数据库管理器引用
        """
        self.main_window = main_window
        self.db_manager = db_manager
        self.websocket_client = main_window.websocket_client
        logger.info("初始化身份证号码管理器")
        
        # 不在初始化时连接信号，而是在setup_connections方法中连接
        
        self.ws_client = None  # WebSocket客户端
        self.sync_status_label = None  # 同步状态标签
        self.shared_users_label = None  # 共享用户数标签
    
    def setup_connections(self):
        """设置信号连接，应在MainWindow的UI初始化完成后调用"""
        if hasattr(self.main_window, 'id_input'):
            self.main_window.id_input.returnPressed.connect(self.search)
            logger.info("已连接id_input的returnPressed信号")
        else:
            logger.warning("main_window没有id_input属性，无法连接信号")
    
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
        # 对于使用signals属性的WebSocket客户端
        elif hasattr(websocket_client, "signals"):
            logger.info("设置标准WebSocket客户端，连接signals.client_count_updated信号")
            # 连接信号
            websocket_client.signals.client_count_updated.connect(self.on_client_count_updated)
        
        # 不再连接身份证新增和删除信号，因为我们不再使用WebSocket同步身份证号码
        
        # 初始化同步状态标签
        if not self.sync_status_label:
            self.create_sync_status_widgets()
        
        # 更新同步状态显示
        self.update_sync_status()
    
    def create_sync_status_widgets(self):
        """创建同步状态小部件"""
        # 在状态栏添加同步状态标签
        self.sync_status_label = QLabel("同步状态: 未连接")
        self.shared_users_label = QLabel("共享用户: 0")
        
        self.main_window.statusBar().addPermanentWidget(self.sync_status_label)
        self.main_window.statusBar().addPermanentWidget(self.shared_users_label)
    
    def update_sync_status(self):
        """更新同步状态显示"""
        if not self.sync_status_label:
            return
        
        if not self.ws_client:
            self.sync_status_label.setText("同步状态: 未启用")
            self.sync_status_label.setStyleSheet("color: gray;")
            return
        
        if self.ws_client.connected:
            self.sync_status_label.setText("同步状态: 已连接")
            self.sync_status_label.setStyleSheet("color: green;")
        else:
            self.sync_status_label.setText("同步状态: 未连接")
            self.sync_status_label.setStyleSheet("color: red;")
    
    def update_shared_users_count(self, count):
        """更新共享用户数显示
        
        Args:
            count: 共享用户数
        """
        if not self.shared_users_label:
            return
        
        self.shared_users_label.setText(f"共享用户: {count}")
        
        # 根据用户数设置不同颜色
        if count > 1:
            self.shared_users_label.setStyleSheet("color: blue;")  # 蓝色表示有其他用户
        else:
            self.shared_users_label.setStyleSheet("color: gray;")  # 灰色表示只有自己
    
    def on_ws_connected(self, client_id):
        """WebSocket连接成功回调"""
        logger.info(f"WebSocket已连接，客户端ID: {client_id}")
        self.update_sync_status()
        
        # 如果当前有选中的身份证号，通知服务器
        if self.main_window.current_id_card:
            self.ws_client.select_id_card(self.main_window.current_id_card)
    
    def on_ws_disconnected(self):
        """WebSocket断开连接回调"""
        logger.info("WebSocket连接已断开")
        self.update_sync_status()
        self.update_shared_users_count(0)
    
    def on_ws_error(self, error_msg):
        """WebSocket错误回调"""
        logger.error(f"WebSocket错误: {error_msg}")
        self.update_sync_status()
    
    def on_client_count_updated(self, id_card, count):
        """客户端数量更新信号处理函数
        
        Args:
            id_card: 身份证号
            count: 客户端数量
        """
        self.update_client_count(id_card, count)
    
    def handle_websocket_message(self, message_type, message_data, sender_id):
        """处理来自WebSocket的消息
        
        Args:
            message_type: 消息类型
            message_data: 消息数据
            sender_id: 发送者ID
        """
        # 在这里处理PyQt WebSocket客户端特有的消息，如客户端数量更新
        if message_type == "client_count" and isinstance(message_data, dict) and "id_card" in message_data:
            id_card = message_data.get("id_card")
            count = message_data.get("count", 0)
            logger.info(f"收到客户端数量更新: 身份证号={id_card}, 数量={count}")
            self.update_client_count(id_card, count)
            
    def update_client_count(self, id_card, count):
        """更新特定身份证号的客户端数量显示
        
        Args:
            id_card: 身份证号
            count: 客户端数量
        """
        try:
            # 更新UI显示客户端数量
            for row in range(self.main_window.id_table.rowCount()):
                item = self.main_window.id_table.item(row, 0)
                if item and item.text() == id_card:
                    # 在第3列显示客户端数量
                    count_item = self.main_window.id_table.item(row, 2)
                    if not count_item:
                        count_item = QTableWidgetItem()
                        self.main_window.id_table.setItem(row, 2, count_item)
                    count_item.setText(str(count))
                    logger.info(f"已更新身份证 {id_card} 的客户端数量显示: {count}")
                    break
        except Exception as e:
            logger.error(f"更新客户端数量显示时出错: {e}")
    
    def load_all(self):
        """加载所有身份证号码"""
        logger.info("开始从数据库加载身份证号码列表")
        id_cards = self.db_manager.get_all_id_cards()
        
        # 记录当前表格行数，用于对比
        old_count = self.main_window.id_table.rowCount()
        logger.info(f"当前表格中有 {old_count} 条身份证号码，数据库中有 {len(id_cards)} 条")
        
        # 清空表格，重新加载
        self.main_window.id_table.setRowCount(0)
        
        for id_card in id_cards:
            row = self.main_window.id_table.rowCount()
            self.main_window.id_table.insertRow(row)
            self.main_window.id_table.setItem(row, 0, QTableWidgetItem(id_card))
        
        new_count = self.main_window.id_table.rowCount()
        logger.info(f"已加载 {new_count} 条身份证号码，{'没有变化' if old_count == new_count else f'变化了 {new_count - old_count} 条'}")
    
    def refresh(self):
        """刷新身份证号码列表，从数据库重新加载"""
        # 保存当前选中的身份证号码
        current_id = self.main_window.current_id_card
        
        # 强制数据库管理器重新连接，确保获取最新数据
        logger.info("正在刷新身份证号码列表...")
        
        # 重新加载所有身份证号码
        self.load_all()
        
        # 如果之前有选中的身份证号码，尝试恢复选中状态
        if current_id:
            found = False
            for row in range(self.main_window.id_table.rowCount()):
                item = self.main_window.id_table.item(row, 0)
                if item and item.text() == current_id:
                    self.main_window.id_table.selectRow(row)
                    found = True
                    logger.info(f"已恢复选中身份证号: {current_id}")
                    break
            
            if not found:
                logger.warning(f"无法恢复选中状态，身份证号 {current_id} 不再存在")
                # 如果当前选中的身份证号已被删除，清空当前选择
                self.main_window.current_id_card = ""
                self.main_window.qa_table.setRowCount(0)
        
        # 显示消息
        self.main_window.statusBar().showMessage("已刷新身份证号码列表", 3000)
        logger.info("身份证号码列表刷新完成")
    
    def search(self):
        """查找身份证号码"""
        search_text = self.main_window.id_input.text().strip()
        if not search_text:
            return
        
        # 遍历表格，高亮匹配的行
        for row in range(self.main_window.id_table.rowCount()):
            item = self.main_window.id_table.item(row, 0)
            if search_text in item.text():
                self.main_window.id_table.scrollToItem(item)
    
    def add(self):
        """添加新的身份证号码"""
        id_number = self.main_window.id_input.text().strip()
        if not id_number:
            QMessageBox.warning(self.main_window, "警告", "请输入身份证号码")
            return
        
        # 检查是否已存在
        if self.db_manager.check_id_card_exists(id_number):
            QMessageBox.information(self.main_window, "提示", "该身份证号码已存在")
            return
        
        # 添加到数据库
        if self.db_manager.add_id_card(id_number):
            # 添加到表格
            row = self.main_window.id_table.rowCount()
            self.main_window.id_table.insertRow(row)
            self.main_window.id_table.setItem(row, 0, QTableWidgetItem(id_number))
            self.main_window.id_input.clear()
            
            # 不再通过WebSocket广播新增身份证号，用户需要手动点击刷新按钮
            
            QMessageBox.information(self.main_window, "提示", "添加成功")
        else:
            QMessageBox.warning(self.main_window, "警告", "添加失败")
    
    def delete(self):
        """删除身份证号码"""
        selected_rows = self.main_window.id_table.selectedItems()
        if not selected_rows:
            QMessageBox.warning(self.main_window, "警告", "请选择要删除的身份证号码")
            return
        
        id_number = selected_rows[0].text()
        reply = QMessageBox.question(
            self.main_window, "确认", f"确定要删除身份证号码 {id_number} 吗？\n注意：这将同时删除与该身份证号相关的所有问题答案数据！",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No
        )
        
        if reply == QMessageBox.Yes:
            if self.db_manager.delete_id_card(id_number):
                self.main_window.id_table.removeRow(selected_rows[0].row())
                if self.main_window.current_id_card == id_number:
                    self.main_window.current_id_card = ""
                    self.main_window.qa_table.setRowCount(0)
                    
                    # 通知WebSocket服务器已不再查看此身份证号
                    if self.websocket_client and self.websocket_client.is_connected():
                        self.websocket_client.select_id_card("")
                
                # 不再通过WebSocket广播删除身份证号，用户需要手动点击刷新按钮
                        
                QMessageBox.information(self.main_window, "提示", "删除成功")
            else:
                QMessageBox.warning(self.main_window, "警告", "删除失败")
    
    def select(self, item):
        """选择身份证号码
        
        Args:
            item: 所选择的表格项
        """
        id_number = item.text()
        
        # 如果选择的是当前已选中的身份证号，不需要重新加载数据
        if self.main_window.current_id_card == id_number:
            return
            
        # 如果当前有身份证号码，保存临时显示的数据
        if self.main_window.current_id_card:
            self.main_window.data_manager.save_temp_qa_data()
        
        # 记录选择的新身份证号
        prev_id = self.main_window.current_id_card  # 保存旧的身份证号用于日志
        self.main_window.current_id_card = id_number
        
        logger.info(f"用户选择了身份证号: {id_number}")
        
        # 清除当前身份证号的临时数据缓存，强制从数据库重新加载
        if id_number in self.main_window.temp_qa_data:
            logger.info(f"清除身份证 {id_number} 的临时数据缓存，强制从数据库重新加载")
            del self.main_window.temp_qa_data[id_number]
        
        # 通知WebSocket服务器已选择新的身份证号
        if self.websocket_client and self.websocket_client.is_connected():
            try:
                logger.info(f"通知WebSocket服务器：已选择身份证号 {id_number}")
                self.websocket_client.select_id_card(id_number)
            except Exception as e:
                logger.error(f"向WebSocket服务器发送选择身份证号失败: {e}", exc_info=True)
        
        # 加载数据
        logger.info(f"从 {prev_id} 切换到 {id_number}，开始加载题目数据")
        self.main_window.data_manager.load_qa_data() 
        
        # 更新状态栏
        self.main_window.statusBar().showMessage(f"已选择身份证号: {id_number}", 3000) 