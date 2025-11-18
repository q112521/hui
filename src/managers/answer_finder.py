from PyQt5.QtWidgets import QTableWidgetItem, QApplication, QStatusBar
from PyQt5.QtGui import QColor
from PyQt5.QtCore import QObject, pyqtSignal, QTimer, Qt
import threading
import time
import traceback
import requests
import json

class AnswerFinderSignals(QObject):
    answer_found = pyqtSignal(int, str)  # row, answer
    answer_not_found = pyqtSignal(int)  # row

class AnswerFinder:
    """答案查找类，负责从数据库和API查找答案"""
    
    def __init__(self, main_window, db_manager):
        """初始化答案查找器
        
        Args:
            main_window: 主窗口引用
            db_manager: 数据库管理器引用
        """
        self.main_window = main_window
        self.db_manager = db_manager
        self.signals = AnswerFinderSignals()
        # 连接信号到槽
        self.signals.answer_found.connect(self.on_answer_found)
        self.signals.answer_not_found.connect(self.on_answer_not_found)
    
    def find_answer(self, row, id_text_id, question):
        """查找答案并更新UI，先尝试从数据库查找，然后回退到API查询
        
        Args:
            row (int): 表格中的行索引
            id_text_id (int): 数据库中的ID
            question (str): 问题文本
            
        Returns:
            str: 找到的答案，如果未找到则返回空字符串
        """
        if row < 0 or row >= self.main_window.qa_table.rowCount():
            print(f"[UI日志] 错误: 行索引 {row} 无效，表格行数: {self.main_window.qa_table.rowCount()}")
            return ""
        
        print(f"\n" + "="*60)
        print(f"[UI日志] 开始查找答案: 行={row}, id_text_id={id_text_id}")
        print(f"[UI日志] 问题内容: '{question[:100]}{'...' if len(question) > 100 else ''}'")
        
        # 先检查UI表格中是否已有答案
        answer_item = self.main_window.qa_table.item(row, 1)
        if answer_item and answer_item.text() and answer_item.text().strip():
            current_text = answer_item.text().strip()
            print(f"[UI日志] 表格中已存在答案，长度={len(current_text)}，将优先使用")
            # 如果回答已包含API标记，则直接返回
            if "（*_*）" in current_text:
                print(f"[UI日志] 答案中包含API标记，表示已通过API查询过，跳过重复查询")
                return current_text
        
        print("="*60)
        
        # 确保表格可见
        self.main_window.qa_table.scrollToItem(self.main_window.qa_table.item(row, 0))
        QApplication.processEvents()
        
        # 记录查找开始时间
        start_time = time.time()
        
        # 首先尝试从数据库中查找答案
        print(f"[UI日志] 开始从数据库查找答案...")
        
        try:
            # 设置超时，避免长时间阻塞UI
            timeout = 10  # 设置10秒超时
            
            # 使用数据库查找答案的线程函数
            def db_query():
                nonlocal answer, db_error
                try:
                    answer = self.db_manager.find_answer_by_question(question)
                    print(f"[UI日志] 数据库查询完成，{'找到答案' if answer else '未找到答案'}")
                except Exception as e:
                    print(f"[UI日志] 数据库查询出错: {e}")
                    db_error = str(e)
            
            # 初始化变量
            answer = ""
            db_error = None
            
            # 创建并启动线程
            db_thread = threading.Thread(target=db_query)
            db_thread.daemon = True
            db_thread.start()
            
            # 等待线程完成或超时
            wait_start = time.time()
            while db_thread.is_alive() and time.time() - wait_start < timeout:
                QApplication.processEvents()  # 保持UI响应
                time.sleep(0.1)
            
            elapsed_db_time = time.time() - wait_start
            print(f"[UI日志] 数据库查询耗时: {elapsed_db_time:.2f}秒")
            
            if db_thread.is_alive():
                print(f"[UI日志] 数据库查询超时({timeout}秒)，继续查找")
                # 不终止线程，让它在后台继续运行
                
            if db_error:
                print(f"[UI日志] 数据库查询失败: {db_error}")
            elif answer:
                print(f"[UI日志] 从数据库找到答案: '{answer[:100]}{'...' if len(answer) > 100 else ''}'")
                
                # 计算查找答案的总耗时
                elapsed_time = time.time() - start_time
                print(f"[UI日志] 总查找耗时: {elapsed_time:.2f}秒")
                
                # 更新id_text表中的答案，明确指定from_api=False
                try:
                    # 调用update_qa_answer更新答案，但明确指定非API来源
                    update_result = self.db_manager.update_qa_answer(id_text_id, answer, from_api=False)
                    if update_result:
                        print(f"[UI日志] 成功更新答案到id_text表 (ID={id_text_id})，跳过jietu_liebiao表更新")
                    else:
                        print(f"[UI日志] 更新答案到id_text表失败 (ID={id_text_id})")
                except Exception as e:
                    print(f"[UI日志] 更新答案时出错: {e}")
                    traceback.print_exc()
                
                # 直接更新UI，不使用信号
                try:
                    # 检查行是否还有效
                    if row >= 0 and row < self.main_window.qa_table.rowCount():
                        # 获取或创建答案项
                        answer_item = self.main_window.qa_table.item(row, 1)
                        if not answer_item:
                            answer_item = QTableWidgetItem()
                            answer_item.setTextAlignment(Qt.AlignTop | Qt.AlignLeft)
                            self.main_window.qa_table.setItem(row, 1, answer_item)
                        
                        # 设置答案文本
                        print(f"[UI日志] 直接设置数据库答案到UI: '{answer[:50]}...'")
                        answer_item.setText(answer)
                        
                        # 调整行高
                        self.main_window.qa_table.resizeRowToContents(row)
                        
                        # 强制更新UI
                        QApplication.processEvents()
                        print(f"[UI日志] UI直接更新完成(数据库答案)")
                    else:
                        print(f"[UI日志] 行索引 {row} 不再有效，无法更新UI")
                except Exception as ui_e:
                    print(f"[UI日志] 直接更新UI出错: {ui_e}")
                    traceback.print_exc()
                    # 只有直接更新失败时，才尝试使用信号
                    self.signals.answer_found.emit(row, answer)
                    print(f"[UI日志] 已发送answer_found信号，行={row}")
                
                # 重要: 如果数据库找到了答案，不再继续使用API查询
                print(f"[UI日志] 数据库已找到答案，无需使用API查询")
                return answer
                
            # 如果数据库没有找到答案，才尝试API
            if not answer:
                print(f"[UI日志] 数据库中未找到答案，尝试使用API查询")
                try:
                    # API查询
                    answer = self.query_moonshot_api(question)
                    print(f"[UI日志] API查询结果: {'找到答案' if answer else '未找到答案'}")
                    
                    if answer:
                        print(f"[UI日志] 从API找到答案: '{answer[:100]}{'...' if len(answer) > 100 else ''}'")
                        elapsed_time = time.time() - start_time
                        print(f"[UI日志] 总查找耗时(含API): {elapsed_time:.2f}秒")
                        
                        lines = question.split('\n')
                        first_line = lines[0].strip() if lines else question
                        question_type = "名词解释" if len(first_line) < 16 else "选择题"
                        
                        # 保存答案到id_text表和jietu_liebiao表（统一由update_qa_answer处理）
                        retry_count = 0
                        max_retries = 3
                        db_update_success = False
                        
                        while retry_count < max_retries and not db_update_success:
                            try:
                                print(f"[UI日志] 尝试更新数据库 (尝试 {retry_count + 1}/{max_retries})")
                                print(f"[UI日志] 更新参数: id_text_id={id_text_id}, answer长度={len(answer)}")
                                
                                # 确保数据库管理器实例存在
                                if self.db_manager is None:
                                    print("[UI日志] 错误: 数据库管理器为空，重新创建实例")
                                    from src.database.db_manager import DatabaseManager
                                    self.db_manager = DatabaseManager()
                                
                                # 显式检查数据库连接
                                if not self.db_manager.is_connected():
                                    print("[UI日志] 警告: 数据库连接已断开，尝试重新连接")
                                    self.db_manager.connect()
                                    if not self.db_manager.is_connected():
                                        print("[UI日志] 错误: 数据库无法连接，将跳过更新")
                                        raise ConnectionError("数据库连接失败")
                                
                                # 调用更新方法 - 明确标记答案来自API
                                update_result = self.db_manager.update_qa_answer(id_text_id, answer, from_api=True)
                                
                                if update_result:
                                    db_update_success = True
                                    print(f"[UI日志] 数据库更新成功，包括jietu_liebiao表")
                                else:
                                    print(f"[UI日志] 数据库更新返回False，可能更新失败")
                                    retry_count += 1
                                    time.sleep(0.5)  # 短暂等待后重试
                            except Exception as e:
                                retry_count += 1
                                print(f"[UI日志] 数据库更新失败 (尝试 {retry_count}/{max_retries}): {e}")
                                traceback.print_exc()
                                if retry_count >= max_retries:
                                    print(f"[UI日志] 达到最大重试次数，放弃更新数据库")
                                else:
                                    time.sleep(1.0)  # 延长等待时间后重试
                        
                        # 直接更新UI，不使用信号
                        try:
                            # 检查行是否还有效
                            if row >= 0 and row < self.main_window.qa_table.rowCount():
                                # 获取或创建答案项
                                answer_item = self.main_window.qa_table.item(row, 1)
                                if not answer_item:
                                    answer_item = QTableWidgetItem()
                                    answer_item.setTextAlignment(Qt.AlignTop | Qt.AlignLeft)
                                    self.main_window.qa_table.setItem(row, 1, answer_item)
                                
                                # 设置答案文本
                                print(f"[UI日志] 直接设置API答案到UI: '{answer[:50]}...'")
                                answer_item.setText(answer)
                                
                                # 调整行高
                                self.main_window.qa_table.resizeRowToContents(row)
                                
                                # 强制更新UI
                                QApplication.processEvents()
                                print(f"[UI日志] UI直接更新完成(API答案)")
                            else:
                                print(f"[UI日志] 行索引 {row} 不再有效，无法更新UI")
                        except Exception as ui_e:
                            print(f"[UI日志] 直接更新UI出错: {ui_e}")
                            traceback.print_exc()
                            # 只有直接更新失败时，才尝试使用信号
                            self.signals.answer_found.emit(row, answer)
                            print(f"[UI日志] 已发送answer_found信号，行={row}")
                except Exception as e:
                    print(f"[UI日志] API查询出错: {e}")
                    traceback.print_exc()
        except Exception as e:
            print(f"[UI日志] 查找答案过程中出错: {e}")
            traceback.print_exc()
            
        # 返回查找到的答案，即使可能为空
        return answer
    
    def query_moonshot_api(self, question):
        """调用Moonshot API查询答案
        
        Args:
            question (str): 问题文本
        
        Returns:
            str: 找到的答案，如果未找到则返回空字符串
        """
        try:
            import requests
            import json

            # API设置
            api_url = "https://api.moonshot.cn/v1/chat/completions"
            api_key = "sk-SOOct7I8HCS89j7gEm5fuqY1PkTO0FCYtDmeSOoFVFW9dtuA"  # 使用测试脚本中的有效API密钥
            
            # 构建请求头
            headers = {
                "Content-Type": "application/json",
                "Authorization": f"Bearer {api_key}"
            }
            
            # 构建请求体
            payload = {
                "model": "moonshot-v1-8k",
                "messages": [
                    {"role": "system", "content": "你是一个专业的问题解答助手，请简明扼要地回答问题。"},
                    {"role": "user", "content": question}
                ],
                "temperature": 0.7,
                "max_tokens": 800
            }
            
            # 发送请求
            print(f"[API日志] 正在发送API请求: '{question[:50]}...'")
            response = requests.post(api_url, headers=headers, json=payload, timeout=30)
            
            # 检查响应状态码
            if response.status_code == 200:
                result = response.json()
                if "choices" in result and len(result["choices"]) > 0:
                    answer = result["choices"][0]["message"]["content"].strip()
                    # 在API返回的答案后面添加"（*_*）"标记
                    answer = answer + "（*_*）"
                    print(f"[API日志] 成功获取到答案，长度: {len(answer)}")
                    return answer
                else:
                    print(f"[API日志] API响应缺少choices字段: {result}")
                    return ""
            else:
                print(f"[API日志] API请求失败 (HTTP {response.status_code}): {response.text}")
                return ""
        except Exception as e:
            print(f"[API日志] 调用API时出错: {e}")
            traceback.print_exc()
            return ""
    
    def on_answer_found(self, row, answer):
        """找到答案时的回调函数
        
        Args:
            row (int): 表格中的行号
            answer (str): 找到的答案
        """
        # 检查行号是否有效
        if row < 0 or row >= self.main_window.qa_table.rowCount():
            print(f"无效的行号: {row}, 表格行数: {self.main_window.qa_table.rowCount()}")
            return
        
        try:
            # 获取答案单元格并设置答案
            answer_item = self.main_window.qa_table.item(row, 1)
            if not answer_item:
                answer_item = QTableWidgetItem()
                answer_item.setTextAlignment(Qt.AlignTop | Qt.AlignLeft)
                self.main_window.qa_table.setItem(row, 1, answer_item)
            
            # 设置答案
            answer_item.setText(answer)
            
            # 获取问题和ID以便更新数据库
            question_item = self.main_window.qa_table.item(row, 0)
            
            if question_item:
                question = question_item.text()
                qa_id = question_item.data(Qt.UserRole)  # 从问题内容单元格获取ID（存储在UserRole中）
                
                if qa_id > 0:
                    # 更新数据库
                    self.db_manager.update_qa_answer(qa_id, answer, True)
                    
                    # 更新本地数据
                    if qa_id in self.main_window.qa_data:
                        self.main_window.qa_data[qa_id]['answer'] = answer
            
            # 调整行高
            self.main_window.qa_table.resizeRowToContents(row)
        except Exception as e:
            print(f"处理答案时出错: {e}")
            traceback.print_exc()
    
    def on_answer_not_found(self, row):
        """未找到答案时的回调函数
        
        Args:
            row (int): 表格中的行号
        """
        # 检查行号是否有效
        if row < 0 or row >= self.main_window.qa_table.rowCount():
            print(f"无效的行号: {row}, 表格行数: {self.main_window.qa_table.rowCount()}")
            return
        
        try:
            # 获取答案单元格
            answer_item = self.main_window.qa_table.item(row, 1)
            if answer_item:
                # 设置提示信息
                current_text = answer_item.text()
                if not current_text:
                    answer_item.setText("未找到答案")
                    
                # 定时恢复背景色
                QTimer.singleShot(3000, lambda: answer_item.setBackground(QColor(255, 255, 255)))
        except Exception as e:
            print(f"处理未找到答案时出错: {e}")
            traceback.print_exc() 